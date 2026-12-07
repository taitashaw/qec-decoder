"""Board host: stream one shot file from DDR through qec_top and collect the results.

CLI: python3 sw/qec_host.py --bit B --dets F.b8 --graph G.edges --out PREFIX [--batch 4096]
     [--hist-shift 4] [--max-shots N] [--no-corr] [--timeout 10]
Exit codes: 0 good, 1 usage, 2 identity or address mismatch, 3 stream error, 4 a LEN_ERR result,
5 counter consistency failure. OVERFLOW is a decoder outcome: exit 0, listed in the JSON.
Writes PREFIX.res.bin, PREFIX.pred.01, PREFIX.corr.01 (unless --no-corr) and PREFIX.json
(SPEC.md 6.4). invariant_fail in the JSON is the count of shots that fail SPEC.md 4.9 I1 or I6
(checked on the host from the edge vector, LEN_ERR and OVERFLOW shots skipped per SPEC.md 3.6);
it does not change the exit code. Host procedure: SPEC.md 2.5. Registers: SPEC.md 1.1 to 1.4.
CTRL.CLEAR is written only with ENABLE = 0 before and in the same write (SPEC.md 1.2).
One batch is one MM2S transfer; the board's MM2S framer splits it into shots (SPEC.md 1.5).
Each S2MM buffer is filled with all-ones words before the transfer, and after it the DMASR
error bits and S2MM_LENGTH are checked (exit 3 on a fault), so a short or failed transfer
never passes on the previous batch's words.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import typing
from datetime import datetime, timedelta, timezone

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qec_regs as r  # noqa: E402
import qec_stream as s  # noqa: E402

DMA_CELL = "axi_dma_0"
# axi_dma_0 registers (PG021, Simple mode). DMASR error bits: 4 DMAIntErr, 5 DMASlvErr,
# 6 DMADecErr, 14 Err_Irq. Bit 12 (IOC_Irq) is set on every completed transfer, so it is not one.
MM2S_DMASR = 0x04
S2MM_DMASR = 0x34
S2MM_LENGTH = 0x58
DMASR_ERR_MASK = 0x4070
POISON = 0xFFFF_FFFF_FFFF_FFFF
POLL_S = 100e-6
MAX_LEN_ERR_LINES = 20
MAX_INVARIANT_LINES = 20
_BASE_RE = re.compile(r"^d(3|5|7|9|11|13)_r([0-9]+)_(p[0-9]{4}_s[0-9]+|x[a-z0-9]+)$")


class Backend(typing.Protocol):
    def read(self, off: int) -> int: ...
    def write(self, off: int, val: int) -> None: ...
    def run_batch(self, words: np.ndarray, out_words: int,
                  timeout_s: float) -> np.ndarray | None: ...
    def fclk_mhz(self) -> float: ...


class AddressMapError(RuntimeError):
    """The overlay's address map does not match qec_regs (exit 2)."""


class DmaError(RuntimeError):
    """A DMA error bit or a short S2MM transfer (exit 3)."""


class ClearContractError(RuntimeError):
    """A CTRL write that breaks the SPEC 1.2 CLEAR rule (a host bug)."""


def write_ctrl(be: "Backend", val: int) -> None:
    """Write CTRL. CLEAR is written only with ENABLE = 0 before and in the write (SPEC 1.2)."""
    if val & r.CTRL_CLEAR and (val & r.CTRL_ENABLE or be.read(r.CTRL) & r.CTRL_ENABLE):
        raise ClearContractError(f"CTRL write 0x{val:X}: CLEAR only while ENABLE = 0 (SPEC 1.2)")
    be.write(r.CTRL, val)


