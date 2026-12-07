import pathlib, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
CMP = ROOT / "model" / "compare.py"
G3 = ROOT / "sim" / "graphs" / "d3_r1.edges"

def w(d, name, pred, corr):
    (d / f"{name}.pred.01").write_text(pred); (d / f"{name}.corr.01").write_text(corr)

def run(*a): return subprocess.run([sys.executable, str(CMP), *map(str, a)], capture_output=True, text=True)

def test_identical(tmp_path):
    w(tmp_path, "a", "0\n1\n", "000010000\n001000000\n"); w(tmp_path, "b", "0\n1\n", "000010000\n001000000\n")
    r = run(tmp_path / "a", tmp_path / "b")
    assert r.returncode == 0 and r.stdout.splitlines()[-1] == "MATCH: 2 shots, 0 fail"

def test_one_shot_differs(tmp_path):
    w(tmp_path, "a", "0\n1\n", "000010000\n001000000\n"); w(tmp_path, "b", "0\n1\n", "000010000\n001010000\n")
    r = run(tmp_path / "a", tmp_path / "b")
    assert r.returncode == 1
    assert "FAIL shot 1 corr_diff_edges=[4] pred A=1 B=1" in r.stdout
    assert r.stdout.splitlines()[-1] == "MISMATCH: 2 shots, 1 fail"

def test_shot_count_differs(tmp_path):
    w(tmp_path, "a", "0\n0\n", "0\n0\n"); w(tmp_path, "b", "0\n0\n0\n", "0\n0\n0\n")
    r = run(tmp_path / "a", tmp_path / "b")
    assert r.returncode == 1 and "ERROR shot counts differ: A 2, B 3" in r.stdout

def test_missing_file(tmp_path):
    r = run(tmp_path / "nope", tmp_path / "nope2")
    assert r.returncode == 1 and "ERROR cannot read" in r.stdout

def test_empty_is_failure(tmp_path):
    w(tmp_path, "a", "", ""); w(tmp_path, "b", "", "")
    r = run(tmp_path / "a", tmp_path / "b")
    assert r.returncode == 1 and "ERROR no shots" in r.stdout

def test_dir_mode_totals(tmp_path):
    A, B = tmp_path / "A", tmp_path / "B"; A.mkdir(); B.mkdir()
    w(A, "x", "0\n", "0\n"); w(B, "x", "0\n", "0\n")
    w(A, "y", "0\n1\n", "0\n1\n"); w(B, "y", "0\n0\n", "0\n1\n")
    r = run("--dir", A, B)
    assert r.returncode == 1
    assert "PASS x shots=1" in r.stdout and "FAIL y shots=2 fail=1" in r.stdout
    assert r.stdout.splitlines()[-1] == "TOTAL 2 files, 3 shots: 2 pass, 1 fail"

# Beyond the basic cases above: the pred-only difference, --per-shot, the 20-line cap, malformed lines,
# edge-count mismatch, --quiet, a file present in one dir only, and --graph/--dets.

def test_pred_only_differs(tmp_path):
    w(tmp_path, "a", "0\n", "000010000\n"); w(tmp_path, "b", "1\n", "000010000\n")
    r = run(tmp_path / "a", tmp_path / "b")
    assert r.returncode == 1 and "FAIL shot 0 corr_diff_edges=[] pred A=0 B=1" in r.stdout

def test_per_shot_prints_pass_lines(tmp_path):
    w(tmp_path, "a", "0\n1\n", "00\n01\n"); w(tmp_path, "b", "0\n1\n", "00\n11\n")
    r = run(tmp_path / "a", tmp_path / "b", "--per-shot")
    assert r.stdout.splitlines() == ["PASS shot 0", "FAIL shot 1 corr_diff_edges=[0] pred A=1 B=1",
                                     "MISMATCH: 2 shots, 1 fail"]
    assert "PASS shot" not in run(tmp_path / "a", tmp_path / "b").stdout

def test_fail_lines_capped_at_20(tmp_path):
    w(tmp_path, "a", "0\n" * 25, "0\n" * 25); w(tmp_path, "b", "1\n" * 25, "0\n" * 25)
    r = run(tmp_path / "a", tmp_path / "b")
    assert sum(ln.startswith("FAIL shot") for ln in r.stdout.splitlines()) == 20
    assert r.stdout.splitlines()[-1] == "MISMATCH: 25 shots, 25 fail"

