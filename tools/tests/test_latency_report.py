import json, pathlib, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
T = ROOT / "tools" / "latency_report.py"
sys.path.insert(0, str(ROOT / "sw"))
import qec_stream as s

# Key names: hdr_cycles and pl_counters are stored as cycles and counters.
def mk(p, d, r, cyc, shift=0, hist=None):
    p.write_text(json.dumps({"d": d, "rounds": r, "clk_mhz": 150, "hist_shift": shift, "cycles": cyc,
                             "counters": {"HIST": hist or s.hist16(cyc, shift), "CYCLES_MAX": max(cyc)}}))
    return p

def run(tmp, *js):
    return subprocess.run([sys.executable, str(T), "--out", str(tmp / "lat.md"), "--png-dir", str(tmp), *map(str, js)],
                          capture_output=True, text=True)

def test_table(tmp_path):
    a = mk(tmp_path / "a.json", 3, 1, [5, 1, 3, 9, 7, 2, 8, 4, 6, 10])
    b = mk(tmp_path / "b.json", 5, 5, [100, 120, 400])
    r = run(tmp_path, a, b)
    assert r.returncode == 0, r.stderr
    md = (tmp_path / "lat.md").read_text()
    assert "| D | ROUNDS | CLK_MHZ | shots | mean cycles | p99 cycles | p99.9 cycles | max cycles | max ns | mean cycles per round (batch decode, not streaming) | 1 us round budget cycles |" in md
    assert "| 3 | 1 | 150 | 10 | 5.50 | 10 | 10 | 10 | 66.7 | 5.50 | 150 |" in md
    assert "| 5 | 5 | 150 | 3 | 206.67 | 400 | 400 | 400 | 2666.7 | 41.33 | 150 |" in md
    assert (tmp_path / "latency_hist_d3_r1.png").stat().st_size > 0
    assert r.stdout.splitlines()[-1] == "LATENCY_REPORT 2 groups, 13 shots, worst 400 cycles (d5_r5)"

def test_hist_cross_check_fails(tmp_path):
    a = mk(tmp_path / "a.json", 3, 1, [5, 6], hist=[0] * 16)
    r = run(tmp_path, a)
    assert r.returncode == 1 and f"LATENCY_CHECK FAIL {a}: HIST" in r.stdout

def test_cycles_max_cross_check_fails(tmp_path):
    a = mk(tmp_path / "a.json", 3, 1, [5, 6])
    j = json.loads(a.read_text()); j["counters"]["CYCLES_MAX"] = 7; a.write_text(json.dumps(j))
    r = run(tmp_path, a)
    assert r.returncode == 1 and f"LATENCY_CHECK FAIL {a}: CYCLES_MAX" in r.stdout

def test_iso_files_skipped_and_groups_merge(tmp_path):
    (tmp_path / "iso").mkdir()
    a = mk(tmp_path / "a.json", 3, 1, [4, 6])
    b = mk(tmp_path / "c.json", 3, 1, [8])
    i = mk(tmp_path / "iso" / "x.json", 3, 1, [999])
    r = run(tmp_path, a, b, i)
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines()[-1] == "LATENCY_REPORT 1 groups, 3 shots, worst 8 cycles (d3_r1)"