class PynqBackend:
    """qec_top registers through pynq.MMIO, data through the axi_dma_0 channel pair."""

    def __init__(self, bit_path: str):
        import pynq
        self._pynq = pynq
        self.ol = pynq.Overlay(bit_path)
        qa = self.ol.ip_dict["qec"]["phys_addr"]
        da = self.ol.ip_dict[DMA_CELL]["phys_addr"]
        if qa != r.QEC_BASE or da != r.DMA_BASE:
            raise AddressMapError(f"overlay address map: qec 0x{qa:08X} dma 0x{da:08X}")
        self.dma = getattr(self.ol, DMA_CELL)
        self.mmio = pynq.MMIO(r.QEC_BASE, r.QEC_RANGE)
        self._in: dict[int, typing.Any] = {}
        self._out: dict[int, typing.Any] = {}

    def read(self, off: int) -> int:
        return int(self.mmio.read(off))

    def write(self, off: int, val: int) -> None:
        self.mmio.write(off, val)

    def _buf(self, cache: dict, n: int):
        if n not in cache:
            cache[n] = self._pynq.allocate(shape=(n,), dtype="<u8")
        return cache[n]

    def run_batch(self, words: np.ndarray, out_words: int,
                  timeout_s: float) -> np.ndarray | None:
        in_buf = self._buf(self._in, len(words))
        out_buf = self._buf(self._out, out_words)
        in_buf[:] = words
        in_buf.flush()
        out_buf[:] = POISON          # a word S2MM does not write fails the header checks
        out_buf.flush()
        send, recv = self.dma.sendchannel, self.dma.recvchannel
        recv.transfer(out_buf)
        send.transfer(in_buf)
        deadline = time.monotonic() + timeout_s
        while not (send.idle and recv.idle):
            if time.monotonic() >= deadline:
                return None
            time.sleep(POLL_S)
        for name, off in (("MM2S", MM2S_DMASR), ("S2MM", S2MM_DMASR)):
            sr = int(self.dma.read(off))
            if sr & DMASR_ERR_MASK:
                raise DmaError(f"{name} DMASR 0x{sr:08X}: error bits 0x{sr & DMASR_ERR_MASK:04X}")
        got = int(self.dma.read(S2MM_LENGTH))
        if got != out_words * 8:
            raise DmaError(f"S2MM_LENGTH {got} bytes, expected {out_words * 8}")
        out_buf.invalidate()
        return np.array(out_buf, dtype="<u8")

    def fclk_mhz(self) -> float:
        return float(self._pynq.ps.Clocks.fclk0_mhz)


def check_identity(be: Backend, d: int, rounds: int, nzdet: int,
                   nedge: int | None = None) -> list[str]:
    """Compare the build registers with the graph; one message per mismatch, in check order."""
    msgs = []
    v = be.read(r.ID)
    if v != r.ID_VALUE:
        msgs.append(f"ID 0x{v:08X} expected 0x{r.ID_VALUE:08X}")
    v = be.read(r.VERSION)
    if v != r.VERSION_VALUE:
        msgs.append(f"VERSION 0x{v:08X} expected 0x{r.VERSION_VALUE:08X}")
    bd, br = be.read(r.D), be.read(r.ROUNDS)
    if (bd, br) != (d, rounds):
        msgs.append(f"graph d{d}_r{rounds} does not match bitstream d{bd}_r{br}")
    want = [("NZDET", r.NZDET, nzdet), ("BEATS", r.BEATS, s.beats_in(nzdet))]
    if nedge is not None:
        want += [("RES_BEATS", r.RES_BEATS, s.rbeats(nedge)), ("NEDGE", r.NEDGE, nedge)]
    for name, off, w in want:
        v = be.read(off)
        if v != w:
            msgs.append(f"{name} {v} expected {w}")
    clk, f = be.read(r.CLK_MHZ), be.fclk_mhz()
    if clk != round(f):
        msgs.append(f"CLK_MHZ {clk} but fclk0 {f:g} MHz")
    return msgs


class _StreamError(Exception):
    """Stream failure: exit 3."""


def _err(msg: str) -> None:
    print(f"qec_host: {msg}", file=sys.stderr)


