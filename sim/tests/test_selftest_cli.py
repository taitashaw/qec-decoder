# sim/tests/test_selftest_cli.py: a --stub run never writes the committed results.txt.
import pathlib, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
CS = ROOT / "sim" / "selftest" / "check_selftests.py"
RES = ROOT / "sim" / "selftest" / "results.txt"

def run(*a):
    return subprocess.run([sys.executable, str(CS), *a], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=60)

def test_stub_without_results_exits_2():
    before = RES.read_bytes()
    p = run("--stub")
    assert p.returncode == 2 and "--stub needs --results PATH" in p.stderr
    assert RES.read_bytes() == before

def test_stub_with_committed_path_exits_2():
    p = run("--stub", "--results", str(RES))
    assert p.returncode == 2 and "--stub needs --results PATH" in p.stderr

def test_committed_results_are_the_core_run():
    lines = RES.read_text().splitlines()
    assert "stub" not in lines[0] and lines[0].startswith("qec hand self-tests (core; flags: --randreset)")
    assert lines[-1] == "TOTAL 21: 21 pass, 0 fail"
