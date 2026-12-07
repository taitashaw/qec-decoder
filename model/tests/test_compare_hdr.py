import pathlib, subprocess, sys
import numpy as np
ROOT = pathlib.Path(__file__).resolve().parents[2]
CMP = ROOT / "model" / "compare.py"

def w(p, words): np.array(words, dtype="<u8").tofile(p)
def run(*a): return subprocess.run([sys.executable, str(CMP), *map(str, a), "--hdr"],
                                   capture_output=True, text=True)

def test_cycles_ignored(tmp_path):
    w(tmp_path / "a.hdr.u64", [0x0000_0000_0100_0201]); w(tmp_path / "b.hdr.u64", [0x0000_0042_0100_0201])
    r = run(tmp_path / "a", tmp_path / "b")
    assert r.returncode == 0 and r.stdout.splitlines()[-1] == "HDR MATCH: 1 shots, 0 fail"

def test_num_events_differs(tmp_path):
    w(tmp_path / "a.hdr.u64", [0, 0x0100_0200]); w(tmp_path / "b.hdr.u64", [0, 0x0100_0300])
    r = run(tmp_path / "a", tmp_path / "b")
    assert r.returncode == 1 and "HDR FAIL shot 1 field=NUM_EVENTS A=2 B=3" in r.stdout
    assert r.stdout.splitlines()[-1] == "HDR MISMATCH: 2 shots, 1 fail"

def test_pred_reported_first(tmp_path):
    w(tmp_path / "a.hdr.u64", [0x0000_0201]); w(tmp_path / "b.hdr.u64", [0x0100_0300])
    r = run(tmp_path / "a", tmp_path / "b")
    assert "HDR FAIL shot 0 field=PRED_OBS0 A=1 B=0" in r.stdout

def test_count_differs(tmp_path):
    w(tmp_path / "a.hdr.u64", [0]); w(tmp_path / "b.hdr.u64", [0, 0])
    r = run(tmp_path / "a", tmp_path / "b")
    assert r.returncode == 1 and "ERROR shot counts differ: A 1, B 2" in r.stdout
