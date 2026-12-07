import hashlib, json, pathlib, subprocess, sys, zipfile
ROOT = pathlib.Path(__file__).resolve().parents[2]
T = ROOT / "tools" / "pack_overlay.py"

REF = (ROOT / "tools" / "tests" / "fixtures" / "ref_SUMMARY.txt").read_text()
H1, H2 = "a" * 64, "b" * 64
QEC_LINES = (f"code distance D   5\nrounds            5\nNZDET             72\n"
             f"mm2s framer BEATS 2\ngit HEAD          660fdad (clean)\n"
             f"rtl sha256        {H1}  qec_axi.v\nrtl sha256        {H2}  qec_core.sv\n")

def mk(tmp, hwh_name="hw/qec_bd.hwh", sha=None, base=REF, extra=QEC_LINES):
    """A build directory: SUMMARY.txt is the met reference fixture with the qec lines added."""
    b = tmp / "d5_r5"; b.mkdir()
    (b / "qec_zcu104.bit").write_bytes(b"BIT")
    with zipfile.ZipFile(b / "qec_zcu104.xsa", "w") as z:
        z.writestr(hwh_name, "<hwh/>")
    sha = sha or hashlib.sha256(b"BIT").hexdigest()
    text = base.replace("f59a8cf2afe2617dc7eb596f2be51832e06e00d8d532f18a46fcb6fd237163bc", sha)
    (b / "SUMMARY.txt").write_text(text + extra)
    return b

def run(*a): return subprocess.run([sys.executable, str(T), *map(str, a)], capture_output=True, text=True)

def test_pack(tmp_path):
    r = run(mk(tmp_path), tmp_path / "ov")
    assert r.returncode == 0, r.stderr
    j = json.loads((tmp_path / "ov" / "overlay.json").read_text())
    assert (j["d"], j["rounds"], j["pl_clk0_mhz"]) == (5, 5, 150)
    assert j["bit_sha256"] == hashlib.sha256(b"BIT").hexdigest()
    assert (tmp_path / "ov" / "qec_zcu104.hwh").read_text() == "<hwh/>"
    assert j["rtl_sha256"] == {"qec_axi.v": H1, "qec_core.sv": H2}
    assert j["git_head"] == "660fdad (clean)" and j["framer_beats"] == 2 and j["whs_ns"] == 0.005

def test_missing_hwh(tmp_path):
    r = run(mk(tmp_path, hwh_name="other.hwh"), tmp_path / "ov")
    assert r.returncode == 1 and "qec_bd.hwh not found" in r.stderr and "(found: other.hwh)" in r.stderr

def test_sha_mismatch(tmp_path):
    r = run(mk(tmp_path, sha="0" * 64), tmp_path / "ov")
    assert r.returncode == 1 and f"!= SUMMARY.txt {'0' * 64}" in r.stderr

def test_timing_not_met_refused(tmp_path):
    base = REF.replace("all user specified timing constraints are met", "TIMING NOT MET")
    r = run(mk(tmp_path, base=base), tmp_path / "ov")
    assert r.returncode == 1 and "timing not met: 'TIMING NOT MET'" in r.stderr
    assert not (tmp_path / "ov").exists()

def test_negative_whs_refused(tmp_path):
    r = run(mk(tmp_path, base=REF.replace("WHS               0.005 ns", "WHS               -0.012 ns")),
            tmp_path / "ov")
    assert r.returncode == 1 and "WHS -0.012 ns is negative" in r.stderr

def test_setup_failing_refused(tmp_path):
    r = run(mk(tmp_path, base=REF.replace("setup failing     0 of", "setup failing     3 of")),
            tmp_path / "ov")
    assert r.returncode == 1 and "setup failing 3 endpoints" in r.stderr

def test_no_rtl_hash_refused(tmp_path):
    r = run(mk(tmp_path, extra=QEC_LINES.split("rtl sha256")[0]), tmp_path / "ov")
    assert r.returncode == 1 and "rtl sha256 not found" in r.stderr

def test_no_framer_refused(tmp_path):
    r = run(mk(tmp_path, extra=QEC_LINES.replace("mm2s framer BEATS 2\n", "")), tmp_path / "ov")
    assert r.returncode == 1 and "mm2s framer BEATS not found" in r.stderr

def test_wrong_framer_beats_refused(tmp_path):
    r = run(mk(tmp_path, extra=QEC_LINES.replace("BEATS 2", "BEATS 1")), tmp_path / "ov")
    assert r.returncode == 1 and "mm2s framer BEATS 1, expected 2 for d5_r5" in r.stderr
