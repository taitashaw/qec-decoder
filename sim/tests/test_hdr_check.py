# sim/tests/test_hdr_check.py: the header and counter compare that completes the SPEC 6.4 check.
import json, pathlib, subprocess, sys
import numpy as np
ROOT = pathlib.Path(__file__).resolve().parents[2]
HC = ROOT / "sim" / "hdr_check.py"
sys.path.insert(0, str(ROOT / "sw"))
import qec_stream as s

CNT = {"SHOTS_IN": 3, "SHOTS_DONE": 3, "LEN_ERRS": 0, "OVERFLOWS": 0, "PRED_ONES": 1, "EVENTS_TOTAL": 4}

def write(tmp, rtl_hdrs, model_hdrs, rtl_cnt=CNT, model_cnt=CNT):
    """d3_r1 (NEDGE 9, RES_BEATS 2): RTL .res.bin + .json, model .hdr.u64 + .counters.json."""
    words = []
    for h in rtl_hdrs:
        words += [h, 0]
    (tmp / "r.res.bin").write_bytes(np.array(words, dtype="<u8").tobytes())
    (tmp / "r.json").write_text(json.dumps({"d": 3, "rounds": 1, "counters": rtl_cnt}))
    (tmp / "m.hdr.u64").write_bytes(np.array(model_hdrs, dtype="<u8").tobytes())
    (tmp / "m.counters.json").write_text(json.dumps(model_cnt))
    return subprocess.run([sys.executable, str(HC), str(tmp / "r"), str(tmp / "m"), "--name", "x"],
                          capture_output=True, text=True)

H = [s.make_header(0, 0, 0, 1, 0, 0), s.make_header(1, 0, 0, 2, 1, 0), s.make_header(0, 0, 0, 1, 2, 0)]

def test_match_ignores_cycles(tmp_path):
    rtl = [h | (37 << 32) for h in H]
    r = write(tmp_path, rtl, H)
    assert r.returncode == 0, r.stdout
    assert r.stdout.splitlines() == ["HDR x MATCH: 3 shots, 0 fail", "COUNTERS x MATCH"]

def test_seq_wrong_fails(tmp_path):
    bad = list(H); bad[2] = s.make_header(0, 0, 0, 1, 3, 0)
    r = write(tmp_path, bad, H)
    assert r.returncode == 1
    assert "HDR x FAIL shot 2 field=SEQ A=3 B=2" in r.stdout and "HDR x MISMATCH: 3 shots, 1 fail" in r.stdout

def test_num_events_wrong_fails(tmp_path):
    bad = list(H); bad[0] = s.make_header(0, 0, 0, 2, 0, 0)
    r = write(tmp_path, bad, H)
    assert r.returncode == 1 and "field=NUM_EVENTS" in r.stdout

def test_counter_mismatch_fails(tmp_path):
    r = write(tmp_path, H, H, rtl_cnt=dict(CNT, SHOTS_IN=2))
    assert r.returncode == 1 and "COUNTERS x MISMATCH SHOTS_IN rtl=2 model=3" in r.stdout

def test_dir_mode_total(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"; a.mkdir(); b.mkdir()
    write(a, H, H)
    for f in ("m.hdr.u64", "m.counters.json"):
        (a / f).rename(b / f.replace("m.", "r."))
    r = subprocess.run([sys.executable, str(HC), "--dir", str(a), str(b)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout
    assert r.stdout.splitlines()[-1] == "HDR TOTAL 1 files: 1 match, 0 fail"
