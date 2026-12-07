# tools/tests/test_mm2s_framer.py
# Verilator unit test of boards/zcu104/hdl/qec_mm2s_framer.v at BEATS = 1, 2, 3, 7, 12 and 19
# (build_bd.tcl uses 12 at D 11 and 19 at D 13, both with ROUNDS = D), plus the mutants the
# bench must fail on: m1, m2, m3, m4, m5, m6, m10, m11 and mB. Each mutant changes one line.
# Verilator and the bench binary run under a 4G memory cap. Mutants are copies in tmp_path.
import pathlib, re, shutil, subprocess
import pytest
R = pathlib.Path(__file__).resolve().parents[2]
HDL = R / "boards" / "zcu104" / "hdl"
FRAMER = HDL / "qec_mm2s_framer.v"
CAP4 = ["systemd-run", "--user", "--scope", "--quiet", "-p", "MemoryMax=4G", "-p", "MemorySwapMax=0"]
STALLS = re.compile(r"tvalid_low=(\d+) tvalid_low_tready_high=(\d+) tready_low=(\d+) "
                    r"tready_low_mid=(\d+) mid_holds=(\d+) tvalid_gaps=(\d+) random_stalls=(\d+)")
needs_verilator = pytest.mark.skipif(shutil.which("verilator") is None, reason="verilator not installed")


def build_run(tmp_path, beats, src=FRAMER):
    obj = tmp_path / f"obj_b{beats}"
    b = subprocess.run(CAP4 + ["verilator", "--binary", "--timing", "-Wno-fatal", "-j", "4",
                               f"-GBEATS={beats}", "--top-module", "tb_qec_mm2s_framer",
                               "--Mdir", str(obj), str(src),
                               str(HDL / "tb" / "tb_qec_mm2s_framer.sv")],
                       stdin=subprocess.DEVNULL, capture_output=True, text=True)
    assert b.returncode == 0, b.stdout + b.stderr
    return subprocess.run(CAP4 + [str(obj / "Vtb_qec_mm2s_framer")], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True)


def mutant(tmp_path, old, new):
    """Copy of the framer with one line changed. The real framer file is never edited."""
    text = FRAMER.read_text()
    assert text.count(old) == 1, old
    bad = tmp_path / "qec_mm2s_framer.v"
    bad.write_text(text.replace(old, new))
    return bad


def bench_line(stdout, verdict, beats):
    lines = [l for l in stdout.splitlines() if l.startswith(f"{verdict} tb_qec_mm2s_framer BEATS={beats} ")]
    assert len(lines) == 1, stdout[-4000:]
    if verdict == "FAIL":
        # the first failed check, so the log shows why the mutant fails
        print(next(l for l in stdout.splitlines() if l.startswith("FAIL ") and l != lines[0]))
    print(lines[0])
    return lines[0]


@needs_verilator
@pytest.mark.parametrize("beats", [1, 2, 3, 7, 12, 19])
def test_framer(tmp_path, beats):
    p = build_run(tmp_path, beats)
    assert p.returncode == 0, p.stdout + p.stderr
    line = bench_line(p.stdout, "PASS", beats)
    assert "FAIL" not in p.stdout
    m = STALLS.search(line)
    assert m, line
    vlow, vlow_rhi, rlow, rlow_mid, mid_holds, gaps, rand = map(int, m.groups())
    # the stalls really happen: TVALID low with TREADY high, TREADY low with TVALID high,
    # and stalls inside the random section itself
    assert vlow >= vlow_rhi > 0 and rlow > 0 and gaps > 0 and rand > 0, line
    if beats >= 2:
        # TREADY held low in the middle of a shot (count 1 .. BEATS-2, or count 1 at BEATS 2)
        assert rlow_mid > 0 and mid_holds > 0, line


@needs_verilator
def test_pass_through_framer_fails(tmp_path):
    """m1: a framer that only forwards the DMA TLAST (no framing) fails the bench."""
    bad = mutant(tmp_path, "assign m_axis_tlast  = at_end || s_axis_tlast;",
                 "assign m_axis_tlast  = s_axis_tlast;")
    p = build_run(tmp_path, 2, bad)
    bench_line(p.stdout, "FAIL", 2)


@needs_verilator
@pytest.mark.parametrize("beats", [2, 3, 7])
def test_tready_only_count_fails(tmp_path, beats):
    """m2: the count advances on TREADY alone, ignoring TVALID. TVALID gaps with TREADY high catch it."""
    bad = mutant(tmp_path, "wire hs     = s_axis_tvalid && m_axis_tready;",
                 "wire hs     = m_axis_tready;")
    p = build_run(tmp_path, beats, bad)
    bench_line(p.stdout, "FAIL", beats)


# name: (framer line, mutant line, BEATS values)
MUTANTS = {
    # count advances on TVALID alone, ignoring TREADY
    "m3": ("wire hs     = s_axis_tvalid && m_axis_tready;", "wire hs     = s_axis_tvalid;", [2, 3, 7]),
    # count clears only at the shot end, not after an input TLAST
    "m4": ("cnt <= m_axis_tlast ? {CW{1'b0}} : cnt + 1'b1;",
           "cnt <= at_end ? {CW{1'b0}} : cnt + 1'b1;", [2, 3, 7]),
    # output TLAST at the shot end only, the input TLAST is dropped
    "m5": ("assign m_axis_tlast  = at_end || s_axis_tlast;", "assign m_axis_tlast  = at_end;", [2, 3, 7]),
    # TLAST one beat late: at BEATS 3 and 7 the value BEATS still fits the count, so no truncation
    "m6": ("localparam integer LASTI = BEATS - 1;", "localparam integer LASTI = BEATS;", [3, 7]),
    # count clears after an input TLAST only at count 0. At BEATS 1 and 2 every count is 0 or
    # BEATS - 1, so m10 and m11 equal the real framer there; they are tested at BEATS 3 and 7.
    "m10": ("cnt <= m_axis_tlast ? {CW{1'b0}} : cnt + 1'b1;",
            "cnt <= (at_end || (s_axis_tlast && cnt == {CW{1'b0}})) ? {CW{1'b0}} : cnt + 1'b1;", [3, 7]),
    # the input TLAST reaches the output only at count 0
    "m11": ("assign m_axis_tlast  = at_end || s_axis_tlast;",
            "assign m_axis_tlast  = at_end || (s_axis_tlast && cnt == {CW{1'b0}});", [3, 7]),
    # mB: the input TLAST reaches the output only while TREADY is high, so the
    # output TLAST drops while the input TLAST beat waits. The 3-cycle TREADY-low hold on that
    # beat of every short transfer catches it at BEATS 2, where random stalls alone did not.
    "mB": ("assign m_axis_tlast  = at_end || s_axis_tlast;",
           "assign m_axis_tlast  = at_end || (s_axis_tlast && m_axis_tready);", [2, 3]),
}


@needs_verilator
@pytest.mark.parametrize("name,beats", [(n, b) for n, m in MUTANTS.items() for b in m[2]])
def test_mutant_fails(tmp_path, name, beats):
    old, new, _ = MUTANTS[name]
    bad = mutant(tmp_path, old, new)
    p = build_run(tmp_path, beats, bad)
    bench_line(p.stdout, "FAIL", beats)