def _wait_idle(be: Backend, timeout_s: float) -> None:
    deadline = time.monotonic() + timeout_s
    while be.read(r.STATUS) & r.STATUS_BUSY:
        if time.monotonic() >= deadline:
            raise _StreamError(f"STATUS.BUSY still 1 after {timeout_s:g} s")
        time.sleep(POLL_S)


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _shot_file_dr(dets: str) -> tuple[int, int] | None:
    base = os.path.basename(dets)
    if base.endswith(".dets.b8"):
        base = base[:-len(".dets.b8")]
    m = _BASE_RE.match(base)
    return (int(m.group(1)), int(m.group(2))) if m else None


def read_graph_edges(path: str, nzdet: int, nedge: int) -> np.ndarray:
    """Edge lines of a SPEC 3.9 graph file as an (NEDGE, 3) int array of (u, v, obs)."""
    with open(path, encoding="ascii") as f:
        lines = f.read().splitlines()[1:]
    try:
        rows = [tuple(int(x) for x in ln.split()) for ln in lines if ln.strip()]
    except ValueError:
        raise ValueError(f"{path}: bad edge line") from None
    if len(rows) != nedge or any(len(x) != 3 for x in rows):
        raise ValueError(f"{path}: expected {nedge} lines of '<u> <v> <obs>'")
    e = np.array(rows, dtype=np.int64).reshape(nedge, 3)
    if ((e[:, :2] < -1) | (e[:, :2] >= nzdet)).any() or ((e[:, 2] != 0) & (e[:, 2] != 1)).any():
        raise ValueError(f"{path}: edge endpoint outside -1..{nzdet - 1} or obs not 0 or 1")
    return e


def _bits(b: np.ndarray) -> str:
    return "".join("1" if x else "0" for x in b)


def invariant_failures(raw: bytes, nzdet: int, edges: np.ndarray,
                       results: list[s.Result]) -> list[tuple[int, str]]:
    """SPEC 4.9 I1 and I6 on every result with LEN_ERR = 0 and OVERFLOW = 0 (SPEC 3.6: the
    invariant is guaranteed only for those; their edge beats are all zero otherwise).
    Returns (shot, reason) per failing shot, reasons as model/invariant.py check_shot."""
    nb = s.nbytes(nzdet)
    ends = sorted((int(x), e) for e, (u, v, _) in enumerate(edges.tolist()) for x in (u, v)
                  if x != -1)
    vs = np.array([x for x, _ in ends], dtype=np.int64)
    es = np.array([e for _, e in ends], dtype=np.int64)
    starts = np.flatnonzero(np.r_[True, vs[1:] != vs[:-1]]) if vs.size else vs
    verts = vs[starts]
    oe = np.flatnonzero(edges[:, 2])
    idx = [i for i, x in enumerate(results) if not x.len_err and not x.overflow]
    out: list[tuple[int, str]] = []
    for c0 in range(0, len(idx), 4096):
        part = idx[c0:c0 + 4096]
        corr = np.stack([results[i].corr for i in part]).astype(np.uint8)
        syn = np.zeros((len(part), nzdet), dtype=np.uint8)
        if es.size:
            syn[:, verts] = np.bitwise_xor.reduceat(corr[:, es], starts, axis=1)
        obs = (np.bitwise_xor.reduce(corr[:, oe], axis=1) if oe.size
               else np.zeros(len(part), dtype=np.uint8))
        sel = np.frombuffer(raw, dtype=np.uint8).reshape(-1, nb)[part]
        dets = np.unpackbits(sel, axis=1, bitorder="little")[:, :nzdet]
        for n in np.flatnonzero((syn != dets).any(axis=1)
                                | (obs != np.array([results[i].pred for i in part]))):
            i = part[n]
            if (syn[n] != dets[n]).any():
                out.append((i, f"syndrome mismatch: dets {_bits(dets[n])} corr {_bits(syn[n])}"))
            else:
                out.append((i, f"observable mismatch: pred {results[i].pred} corr {obs[n]}"))
    return out