def test_bad_line_is_error(tmp_path):
    w(tmp_path, "a", "0\n", "0x0\n"); w(tmp_path, "b", "0\n", "000\n")
    r = run(tmp_path / "a", tmp_path / "b")
    assert r.returncode == 1 and "ERROR" in r.stdout and "line 0" in r.stdout

def test_edge_count_differs(tmp_path):
    w(tmp_path, "a", "0\n", "000\n"); w(tmp_path, "b", "0\n", "0000\n")
    r = run(tmp_path / "a", tmp_path / "b")
    assert r.returncode == 1 and "ERROR edge counts differ: A 3, B 4" in r.stdout

def test_dir_quiet_and_missing(tmp_path):
    A, B = tmp_path / "A", tmp_path / "B"; A.mkdir(); B.mkdir()
    w(A, "x", "0\n", "0\n"); w(B, "x", "0\n", "0\n")
    w(A, "z", "0\n", "0\n")
    r = run("--dir", A, B, "--quiet")
    assert r.returncode == 1 and "PASS x" not in r.stdout
    assert "FAIL z shots=0 fail=0 errors=1: missing in B" in r.stdout
    assert r.stdout.splitlines()[-1] == "TOTAL 2 files, 1 shots: 1 pass, 0 fail"

def test_dir_all_pass_and_empty(tmp_path):
    A, B = tmp_path / "A", tmp_path / "B"; A.mkdir(); B.mkdir()
    r = run("--dir", A, B)
    assert r.returncode == 1 and r.stdout.splitlines()[-1] == "TOTAL 0 files, 0 shots: 0 pass, 0 fail"
    w(A, "x", "0\n1\n", "0\n1\n"); w(B, "x", "0\n1\n", "0\n1\n")
    r = run("--dir", A, B)
    assert r.returncode == 0 and r.stdout.splitlines()[-1] == "TOTAL 1 files, 2 shots: 2 pass, 0 fail"

def test_graph_invariant(tmp_path):
    # H3 shots: q4 error (Z1, Z2 = byte 0x06), then a clean shot.
    dets = tmp_path / "s.dets.b8"; dets.write_bytes(b"\x06\x00")
    w(tmp_path, "a", "0\n0\n", "000010000\n000000000\n"); w(tmp_path, "b", "0\n0\n", "000010000\n000000000\n")
    r = run(tmp_path / "a", tmp_path / "b", "--graph", G3, "--dets", dets)
    assert r.returncode == 0 and "INVARIANT A fail=0 B fail=0" in r.stdout
    assert r.stdout.splitlines()[-1] == "MATCH: 2 shots, 0 fail"
    # Both sides agree bit for bit but violate the invariant: still exit 1.
    w(tmp_path, "a", "0\n0\n", "100000000\n000000000\n"); w(tmp_path, "b", "0\n0\n", "100000000\n000000000\n")
    r = run(tmp_path / "a", tmp_path / "b", "--graph", G3, "--dets", dets)
    assert r.returncode == 1 and "INVARIANT A fail=1 B fail=1" in r.stdout
    assert r.stdout.splitlines()[-1] == "MISMATCH: 2 shots, 0 fail"

def test_graph_needs_dets(tmp_path):
    w(tmp_path, "a", "0\n", "0\n"); w(tmp_path, "b", "0\n", "0\n")
    r = run(tmp_path / "a", tmp_path / "b", "--graph", G3)
    assert r.returncode == 2 and "--graph and --dets go together" in r.stderr

def test_model_output_against_itself(tmp_path):
    # The real consumer: model/qec_model.py output (the model CLI) compared with itself.
    dets = tmp_path / "s.dets.b8"; dets.write_bytes(b"\x06\x00\x08\x09")
    m = subprocess.run([sys.executable, str(ROOT / "model" / "qec_model.py"), "--graph", str(G3),
                        "--dets", str(dets), "--out", str(tmp_path / "m")], capture_output=True, text=True)
    assert m.returncode == 0, m.stderr
    r = run(tmp_path / "m", tmp_path / "m", "--graph", G3, "--dets", dets)
    assert r.returncode == 0 and "INVARIANT A fail=0 B fail=0" in r.stdout
    assert r.stdout.splitlines()[-1] == "MATCH: 4 shots, 0 fail"
