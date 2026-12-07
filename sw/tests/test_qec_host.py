import hashlib, json, pathlib, sys, types
import numpy as np
import pytest
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "sw")); sys.path.insert(0, str(ROOT / "sw" / "tests"))
import qec_host as h, qec_regs as r
from fake_qec import FakeQec, FakePynq
sys.path.insert(0, str(ROOT / "model"))
import invariant as inv

N = 10000
ANS = [(i % 2, [i % 9], 20 + i % 7) for i in range(N)]

GRAPH = (ROOT / "sim" / "graphs" / "d3_r1.edges").read_text()
EDGES = [tuple(int(x) for x in ln.split()) for ln in GRAPH.splitlines()[1:]]

def expected_invariant(answers, n, skip=()):
    """Independent count with model/invariant.py check_shot."""
    fails = []
    for i in range(n):
        if i in skip:
            continue
        pred, ones, _ = answers[i]
        corr = [1 if e in ones else 0 for e in range(9)]
        if inv.check_shot([(i & 0x0F) >> b & 1 for b in range(4)], corr, pred, EDGES, 4):
            fails.append(i)
    return fails

def consistent_answers():
    """One correction per 4-bit syndrome, found by search, so every shot passes."""
    best = {}
    for m in range(512):
        corr = [m >> e & 1 for e in range(9)]
        syn = inv.syndrome_of(corr, EDGES, 4)
        key = sum(b << k for k, b in enumerate(syn))
        if key not in best or sum(corr) < sum(best[key]):
            best[key] = corr
    return [(inv.obs_of(best[i & 0x0F], EDGES), [e for e in range(9) if best[i & 0x0F][e]], 21)
            for i in range(N)]

@pytest.fixture
def files(tmp_path):
    g = tmp_path / "d3_r1.edges"; g.write_text(GRAPH)
    f = tmp_path / "d3_r1_p0100_s1.dets.b8"; f.write_bytes(bytes(i & 0x0F for i in range(N)))
    return g, f, tmp_path / "out" / "d3_r1_p0100_s1"

def run(files, fake, *extra):
    g, f, o = files
    return h.main(["--bit", "x.bit", "--dets", str(f), "--graph", str(g), "--out", str(o),
                   "--timeout", "0.01", *extra], backend=fake)

def test_full_file(files):
    fake = FakeQec(3, 1, 9, ANS)
    assert run(files, fake) == 0
    o = files[2]
    pred = o.with_suffix(".pred.01").read_text().splitlines()
    corr = o.with_suffix(".corr.01").read_text().splitlines()
    assert len(pred) == N and pred[:3] == ["0", "1", "0"] and corr[0] == "100000000" and corr[10] == "010000000"
    j = json.loads(o.with_suffix(".json").read_text())
    assert j["tool"] == "board" and j["shots"] == N and j["num_det"] == 4 and j["num_edges"] == 9
    assert j["cycles_max"] == 26 and j["cycles_mean"] == pytest.approx(22.9994, abs=1e-9)
    assert j["consistency"] == "PASS" and j["overflow_shots"] == [] and j["len_err_shots"] == []
    assert len(j["cycles"]) == N and j["counters"]["SHOTS_DONE"] == N
    assert fake.batch_len_writes == [4096, 1808]
    res = o.with_suffix(".res.bin")
    assert res.stat().st_size == N * 2 * 8
    assert j["source"] == "board" and j["id"] == r.ID_VALUE and j["clk_mhz"] == 150
    assert j["len_err"] == 0 and j["overflow"] == 0
    assert type(j["invariant_fail"]) is int and j["invariant_fail"] == len(expected_invariant(ANS, N))
    assert j["dets_file"] == str(files[1])
    assert j["dets_sha256"] == hashlib.sha256(files[1].read_bytes()).hexdigest()
    assert j["res_sha256"] == hashlib.sha256(res.read_bytes()).hexdigest()
    assert j["time_pst"].endswith(" PST") and len(j["time_pst"]) == len("2026-11-22 10:45 PST")
    assert len(j["counters"]["HIST"]) == 16 and sum(j["counters"]["HIST"]) == N

