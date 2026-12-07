import pathlib, subprocess, sys
import pytest
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "model"))
import invariant as inv
H3 = [(1,-1,1),(1,-1,1),(3,-1,1),(0,1,0),(1,2,0),(2,3,0),(0,-1,0),(2,-1,0),(2,-1,0)]
def q(*ids): return [1 if i in ids else 0 for i in range(9)]

def test_syndrome_of_bulk_q4(): assert inv.syndrome_of(q(4), H3, 4) == [0,1,1,0]
def test_syndrome_of_q3_q6_cancels_z0(): assert inv.syndrome_of(q(3,6), H3, 4) == [0,1,0,0]
def test_obs_of_top_row(): assert inv.obs_of(q(2), H3) == 1 and inv.obs_of(q(0,1), H3) == 0
def test_check_ok(): assert inv.check_shot([0,1,1,0], q(4), 0, H3, 4) is None
def test_check_syndrome_mismatch():
    assert inv.check_shot([0,1,1,0], q(0), 1, H3, 4) == "syndrome mismatch: dets 0110 corr 0100"
def test_check_observable_mismatch():
    assert inv.check_shot([0,0,0,1], q(2), 0, H3, 4) == "observable mismatch: pred 0 corr 1"
def test_read_b8_one_byte_per_shot(tmp_path):
    p = tmp_path / "a.b8"; p.write_bytes(b"\x09\x02")
    assert inv.read_b8(str(p), 4) == [[1,0,0,1],[0,1,0,0]]
def test_read_b8_two_bytes_per_shot(tmp_path):
    p = tmp_path / "b.b8"; p.write_bytes(b"\x08\x00\x10\x01")
    assert inv.read_b8(str(p), 12) == [[0,0,0,1]+[0]*8, [0,0,0,0,1,0,0,0,1,0,0,0]]
def test_read_b8_bad_size(tmp_path):
    p = tmp_path / "c.b8"; p.write_bytes(b"\x00\x00\x00")
    with pytest.raises(ValueError, match="bad .dets.b8 size 3 for NBYTES 2"):
        inv.read_b8(str(p), 12)

def test_read_01_rejects_bad_lines(tmp_path):
    p = tmp_path / "a.01"; p.write_text("010\n110\n")
    assert inv.read_01(str(p), 3) == [[0,1,0],[1,1,0]]
    p.write_text("01\n"); pytest.raises(ValueError, inv.read_01, str(p), 3)
    p.write_text("012\n"); pytest.raises(ValueError, inv.read_01, str(p), 3)

def _files(tmp_path):
    g = tmp_path / "d3_r1.edges"
    g.write_text("QECGRAPH v1 3 1 4 9\n" + "".join(f"{u} {v} {o}\n" for u, v, o in H3))
    d = tmp_path / "s.dets.b8"; d.write_bytes(b"\x06\x06\x08")
    c = tmp_path / "p.corr.01"
    c.write_text("".join("".join(map(str, x)) + "\n" for x in (q(4), q(0), q(2))))
    p = tmp_path / "p.pred.01"; p.write_text("0\n1\n0\n")
    return str(g), str(d), str(c), str(p)

def test_check_files_counts_and_fail_lines(tmp_path):
    assert inv.check_files(*_files(tmp_path)) == (3, 2, [
        "shot 1: syndrome mismatch: dets 0110 corr 0100",
        "shot 2: observable mismatch: pred 0 corr 1"])

def test_cli_prints_summary_and_exit_code(tmp_path):
    g, d, c, p = _files(tmp_path)
    run = lambda corr, pred: subprocess.run(
        [sys.executable, str(ROOT / "model" / "invariant.py"), "--graph", g, "--dets", d,
         "--corr", corr, "--pred", pred], capture_output=True, text=True)
    r = run(c, p)
    assert r.returncode == 1
    assert r.stdout.splitlines()[0] == "INVARIANT shots=3 fail=2"
    pathlib.Path(c).write_text("".join("".join(map(str, x)) + "\n" for x in (q(4), q(4), q(2))))
    pathlib.Path(p).write_text("0\n0\n1\n")
    pathlib.Path(d).write_bytes(b"\x06\x06\x08")
    r = run(c, p)
    assert (r.returncode, r.stdout) == (0, "INVARIANT shots=3 fail=0\n")
