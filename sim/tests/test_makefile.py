import pathlib, subprocess
ROOT = pathlib.Path(__file__).resolve().parents[2]
SIM = ROOT / "sim"

def mk(*args):
    return subprocess.run(["make", "-s", "-C", str(SIM), *args],
                          capture_output=True, text=True, check=True).stdout.strip()

def test_print_bin_d3_r1():
    assert mk("D=3", "ROUNDS=1", "print-bin") == str(SIM / "obj_dir_d3_r1" / "Vqec_top")

def test_print_bin_trace_d5_r5():
    assert mk("D=5", "ROUNDS=5", "TRACE=1", "print-bin") == str(SIM / "obj_dir_trace_d5_r5" / "Vqec_top")

def test_print_bin_stub():
    assert mk("D=3", "ROUNDS=1", "STUB=1", "print-bin") == str(SIM / "obj_dir_stub_d3_r1" / "Vqec_top")

def test_vflags_carry_defines_and_x_flags():
    v = mk("D=5", "ROUNDS=5", "print-vflags")
    for tok in ("+define+QEC_D=5", "+define+QEC_ROUNDS=5", "--x-assign unique",
                "--x-initial unique", "--top-module qec_top", "-O3"):
        assert tok in v

def test_rtl_dir_override():
    assert mk("RTL_DIR=/x", "print-rtl").split()[0] == "/x/qec_pkg.sv"

def test_stub_lints_clean():
    r = subprocess.run(["systemd-run", "--user", "--scope", "--quiet", "-p", "MemoryMax=8G",
                        "-p", "MemorySwapMax=0", "make", "-s", "-C", str(SIM),
                        "D=3", "ROUNDS=1", "STUB=1", "lint"],
                       stdin=subprocess.DEVNULL, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