def test_no_corr_and_max_shots(files):
    assert run(files, FakeQec(3, 1, 9, ANS), "--no-corr", "--max-shots", "100") == 0
    o = files[2]
    assert not o.with_suffix(".corr.01").exists()
    assert len(o.with_suffix(".pred.01").read_text().splitlines()) == 100

def test_wrong_id(files, capsys):
    assert run(files, FakeQec(3, 1, 9, ANS, id_value=0x51535442)) == 2
    assert "qec_host: ID 0x51535442 expected 0x51454344" in capsys.readouterr().err

def test_wrong_beats(files, capsys):
    assert run(files, FakeQec(3, 1, 9, ANS, beats=2)) == 2
    assert "qec_host: BEATS 2 expected 1" in capsys.readouterr().err

def test_wrong_nedge(files, capsys):
    assert run(files, FakeQec(3, 1, 70, ANS)) == 2
    err = capsys.readouterr().err
    assert "qec_host: RES_BEATS 3 expected 2" in err and "qec_host: NEDGE 70 expected 9" in err

def test_graph_mismatch(files, capsys):
    assert run(files, FakeQec(5, 5, 9, ANS)) == 2
    assert "qec_host: graph d3_r1 does not match bitstream d5_r5" in capsys.readouterr().err

def test_shot_file_mismatch(files, capsys):
    g, f, o = files
    f5 = f.with_name("d5_r1_p0100_s1.dets.b8"); f5.write_bytes(f.read_bytes())
    assert run((g, f5, o), FakeQec(3, 1, 9, ANS)) == 2
    assert "qec_host: build d3_r1 does not match shot file d5_r1" in capsys.readouterr().err

def test_seq_error(files, capsys):
    assert run(files, FakeQec(3, 1, 9, ANS, seq_skip_at=5000)) == 3
    assert "qec_host: shot 5000: SEQ 137 expected 136" in capsys.readouterr().err

def test_timeout(files, capsys):
    assert run(files, FakeQec(3, 1, 9, ANS, timeout_at_batch=1)) == 3
    assert "qec_host: batch 1: DMA timeout after 0.01 s" in capsys.readouterr().err

def test_len_err(files, capsys):
    assert run(files, FakeQec(3, 1, 9, ANS, len_err_at=7)) == 4
    assert "qec_host: shot 7: LEN_ERR" in capsys.readouterr().err
    o = files[2]
    j = json.loads(o.with_suffix(".json").read_text())
    assert j["len_err_shots"] == [7] and j["len_err"] == 1 and j["shots"] == 4096
    assert o.with_suffix(".res.bin").stat().st_size == 4096 * 2 * 8

def test_counter_mismatch(files, capsys):
    assert run(files, FakeQec(3, 1, 9, ANS, corrupt_counter="PRED_ONES")) == 5
    assert "qec_host: counters: PRED_ONES 5001 != 5000" in capsys.readouterr().err

def test_overflow_is_not_an_error(files):
    assert run(files, FakeQec(3, 1, 9, ANS, overflow_at=3)) == 0
    o = files[2]
    j = json.loads(o.with_suffix(".json").read_text())
    assert j["overflow_shots"] == [3] and o.with_suffix(".pred.01").read_text().splitlines()[3] == "0"
    assert j["overflow"] == 1

def test_batch_too_large(files, capsys):
    assert run(files, FakeQec(3, 1, 9, ANS), "--batch", "70000") == 1
    assert "qec_host: batch 70000 too large for DMA length or BATCH_LEN" in capsys.readouterr().err

def test_usage_error_exits_1(files, capsys):
    assert h.main(["--dets", "x"], backend=FakeQec(3, 1, 9, ANS)) == 1
    assert "qec_host:" in capsys.readouterr().err


class _Chan:
    def __init__(self, log, name):
        self.log, self.name, self.idle = log, name, True
    def transfer(self, buf):
        self.log.append((self.name, len(buf)))

class _Buf(np.ndarray):
    def flush(self): self.log.append(("flush", len(self)))
    def invalidate(self): self.log.append(("invalidate", len(self)))