def run_file(be: Backend, dets: str, graph: str, out: str, *, batch: int = 4096,
             hist_shift: int = 4, max_shots: int | None = None, write_corr: bool = True,
             timeout_s: float = 10.0, bit_sha256: str = "") -> int:
    """Run the 7-step board loop on one shot file; return the exit code."""
    # 1. graph header and shot file
    try:
        d, rounds, nzdet, nedge = s.read_graph_header(graph)
        edges = read_graph_edges(graph, nzdet, nedge)
        with open(dets, "rb") as f:
            raw = f.read()
        nb = s.nbytes(nzdet)
        if len(raw) % nb:
            raise ValueError(f"{dets}: bad .dets.b8 size {len(raw)} for NBYTES {nb}")
    except (OSError, ValueError) as e:
        _err(str(e))
        return 1
    nshots = len(raw) // nb
    if max_shots is not None:
        nshots = min(nshots, max_shots)
    raw = raw[:nshots * nb]
    rb = s.rbeats(nedge)

    # 2. identity
    msgs = check_identity(be, d, rounds, nzdet, nedge)
    fdr = _shot_file_dr(dets)
    bdr = (be.read(r.D), be.read(r.ROUNDS))
    if fdr is not None and fdr != bdr:
        msgs.append(f"build d{bdr[0]}_r{bdr[1]} does not match shot file d{fdr[0]}_r{fdr[1]}")
    if msgs:
        for m in msgs:
            _err(m)
        return 2

    # 3. batch limits
    if batch < 1 or batch * rb * 8 > r.DMA_MAX_BYTES or batch > 0xFFFF:
        _err(f"batch {batch} too large for DMA length or BATCH_LEN")
        return 1

    words_in = s.pack_shots(raw, nzdet)
    events = s.popcounts(raw, nzdet)
    bi = s.beats_in(nzdet)
    chunks: list[np.ndarray] = []
    results: list[s.Result] = []
    len_err_shots: list[int] = []
    try:
        # 4. stop, clear, set the histogram width
        write_ctrl(be, 0)
        _wait_idle(be, timeout_s)
        be.write(r.HIST_SHIFT, hist_shift)
        write_ctrl(be, r.CTRL_CLEAR)
        be.write(r.STATUS, r.STATUS_BATCH_DONE | r.STATUS_ERR_SEEN)

        # 5. batches
        t0 = time.perf_counter()
        last_len = None
        done = 0
        j = 0
        while done < nshots and not len_err_shots:
            k = min(batch, nshots - done)
            if k != last_len:
                write_ctrl(be, 0)
                _wait_idle(be, timeout_s)
                be.write(r.BATCH_LEN, k)
                last_len = k
            write_ctrl(be, r.CTRL_ENABLE)
            try:
                got = be.run_batch(words_in[done * bi:(done + k) * bi], k * rb, timeout_s)
            except DmaError as e:
                raise _StreamError(f"batch {j}: {e}") from None
            if got is None:
                raise _StreamError(f"batch {j}: DMA timeout after {timeout_s:g} s")
            got = np.asarray(got, dtype="<u8")
            try:
                part = s.parse_results(got, nedge, k)
            except ValueError as e:
                raise _StreamError(f"batch {j}: {e}") from None
            for n, res in enumerate(part):
                i = done + n
                if res.seq != i % 256:
                    raise _StreamError(f"shot {i}: SEQ {res.seq} expected {i % 256}")
                if res.len_err:
                    len_err_shots.append(i)
                elif res.num_events != events[i]:
                    raise _StreamError(f"shot {i}: NUM_EVENTS {res.num_events} != popcount "
                                       f"{events[i]}")
            chunks.append(got)
            results += part
            done += k
            j += 1
        wall_s = time.perf_counter() - t0

        # 6. counters
        write_ctrl(be, 0)
        _wait_idle(be, timeout_s)
    except _StreamError as e:
        write_ctrl(be, 0)
        _err(str(e))
        return 3
    counters = {n: be.read(getattr(r, n)) for n in r.COUNTER_NAMES}
    hist = [be.read(r.HIST0 + 4 * k) for k in range(16)]
    cmsgs = s.check_counters(counters, results, hist, hist_shift)
    if cmsgs and not len_err_shots:
        for m in cmsgs:
            _err(f"counters: {m}")
        return 5

    # 7. files, with the board invariant check of SPEC 4.9 I1 and I6 (count in the JSON)
    inv = invariant_failures(raw, nzdet, edges, results)
    for i, reason in inv[:MAX_INVARIANT_LINES]:
        _err(f"INVARIANT shot {i}: {reason}")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    res_path = out + ".res.bin"
    with open(res_path, "wb") as f:
        for c in chunks:
            f.write(c.astype("<u8").tobytes())
    with open(out + ".pred.01", "w") as f:
        f.writelines(f"{x.pred}\n" for x in results)
    if write_corr:
        with open(out + ".corr.01", "w") as f:
            f.writelines(s.corr_line(x.corr) + "\n" for x in results)
    cyc = [x.cycles for x in results]
    overflow_shots = [i for i, x in enumerate(results) if x.overflow]
    stamp = datetime.now(timezone(timedelta(hours=-8))).strftime("%Y-%m-%d %H:%M PST")
    summary = {
        "tool": "board", "source": "board", "d": d, "rounds": rounds, "num_det": nzdet,
        "num_edges": nedge, "shots": len(results), "id": be.read(r.ID), "cycles": cyc,
        "cycles_max": max(cyc, default=0),
        "cycles_mean": sum(cyc) / len(cyc) if cyc else 0.0,
        "invariant_fail": len(inv), "clk_mhz": be.read(r.CLK_MHZ), "dets_file": dets,
        "dets_sha256": _sha256(dets), "res_sha256": _sha256(res_path),
        "len_err": len(len_err_shots), "overflow": len(overflow_shots), "time_pst": stamp,
        "counters": {**counters, "HIST": hist},
        "fclk0_mhz": be.fclk_mhz(), "bitstream_sha256": bit_sha256, "batch": batch,
        "hist_shift": hist_shift, "overflow_shots": overflow_shots,
        "len_err_shots": len_err_shots, "consistency": "FAIL" if cmsgs else "PASS",
        "wall_s": wall_s,
    }
    with open(out + ".json", "w") as f:
        json.dump(summary, f, indent=1)
        f.write("\n")
    if len_err_shots:
        for i in len_err_shots[:MAX_LEN_ERR_LINES]:
            _err(f"shot {i}: LEN_ERR")
        if len(len_err_shots) > MAX_LEN_ERR_LINES:
            _err(f"{len(len_err_shots)} LEN_ERR results in all")
        return 4
    print(f"qec_host: {len(results)} shots, cycles max {summary['cycles_max']} mean "
          f"{summary['cycles_mean']:.4f}, overflow {len(overflow_shots)}, wall {wall_s:.3f} s")
    return 0


