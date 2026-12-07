import json, pathlib, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
T = ROOT / "tools" / "board_vs_sim.py"

def w(d, base, pred, corr, cyc):
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{base}.pred.01").write_text(pred); (d / f"{base}.corr.01").write_text(corr)
    (d / f"{base}.json").write_text(json.dumps({"cycles": cyc}))

def run(b, *s):
    args = [sys.executable, str(T), "--board", str(b)]
    for x in s:
        args += ["--sim", str(x)]
    return subprocess.run(args, capture_output=True, text=True)

def test_match(tmp_path):
    B, S = tmp_path / "board", tmp_path / "sim"
    w(B, "x", "0\n1\n", "000010000\n001000000\n", [30, 31])
    w(S, "x", "0\n1\n0\n", "000010000\n001000000\n000000000\n", [30, 31, 12])
    w(B / "iso", "x", "0\n", "000010000\n", [30])
    r = run(B, S)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "NOTE x board shots 2 of sim 3" in r.stdout and "PASS x shots=2" in r.stdout
    assert "CYCLES_ISOLATED x equal=1 of 1" in r.stdout
    assert "CYCLES_STREAM x equal=2 of 2 max_board=31 max_sim=31" in r.stdout
    assert r.stdout.splitlines()[-1] == "BOARD_VS_SIM TOTAL 1 files, 2 shots: 2 pass, 0 fail; isolated cycles 1 of 1 equal"

def test_corr_mismatch(tmp_path):
    B, S = tmp_path / "board", tmp_path / "sim"
    w(B, "x", "0\n", "000010000\n", [30]); w(S, "x", "0\n", "000100000\n", [30])
    r = run(B, S)
    assert r.returncode == 1 and "FAIL x shots=1 fail=1" in r.stdout
    assert "FAIL shot 0 corr_diff_edges=[3, 4] pred A=0 B=0" in r.stdout

def test_isolated_cycles_differ(tmp_path):
    B, S = tmp_path / "board", tmp_path / "sim"
    w(B, "x", "0\n", "0\n", [30]); w(S, "x", "0\n", "0\n", [31]); w(B / "iso", "x", "0\n", "0\n", [30])
    r = run(B, S)
    assert r.returncode == 1 and "CYCLES_ISOLATED x equal=0 of 1" in r.stdout

def test_no_match(tmp_path):
    B, S = tmp_path / "board", tmp_path / "sim"
    w(B, "x", "0\n", "0\n", [1]); S.mkdir()
    r = run(B, S)
    assert r.returncode == 1 and "ERROR no board file has a Verilator match" in r.stdout
    assert "SKIP x (no Verilator output)" in r.stdout

def test_board_more_shots_than_sim(tmp_path):
    B, S = tmp_path / "board", tmp_path / "sim"
    w(B, "x", "0\n0\n", "0\n0\n", [1, 1]); w(S, "x", "0\n", "0\n", [1])
    r = run(B, S)
    assert r.returncode == 1 and "ERROR x board has 2 shots, sim 1" in r.stdout

def test_sim_json_without_cycles(tmp_path):
    B, S = tmp_path / "board", tmp_path / "sim"
    w(B, "x", "0\n", "0\n", [5]); w(S, "x", "0\n", "0\n", [5]); w(B / "iso", "x", "0\n", "0\n", [5])
    (S / "x.json").write_text(json.dumps({"tb_cycles": [9]}))
    r = run(B, S)
    assert r.returncode == 1 and f"ERROR sim json has no cycles: {S / 'x.json'}" in r.stdout

def test_first_sim_dir_with_base_wins(tmp_path):
    B, S1, S2 = tmp_path / "board", tmp_path / "sim1", tmp_path / "sim2"
    w(B, "x", "1\n", "0\n", [7]); w(B, "y", "0\n", "0\n", [7])
    w(S1, "y", "0\n", "0\n", [7])
    w(S2, "x", "1\n", "0\n", [8]); w(S2, "y", "1\n", "0\n", [7])
    r = run(B, S1, S2)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "PASS x shots=1" in r.stdout and "PASS y shots=1" in r.stdout
    assert "CYCLES_STREAM x equal=0 of 1 max_board=7 max_sim=8" in r.stdout
    assert r.stdout.splitlines()[-1] == "BOARD_VS_SIM TOTAL 2 files, 2 shots: 2 pass, 0 fail; isolated cycles 0 of 0 equal"