def _fake_pynq(monkeypatch, qec_addr=r.QEC_BASE, dma_addr=r.DMA_BASE):
    log = []
    dma = types.SimpleNamespace(sendchannel=_Chan(log, "send"), recvchannel=_Chan(log, "recv"),
                                read=lambda off: {0x04: 2, 0x34: 2, 0x58: 48}.get(off, 0))
    def allocate(shape, dtype):
        b = np.zeros(shape, dtype=dtype).view(_Buf); b.log = log; log.append(("alloc", shape[0])); return b
    class Overlay:
        def __init__(self, path):
            self.ip_dict = {"qec": {"phys_addr": qec_addr}, "axi_dma_0": {"phys_addr": dma_addr}}
            self.axi_dma_0 = dma
    class MMIO:
        def __init__(self, base, rng): log.append(("mmio", base, rng))
        def read(self, off): return 7
        def write(self, off, val): log.append(("write", off, val))
    pynq = types.ModuleType("pynq")
    pynq.Overlay, pynq.MMIO, pynq.allocate = Overlay, MMIO, allocate
    pynq.ps = types.SimpleNamespace(Clocks=types.SimpleNamespace(fclk0_mhz=149.985))
    monkeypatch.setitem(sys.modules, "pynq", pynq)
    return log

def test_pynq_backend_order(monkeypatch):
    log = _fake_pynq(monkeypatch)
    be = h.PynqBackend("x.bit")
    assert ("mmio", r.QEC_BASE, r.QEC_RANGE) in log and be.read(r.ID) == 7
    assert be.fclk_mhz() == 149.985
    out = be.run_batch(np.arange(3, dtype="<u8"), 6, 0.01)
    assert out is not None and len(out) == 6
    tail = log[log.index(("alloc", 3)):]
    assert tail == [("alloc", 3), ("alloc", 6), ("flush", 3), ("flush", 6), ("recv", 6), ("send", 3),
                    ("invalidate", 6)]
    be.run_batch(np.arange(3, dtype="<u8"), 6, 0.01)
    assert [e for e in log if e[0] == "alloc"] == [("alloc", 3), ("alloc", 6)]

def test_pynq_backend_address_map(monkeypatch):
    _fake_pynq(monkeypatch, dma_addr=0xA010_0000)
    with pytest.raises(RuntimeError, match="overlay address map: qec 0xA0000000 dma 0xA0100000"):
        h.PynqBackend("x.bit")

def test_invariant_zero_on_consistent_answers(files, capsys):
    ans = consistent_answers()
    assert run(files, FakeQec(3, 1, 9, ans)) == 0
    j = json.loads(files[2].with_suffix(".json").read_text())
    assert type(j["invariant_fail"]) is int and j["invariant_fail"] == 0
    assert "INVARIANT" not in capsys.readouterr().err
    n, k, _ = inv.check_files(str(files[0]), str(files[1]), str(files[2]) + ".corr.01",
                              str(files[2]) + ".pred.01")
    assert (n, k) == (N, 0)

def test_invariant_counts_and_reports_failures(files, capsys):
    ans = consistent_answers()
    ans[17] = (ans[17][0] ^ 1, ans[17][1], 21)
    ans[18] = (ans[18][0], sorted(set(ans[18][1]) ^ {3}), 21)
    assert run(files, FakeQec(3, 1, 9, ans)) == 0
    err = capsys.readouterr().err
    j = json.loads(files[2].with_suffix(".json").read_text())
    assert j["invariant_fail"] == 2 == len(expected_invariant(ans, N))
    assert f"qec_host: INVARIANT shot 17: observable mismatch: pred {ans[17][0]} corr {ans[17][0] ^ 1}" in err
    assert "qec_host: INVARIANT shot 18: syndrome mismatch: dets 0100 corr 1000" in err

def test_invariant_skips_overflow_and_len_err(files):
    ans = consistent_answers()
    assert run(files, FakeQec(3, 1, 9, ans, overflow_at=3)) == 0
    assert json.loads(files[2].with_suffix(".json").read_text())["invariant_fail"] == 0
    assert run(files, FakeQec(3, 1, 9, ans, len_err_at=7)) == 4
    assert json.loads(files[2].with_suffix(".json").read_text())["invariant_fail"] == 0

def test_graph_without_edges_exits_1(files, capsys):
    g, f, o = files
    g.write_text("QECGRAPH v1 3 1 4 9\n")
    assert run(files, FakeQec(3, 1, 9, ANS)) == 1
    assert "expected 9 lines" in capsys.readouterr().err