class _UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> typing.NoReturn:
        raise _UsageError(message)


def main(argv: list[str], backend: Backend | None = None) -> int:
    ap = _Parser(prog="qec_host.py", description="stream a shot file through qec_top")
    ap.add_argument("--bit", required=True)
    ap.add_argument("--dets", required=True)
    ap.add_argument("--graph", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--batch", type=int, default=4096)
    ap.add_argument("--hist-shift", type=int, default=4)
    ap.add_argument("--max-shots", type=int, default=None)
    ap.add_argument("--no-corr", action="store_true")
    ap.add_argument("--timeout", type=float, default=10.0)
    try:
        a = ap.parse_args(argv)
        if not 0 <= a.hist_shift <= 31:
            raise _UsageError(f"--hist-shift {a.hist_shift} outside 0..31")
        if a.max_shots is not None and a.max_shots < 1:
            raise _UsageError(f"--max-shots {a.max_shots} must be at least 1")
    except _UsageError as e:
        _err(str(e))
        return 1
    bit_sha = ""
    if backend is None:
        try:
            bit_sha = _sha256(a.bit)
        except OSError as e:
            _err(str(e))
            return 1
        try:
            backend = PynqBackend(a.bit)
        except AddressMapError as e:
            _err(str(e))
            return 2
    return run_file(backend, a.dets, a.graph, a.out, batch=a.batch, hist_shift=a.hist_shift,
                    max_shots=a.max_shots, write_corr=not a.no_corr, timeout_s=a.timeout,
                    bit_sha256=bit_sha)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
