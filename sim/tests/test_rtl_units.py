import pathlib, subprocess, pytest
ROOT = pathlib.Path(__file__).resolve().parents[2]
SIM = ROOT / "sim"
CAP8 = ["systemd-run", "--user", "--scope", "--quiet", "-p", "MemoryMax=8G", "-p", "MemorySwapMax=0"]
CAP4 = ["systemd-run", "--user", "--scope", "--quiet", "-p", "MemoryMax=4G", "-p", "MemorySwapMax=0"]

UNITS = [("smoke", 3, 1)]          # more units are appended below
UNITS += [("qec_pkg", 3, 1), ("qec_pkg", 5, 5), ("qec_pkg", 11, 1), ("qec_pkg", 11, 11)]
UNITS += [("qec_pkg", 7, 7), ("qec_pkg", 9, 9)]
UNITS += [("qec_reduce", 3, 1)]
UNITS += [("qec_stats", 3, 1)]
UNITS += [("qec_axil", 3, 1)]
UNITS += [("qec_edge", 3, 1)]
UNITS += [("qec_pe", 3, 1)]
UNITS += [("qec_axis_out", 3, 1), ("qec_axis_out", 11, 1)]
UNITS += [("qec_ctrl", 3, 1)]
UNITS += [("qec_axis_in", 5, 5)]
UNITS += [("qec_core", 3, 1), ("qec_core", 3, 3), ("qec_core", 5, 1), ("qec_core", 5, 5)]
UNITS += [("qec_top", 3, 1), ("qec_top", 11, 11)]

def mk(*args):
    return subprocess.run(["make", "-s", "-C", str(SIM), *args], capture_output=True,
                          text=True, check=True).stdout.strip()

def build_and_run(unit, d, r):
    b = subprocess.run(CAP8 + ["make", "-s", "-C", str(SIM), f"UNIT={unit}", f"D={d}", f"ROUNDS={r}", "unit"],
                       stdin=subprocess.DEVNULL, capture_output=True, text=True)
    assert b.returncode == 0, b.stdout + b.stderr
    binp = mk(f"UNIT={unit}", f"D={d}", f"ROUNDS={r}", "print-unit-bin")
    return subprocess.run(CAP4 + [binp], stdin=subprocess.DEVNULL, capture_output=True, text=True)

def test_print_unit_bin():
    assert mk("UNIT=qec_axil", "D=3", "ROUNDS=1", "print-unit-bin") == \
        str(SIM / "obj_dir_unit_qec_axil_d3_r1" / "Vtb_qec_axil")

@pytest.mark.parametrize("unit,d,r", UNITS, ids=[f"{u}_d{d}_r{r}" for u, d, r in UNITS])
def test_unit(unit, d, r):
    p = build_and_run(unit, d, r)
    assert p.returncode == 0, p.stdout + p.stderr
    assert f"PASS tb_{unit} checks=" in p.stdout
    assert "FAIL" not in p.stdout

# Elaboration cost: the port wiring of qec_core must elaborate in
# O(NEDGE). With the old per-port edge scans, the d11_r11 lint ran past 420 s; with the qec_pkg
# PORTS table it takes about 27 s on a loaded machine. The 180 s limit catches a return to the scans.
LINT_LIMIT_S = 180

def test_lint_d11_r11_elaborates_fast():
    # timeout signals its whole process group, so make and verilator both stop at the limit
    p = subprocess.run(CAP8 + ["timeout", str(LINT_LIMIT_S), "make", "-s", "-C", str(SIM), "D=11",
                               "ROUNDS=11", "lint"],
                       stdin=subprocess.DEVNULL, capture_output=True, text=True)
    assert p.returncode != 124, f"verilator --lint-only of qec_top at d11_r11 took more than {LINT_LIMIT_S} s"
    assert p.returncode == 0, p.stdout + p.stderr