# ---- one MM2S transfer per batch, TLAST only on its last word ----
def test_batch_4096_without_framer_fails(files, capsys):
    """A block design with no framer: the 4096-shot transfer is one LEN_ERR packet and
    S2MM waits for results that never come."""
    assert run(files, FakeQec(3, 1, 9, ANS, framer=False)) == 3
    assert "qec_host: batch 0: DMA timeout" in capsys.readouterr().err

def test_batch_4096_with_framer_passes(files):
    fake = FakeQec(3, 1, 9, ANS)
    assert fake.framer and run(files, fake) == 0
    assert json.loads(files[2].with_suffix(".json").read_text())["shots"] == N

def test_batch_1_works_without_framer(files):
    assert run(files, FakeQec(3, 1, 9, ANS, framer=False), "--batch", "1", "--max-shots", "50") == 0

# ---- O3: the CLEAR contract of SPEC 1.2 ----
def test_write_ctrl_clear_guard():
    f = FakeQec(3, 1, 9, ANS)
    with pytest.raises(h.ClearContractError):
        h.write_ctrl(f, r.CTRL_CLEAR | r.CTRL_ENABLE)
    h.write_ctrl(f, r.CTRL_ENABLE)
    with pytest.raises(h.ClearContractError):
        h.write_ctrl(f, r.CTRL_CLEAR)
    h.write_ctrl(f, 0); h.write_ctrl(f, r.CTRL_CLEAR)

def test_host_writes_clear_alone(files):
    log = []
    class Spy(FakeQec):
        def write(self, off, val):
            if off == r.CTRL:
                log.append((val, self.ctrl))
            super().write(off, val)
    assert run(files, Spy(3, 1, 9, ANS)) == 0
    clears = [(v, c) for v, c in log if v & r.CTRL_CLEAR]
    assert clears and all(v == r.CTRL_CLEAR and not c & r.CTRL_ENABLE for v, c in clears)

# ---- O12: PynqBackend through FakePynq: poison, DMASR and S2MM_LENGTH ----
def run_pynq(files, monkeypatch, fake, **faults):
    pq = FakePynq(fake, **faults)
    monkeypatch.setitem(sys.modules, "pynq", pq)
    return run(files, h.PynqBackend("x.bit")), pq

def test_pynq_backend_full_run(files, monkeypatch):
    rc, pq = run_pynq(files, monkeypatch, FakeQec(3, 1, 9, ANS))
    assert rc == 0
    j = json.loads(files[2].with_suffix(".json").read_text())
    assert j["shots"] == N and j["consistency"] == "PASS"
    assert pq.allocs == [4096, 8192, 1808, 3616]

def test_pynq_short_s2mm_exits_3(files, monkeypatch, capsys):
    rc, _ = run_pynq(files, monkeypatch, FakeQec(3, 1, 9, ANS), short_s2mm_at=1)
    assert rc == 3
    assert "qec_host: batch 1: S2MM_LENGTH 65528 bytes, expected 65536" in capsys.readouterr().err

def test_pynq_dmasr_error_exits_3(files, monkeypatch, capsys):
    rc, _ = run_pynq(files, monkeypatch, FakeQec(3, 1, 9, ANS), dmasr_err_at=0)
    assert rc == 3
    assert "qec_host: batch 0: S2MM DMASR 0x00000012: error bits 0x0010" in capsys.readouterr().err

def test_pynq_poison_catches_truncated_reused_buffer(files, monkeypatch, capsys):
    """Batch 1 reuses batch 0's buffer; S2MM stops one word early but reports the full length.
    The all-ones fill makes the unwritten last word fail the result checks."""
    rc, _ = run_pynq(files, monkeypatch, FakeQec(3, 1, 9, ANS), length_lies_at=1)
    assert rc == 3
    assert "qec_host: batch 1: shot 4095: correction bit 9 set beyond NEDGE 9" in capsys.readouterr().err

def test_pynq_without_poison_misses_truncation(files, monkeypatch):
    """Control for the test above: with a zero fill the same truncation passes unseen."""
    monkeypatch.setattr(h, "POISON", 0)
    rc, _ = run_pynq(files, monkeypatch, FakeQec(3, 1, 9, ANS), length_lies_at=1)
    assert rc == 0
