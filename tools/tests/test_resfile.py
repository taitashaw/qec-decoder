import pathlib, sys
import numpy as np, pytest
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "model"))
import resfile as rs, graph_edges as ge

def test_beats_per_result():
    assert [rs.beats_per_result(n) for n in (9, 64, 65, 2112)] == [2, 2, 3, 34]

def test_split_and_bits():
    raw = np.array([0x0000_0007_0000_0201, 1 << 4,
                    0x0000_0009_0100_0100, 0], dtype="<u8").tobytes()
    h, wds = rs.split_results(raw, 9)
    assert h.tolist() == [0x0000_0007_0000_0201, 0x0000_0009_0100_0100]
    assert rs.corr_bits(wds, 9).tolist() == [[0, 0, 0, 0, 1, 0, 0, 0, 0], [0] * 9]

def test_split_rejects_partial():
    with pytest.raises(ValueError, match="raw length 24 is not a multiple of 16"):
        rs.split_results(b"\x00" * 24, 9)

def test_padding_bit_rejected():
    with pytest.raises(ValueError, match="padding bit set in shot 0"):
        rs.corr_bits(np.array([[1 << 9]], dtype=np.uint64), 9)

def test_seq_breaks():
    h = np.array([0x0000_0000, 0x0100_0000, 0x0300_0000], dtype=np.uint64)
    assert rs.seq_breaks(h) == [2]

def test_run_catches_bad_correction(tmp_path):
    g = tmp_path / "d3_r1.edges"; ge.write_edges_file(str(g), 3, 1)
    E = ge.edges(3, 1)
    e14 = [i for i, (u, v, o) in enumerate(E) if {u, v} == {1, 2}][0]
    e3b = [i for i, (u, v, o) in enumerate(E) if {u, v} == {3, -1}][0]
    (tmp_path / "s.dets.b8").write_bytes(bytes([0x06, 0x08]))
    raw = np.array([0x0000_0005_0000_0200, 1 << e14,          # shot 0 right
                    0x0000_0005_0100_0101, 1 << e14], dtype="<u8")   # shot 1 wrong edge
    raw.tofile(tmp_path / "b.res.bin")
    out = rs.run(str(tmp_path / "b.res.bin"), str(g), str(tmp_path / "s.dets.b8"), str(tmp_path / "o"))
    assert out["shots"] == 2 and out["invariant_fail"] == 1 and out["seq_breaks"] == []
    assert (tmp_path / "o.pred.01").read_text() == "0\n1\n"
    assert e3b != e14

def test_unpack_uses_spec_sizes(tmp_path):
    # d = 3 phenomenological: NEDGE 48, RES_BEATS 2 (SPEC 2.1). Edge 47 is the last legal bit.
    raw = np.array([0x0000_0003_0000_0001, 1 << 47], dtype="<u8")
    raw.tofile(tmp_path / "x.res.bin")
    h, corr = rs.unpack(str(tmp_path / "x.res.bin"), 3, 3)
    assert h.tolist() == [0x0000_0003_0000_0001]
    assert corr.shape == (1, 48) and corr[0].tolist() == [0] * 47 + [1]

def test_run_on_model_stream_across_chunks(tmp_path, monkeypatch):
    import qec_model
    g = tmp_path / "d3_r3.edges"; ge.write_edges_file(str(g), 3, 3)
    rng = np.random.default_rng(7)
    (tmp_path / "s.dets.b8").write_bytes(rng.integers(0, 256, size=2 * 600, dtype=np.uint8).tobytes())
    qec_model.run_file(str(g), str(tmp_path / "s.dets.b8"), str(tmp_path / "m"))
    monkeypatch.setattr(rs, "CHUNK_SHOTS", 257)
    out = rs.run(str(tmp_path / "m.res.bin"), str(g), str(tmp_path / "s.dets.b8"),
                 str(tmp_path / "o"), write_corr01=True)
    assert out["shots"] == 600 and out["invariant_fail"] == 0 and out["seq_breaks"] == []
    assert out["len_errs"] == 0 and out["cycles_max"] == 0
    for ext in (".pred.01", ".corr.01", ".hdr.u64"):
        assert (tmp_path / ("o" + ext)).read_bytes() == (tmp_path / ("m" + ext)).read_bytes()


def _d3_r1_case(tmp_path, hdr1, edges1):
    """Two d3_r1 shots: shot 0 a clean Z1,Z2 result, shot 1 crafted. Returns rs.run's dict."""
    g = tmp_path / "d3_r1.edges"; ge.write_edges_file(str(g), 3, 1)
    E = ge.edges(3, 1)
    e12 = [i for i, (u, v, o) in enumerate(E) if {u, v} == {1, 2}][0]
    (tmp_path / "s.dets.b8").write_bytes(bytes([0x06, 0x08]))       # shot 1: Z3 only
    raw = np.array([0x0000_0005_0000_0200, 1 << e12, hdr1, edges1], dtype="<u8")
    raw.tofile(tmp_path / "b.res.bin")
    return rs.run(str(tmp_path / "b.res.bin"), str(g), str(tmp_path / "s.dets.b8"), str(tmp_path / "o"))

E3B = [i for i, (u, v, o) in enumerate(ge.edges(3, 1)) if {u, v} == {3, -1}][0]

@pytest.mark.parametrize("name,hdr1,edges1,want", [
    ("clean shot 1",                0x0000_0005_0100_0101, 1 << E3B, 0),
    ("clean LEN_ERR",               0x0000_0005_0100_0002, 0, 0),
    ("clean OVERFLOW",              0x0000_0005_0100_0104, 0, 0),
    ("edge bit on a LEN_ERR shot",  0x0000_0005_0100_0002, 1 << E3B, 1),
    ("PRED = 1 on a LEN_ERR shot",  0x0000_0005_0100_0003, 0, 1),
    ("edge bit on an OVERFLOW shot", 0x0000_0005_0100_0104, 1 << E3B, 1),
    ("PRED = 1 on an OVERFLOW shot", 0x0000_0005_0100_0105, 0, 1),
    ("wrong NUM_EVENTS",            0x0000_0005_0100_0201, 1 << E3B, 1),
    ("NUM_EVENTS on a LEN_ERR shot", 0x0000_0005_0100_0102, 0, 1),
    ("reserved bit 3 set",          0x0000_0005_0100_0109, 1 << E3B, 1),
    ("reserved bit 7 set",          0x0000_0005_0100_0181, 1 << E3B, 1),
    ("LEN_ERR and OVERFLOW both",   0x0000_0005_0100_0006, 0, 1),
])
def test_run_header_rules(tmp_path, name, hdr1, edges1, want):
    out = _d3_r1_case(tmp_path, hdr1, edges1)
    assert out["shots"] == 2 and out["seq_breaks"] == [], name
    assert out["invariant_fail"] == want, name
