import pathlib, sys
import numpy as np, pytest
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "sw"))
import qec_stream as s

def test_graph_header(tmp_path):
    g = tmp_path / "g.edges"; g.write_text("QECGRAPH v1 3 1 4 9\n0 -1 1\n")
    assert s.read_graph_header(str(g)) == (3, 1, 4, 9)
    g.write_text("nope\n")
    with pytest.raises(ValueError, match="bad graph header"):
        s.read_graph_header(str(g))

def test_beats():
    assert s.beats_in(8) == 1 and s.beats_in(64) == 1 and s.beats_in(72) == 2 and s.beats_in(720) == 12
    assert s.rbeats(9) == 2 and s.rbeats(64) == 2 and s.rbeats(65) == 3
    assert s.nbytes(4) == 1 and s.nbytes(12) == 2 and s.nbytes(72) == 9

def test_pack_d3_r1():                      # NZDET 4, NBYTES 1 (SPEC 0.2), zd 1 and 2 set
    w = s.pack_shots(bytes([0x06, 0x01]), 4)
    assert w.dtype == np.dtype("<u8") and list(w) == [0x06, 0x01]

def test_pack_d5_r1():                      # NZDET 12, NBYTES 2, 4 padding bits
    assert [int(x) for x in s.pack_shots(bytes([0x01, 0x08, 0xFF, 0x0F]), 12)] == [0x0801, 0x0FFF]

def test_pack_d5_r5():                      # NZDET 72, 9 bytes per shot, 2 beats
    raw = bytes([0x01, 0, 0, 0, 0, 0, 0, 0, 0x80]) + bytes([0xFF] * 9)
    assert [int(x) for x in s.pack_shots(raw, 72)] == [0x1, 0x80, 0xFFFFFFFFFFFFFFFF, 0xFF]

def test_pack_bad_size():
    with pytest.raises(ValueError, match="bad .dets.b8 size 10 for NBYTES 9"):
        s.pack_shots(bytes(10), 72)

def test_popcounts():
    assert list(s.popcounts(bytes([0x06, 0x0F, 0x00]), 4)) == [2, 4, 0]

def test_make_header():
    assert s.make_header(1, 0, 0, 2, 0, 37) == 0x0000002500000201
    assert s.make_header(0, 1, 0, 0, 255, 0xFFFFFFFF) == 0xFFFFFFFFFF000002

def test_parse_two_shots():
    words = np.array([0x0000002500000201, 0x18, 0x0000002801000000, 0x0], dtype="<u8")
    r = s.parse_results(words, 9, 2)
    assert (r[0].pred, r[0].len_err, r[0].overflow, r[0].num_events, r[0].seq, r[0].cycles) == (1, 0, 0, 2, 0, 37)
    assert s.corr_line(r[0].corr) == "000110000"
    assert (r[1].pred, r[1].seq, r[1].cycles) == (0, 1, 40) and s.corr_line(r[1].corr) == "000000000"

def test_parse_second_edge_beat():          # NEDGE 70: edge 64 is bit 0 of edge beat 1
    r = s.parse_results(np.array([0, 0, 1], dtype="<u8"), 70, 1)
    assert s.corr_line(r[0].corr)[64] == "1" and s.corr_line(r[0].corr).count("1") == 1

def test_parse_errors():
    with pytest.raises(ValueError, match="3 result words, expected 4"):
        s.parse_results(np.zeros(3, dtype="<u8"), 9, 2)
    with pytest.raises(ValueError, match="shot 0: reserved header bits 7:3 = 0x1"):
        s.parse_results(np.array([0x08, 0], dtype="<u8"), 9, 1)
    with pytest.raises(ValueError, match="shot 0: correction bit 9 set beyond NEDGE 9"):
        s.parse_results(np.array([0, 0x200], dtype="<u8"), 9, 1)

def test_latency_stats():
    st = s.latency_stats([5, 1, 3, 9, 7, 2, 8, 4, 6, 10], 150.0)
    assert (st["shots"], st["p50"], st["p99"], st["p999"], st["max"]) == (10, 5, 10, 10, 10)
    assert st["mean"] == pytest.approx(5.5) and st["max_ns"] == pytest.approx(66.6667, abs=1e-3)

def test_hist16():
    c = [5, 1, 3, 9, 7, 2, 8, 4, 6, 10]
    assert s.hist16(c, 0) == [0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0]
    assert s.hist16(c, 2)[:3] == [3, 4, 3] and sum(s.hist16(c, 2)) == 10
    assert s.hist16([1000], 0)[15] == 1

def test_check_counters_pass_and_fail():
    words = np.array([0x0000002500000201, 0x18, 0x0000002801000000, 0x0], dtype="<u8")
    res = s.parse_results(words, 9, 2)
    regs = dict(SHOTS_IN=2, SHOTS_DONE=2, LEN_ERRS=0, OVERFLOWS=0, PRED_ONES=1, EVENTS_TOTAL=2,
                CYCLES_LAST=40, CYCLES_MAX=40, CYCLES_SUM_LO=77, CYCLES_SUM_HI=0)
    hist = s.hist16([37, 40], 4)
    assert s.check_counters(regs, res, hist, 4) == []
    regs["PRED_ONES"] = 2
    assert s.check_counters(regs, res, hist, 4) == ["PRED_ONES 2 != 1"]

def test_unpack_file(tmp_path):
    g = tmp_path / "g.edges"; g.write_text("QECGRAPH v1 3 1 4 9\n")
    f = tmp_path / "x.res.bin"
    np.array([0x0000002500000201, 0x18, 0x0000002801000000, 0x0], dtype="<u8").tofile(f)
    assert s.unpack_file(str(g), str(f), str(tmp_path / "o")) == 2
    assert (tmp_path / "o.pred.01").read_text() == "1\n0\n"
    assert (tmp_path / "o.corr.01").read_text() == "000110000\n000000000\n"
    assert s.unpack_file(str(g), str(f), str(tmp_path / "p"), max_shots=1) == 1
