"""Software fake of qec_top plus the AXI DMA pair, for driver tests on the PC.

Test helper only. It does not decode: it replays given answers. Registers follow SPEC.md 1.1
to 1.3, input framing 5.3, result beats and TLAST 2.3 and 5.4. One answer per global shot
number: (pred, corrected edge list, cycles).

MM2S framing follows the board: axi_dma_0 in Simple mode sets TLAST only on the last word of a
transfer (SPEC 1.5). With framer=True (the default) the model of boards/zcu104/hdl/
qec_mm2s_framer.v closes a packet every BEATS words and at the end of the transfer. With
framer=False the whole transfer is one packet, as on a block design with no framer.

FakePynq wraps a FakeQec as a pynq module (Overlay, MMIO, allocate, the axi_dma_0 channels and
its DMASR and S2MM_LENGTH registers), so sw/qec_host.py PynqBackend runs against it.
"""
import pathlib
import sys
from collections import deque

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import qec_regs as r  # noqa: E402
import qec_stream as s  # noqa: E402

_U32 = 0xFFFF_FFFF
_U64 = 2**64 - 1
_RO_COUNTERS = {getattr(r, n): n for n in r.COUNTER_NAMES}


class FakeQec:
    def __init__(self, d: int, rounds: int, nedge: int,
                 answers: list[tuple[int, list[int], int]], clk_mhz: int = 150, *,
                 id_value: int = r.ID_VALUE, beats: int | None = None,
                 seq_skip_at: int | None = None, len_err_at: int | None = None,
                 overflow_at: int | None = None, timeout_at_batch: int | None = None,
                 corrupt_counter: str | None = None, framer: bool = True):
        if corrupt_counter is not None and corrupt_counter not in r.COUNTER_NAMES:
            raise ValueError(f"unknown counter {corrupt_counter}")
        nzt = 1 if rounds == 1 else rounds + 1
        self.d, self.rounds, self.nedge, self.clk_mhz = d, rounds, nedge, clk_mhz
        self.nzdet = nzt * (d * d - 1) // 2
        self.beats = s.beats_in(self.nzdet) if beats is None else beats
        self.rbeats = s.rbeats(nedge)
        self.answers = answers
        self.id_value = id_value
        self.seq_skip_at, self.len_err_at, self.overflow_at = seq_skip_at, len_err_at, overflow_at
        self.timeout_at_batch, self.corrupt_counter = timeout_at_batch, corrupt_counter
        self.framer = framer
        self.ctrl = 0
        self.status = 0
        self.batch_len = 1
        self.hist_shift = 0
        self.batch_len_writes: list[int] = []
        self.tlast_index: list[int] = []
        self.shots_in = 0          # global shot number of the next input shot
        self.batch_calls = 0
        # result beats not yet taken by S2MM: (word, tlast, header fields on a last beat)
        self.pending: deque[tuple[int, bool, dict | None]] = deque()
        self._clear()

    def _clear(self) -> None:
        self.c = {n: 0 for n in r.COUNTER_NAMES if not n.startswith("CYCLES_SUM")}
        self.cycles_sum = 0
        self.hist = [0] * 16
        self.batch_count = 0       # batch counter of 5.4
        self.status &= ~(r.STATUS_BATCH_DONE | r.STATUS_ERR_SEEN)

    # ---- AXI4-Lite ----
    def read(self, off: int) -> int:
        v = self._read(off)
        if self.corrupt_counter is not None and _RO_COUNTERS.get(off) == self.corrupt_counter:
            v = (v + 1) & _U32
        return v

    def _read(self, off: int) -> int:
        fixed = {r.CTRL: self.ctrl, r.ID: self.id_value, r.VERSION: r.VERSION_VALUE,
                 r.D: self.d, r.ROUNDS: self.rounds, r.NZDET: self.nzdet, r.BEATS: self.beats,
                 r.BATCH_LEN: self.batch_len, r.HIST_SHIFT: self.hist_shift,
                 r.CLK_MHZ: self.clk_mhz, r.RES_BEATS: self.rbeats, r.NEDGE: self.nedge,
                 r.CYCLES_SUM_LO: self.cycles_sum & _U32, r.CYCLES_SUM_HI: self.cycles_sum >> 32}
        if off == r.STATUS:
            return self.status | (r.STATUS_BUSY if self.pending else 0)
        if off in fixed:
            return fixed[off]
        if off in _RO_COUNTERS:
            return self.c[_RO_COUNTERS[off]]
        if r.HIST0 <= off < r.HIST0 + 64 and off % 4 == 0:
            return self.hist[(off - r.HIST0) // 4]
        return 0

    def write(self, off: int, val: int) -> None:
        if off == r.CTRL:
            if val & r.CTRL_CLEAR and (val & r.CTRL_ENABLE or self.ctrl & r.CTRL_ENABLE):
                raise ValueError(f"CTRL write 0x{val:X}: CLEAR only with ENABLE = 0 before and "
                                 f"in the write (SPEC 1.2)")
            self.ctrl = val & (r.CTRL_ENABLE | r.CTRL_IRQ_EN)
            if val & r.CTRL_CLEAR and not self.pending:
                self._clear()
        elif off == r.STATUS:
            self.status &= ~(val & (r.STATUS_BATCH_DONE | r.STATUS_ERR_SEEN))
        elif off == r.BATCH_LEN:
            self.batch_len = val & 0xFFFF
            self.batch_len_writes.append(self.batch_len)
        elif off == r.HIST_SHIFT:
            self.hist_shift = val & 0x1F

    # ---- DMA pair ----
    def fclk_mhz(self) -> float:
        return float(self.clk_mhz)

    def run_batch(self, words: np.ndarray, out_words: int, timeout_s: float) -> np.ndarray | None:
        """Send words on MM2S, receive up to out_words on S2MM. None: the DMA did not go idle."""
        got = self.exchange(words, out_words)
        if got is None or not self.tlast_index:
            return None
        out = np.zeros(out_words, dtype="<u8")
        out[:len(got)] = got
        return out

    def packets(self, words: np.ndarray) -> list[np.ndarray]:
        """Input packets as qec_top sees them for one MM2S transfer (TLAST on its last word)."""
        if not self.framer:
            return [words]
        return [words[i:i + self.beats] for i in range(0, len(words), self.beats)]

    def exchange(self, words: np.ndarray, out_words: int) -> np.ndarray | None:
        """One MM2S transfer and one S2MM transfer of up to out_words. Returns the words S2MM
        wrote (it stops after a TLAST beat); None when the channel was not enabled or a timeout
        is injected. self.tlast_index lists the TLAST positions."""
        call = self.batch_calls
        self.batch_calls += 1
        self.tlast_index = []
        if not self.ctrl & r.CTRL_ENABLE or call == self.timeout_at_batch:
            return None
        words = np.asarray(words, dtype="<u8")
        for pkt in self.packets(words):
            self._shot(pkt)
        out: list[int] = []
        while self.pending and len(out) < out_words:
            word, tlast, fields = self.pending.popleft()
            out.append(word)
            if fields is not None:
                self._sent(fields, tlast)
            if tlast:
                self.tlast_index.append(len(out) - 1)
                break
        return np.array(out, dtype="<u8")

    def _shot(self, beats: np.ndarray) -> None:
        """Frame one input packet (TLAST on its last word) and queue its result beats."""
        n = self.shots_in
        if n >= len(self.answers):
            raise ValueError(f"no answer for shot {n}")
        self.shots_in += 1
        self.c["SHOTS_IN"] = min(self.c["SHOTS_IN"] + 1, _U32)
        pred, edges, cycles = self.answers[n]
        len_err = int(len(beats) != self.beats or n == self.len_err_at)
        overflow = int(not len_err and n == self.overflow_at)
        num_events = 0
        if not len_err:
            raw = beats.tobytes()[:s.nbytes(self.nzdet)]
            num_events = int(s.popcounts(raw, self.nzdet)[0])
        corr = 0
        if len_err or overflow:
            pred = 0
        else:
            for e in edges:
                if not 0 <= e < self.nedge:
                    raise ValueError(f"shot {n}: edge {e} outside NEDGE {self.nedge}")
                corr ^= 1 << e
        seq = self.c["SHOTS_DONE"] + sum(1 for _, _, f in self.pending if f is not None)
        seq += int(n == self.seq_skip_at)
        cycles = min(cycles, _U32)
        self.batch_count += 1
        tlast = self.batch_count >= max(self.batch_len, 1)
        if tlast:
            self.batch_count = 0
        fields = {"pred": pred & 1, "len_err": len_err, "overflow": overflow,
                  "num_events": num_events, "cycles": cycles}
        ebeats = self.rbeats - 1
        self.pending.append((s.make_header(pred, len_err, overflow, num_events, seq, cycles),
                             False, None))
        for w in range(ebeats):
            last = w == ebeats - 1
            self.pending.append(((corr >> (64 * w)) & _U64, tlast and last,
                                 fields if last else None))

    def _sent(self, f: dict, tlast: bool) -> None:
        """Counter, HIST and STATUS updates at the handshake of a result's last beat (1.1, 1.3)."""
        c = self.c
        for name, add in (("SHOTS_DONE", 1), ("LEN_ERRS", f["len_err"]),
                          ("OVERFLOWS", f["overflow"]), ("PRED_ONES", f["pred"]),
                          ("EVENTS_TOTAL", f["num_events"])):
            c[name] = min(c[name] + add, _U32)
        c["CYCLES_LAST"] = f["cycles"]
        c["CYCLES_MAX"] = max(c["CYCLES_MAX"], f["cycles"])
        self.cycles_sum = min(self.cycles_sum + f["cycles"], _U64)
        b = min(f["cycles"] >> self.hist_shift, 15)
        self.hist[b] = min(self.hist[b] + 1, _U32)
        if tlast:
            self.status |= r.STATUS_BATCH_DONE
        if f["len_err"] or f["overflow"]:
            self.status |= r.STATUS_ERR_SEEN


# ---- a pynq module around a FakeQec, for PynqBackend ----
MM2S_DMASR, S2MM_DMASR, S2MM_LENGTH = 0x04, 0x34, 0x58
DMASR_IDLE, DMASR_DMAINTERR = 0x2, 0x10


class _FakeBuf(np.ndarray):
    def flush(self) -> None:
        pass

    def invalidate(self) -> None:
        pass


class _FakeChan:
    def __init__(self, dma: "_FakeDma", name: str):
        self.dma, self.name = dma, name
        self.buf = None

    @property
    def idle(self) -> bool:
        return self.dma.idle[self.name]

    def transfer(self, buf) -> None:
        self.buf = buf
        self.dma.idle[self.name] = False
        if self.name == "send":
            self.dma.run()


class _FakeDma:
    """axi_dma_0 in Simple mode around a FakeQec. Faults by batch number (0 = first transfer):
    short_s2mm_at: S2MM stops one word early and S2MM_LENGTH says so; length_lies_at: S2MM stops
    one word early but S2MM_LENGTH reports the full length; dmasr_err_at: S2MM DMASR DMAIntErr."""

    def __init__(self, fake: FakeQec, short_s2mm_at=None, length_lies_at=None, dmasr_err_at=None):
        self.fake = fake
        self.short_s2mm_at, self.length_lies_at = short_s2mm_at, length_lies_at
        self.dmasr_err_at = dmasr_err_at
        self.idle = {"send": True, "recv": True}
        self.regs = {MM2S_DMASR: DMASR_IDLE, S2MM_DMASR: DMASR_IDLE, S2MM_LENGTH: 0}
        self.sendchannel = _FakeChan(self, "send")
        self.recvchannel = _FakeChan(self, "recv")
        self.batch = 0

    def read(self, off: int) -> int:
        return self.regs.get(off, 0)

    def run(self) -> None:
        b = self.batch
        self.batch += 1
        out_buf = self.recvchannel.buf
        got = self.fake.exchange(np.array(self.sendchannel.buf, dtype="<u8"), len(out_buf))
        self.idle["send"] = True
        if got is None or not self.fake.tlast_index:
            return                      # S2MM never sees TLAST: recv stays busy
        n = len(got)
        if b in (self.short_s2mm_at, self.length_lies_at):
            n -= 1
        out_buf[:n] = got[:n]           # words past n keep what the buffer held before
        self.regs[S2MM_LENGTH] = 8 * (len(got) if b == self.length_lies_at else n)
        self.regs[S2MM_DMASR] = DMASR_IDLE | (DMASR_DMAINTERR if b == self.dmasr_err_at else 0)
        self.idle["recv"] = True


class FakePynq:
    """Install with monkeypatch.setitem(sys.modules, "pynq", FakePynq(fake, ...))."""

    def __init__(self, fake: FakeQec, **faults):
        self.fake = fake
        self.dma = _FakeDma(fake, **faults)
        self.allocs: list[int] = []
        outer = self

        class Overlay:
            def __init__(self, path):
                self.ip_dict = {"qec": {"phys_addr": r.QEC_BASE},
                                "axi_dma_0": {"phys_addr": r.DMA_BASE}}
                self.axi_dma_0 = outer.dma

        class MMIO:
            def __init__(self, base, rng):
                assert (base, rng) == (r.QEC_BASE, r.QEC_RANGE)

            def read(self, off):
                return fake.read(off)

            def write(self, off, val):
                fake.write(off, val)

        self.Overlay, self.MMIO = Overlay, MMIO

        class _Clocks:
            fclk0_mhz = float(fake.clk_mhz)

        class _Ps:
            Clocks = _Clocks

        self.ps = _Ps

    def allocate(self, shape, dtype):
        self.allocs.append(shape[0])
        return np.zeros(shape, dtype=dtype).view(_FakeBuf)
