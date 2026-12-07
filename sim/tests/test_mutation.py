"""Mutation harness: a bad site is rejected, a no-op mutant is not caught, rtl/ is untouched.

The mutant site is the tie compare line in rtl/qec_pe.sv (mutant tie_lt_le).
"""
import hashlib, os, pathlib, subprocess
ROOT = pathlib.Path(__file__).resolve().parents[2]
# The tests write their evidence under build/mutant/ (not committed), so a test run leaves the
# committed build/evidence files unchanged.
EV = ROOT / "build" / "mutant" / "evidence"
ENV = {**os.environ, "QEC_EVIDENCE_DIR": str(EV)}
RM = ROOT / "sim" / "mutation" / "run_mutant.sh"
SITE = ROOT / "rtl" / "qec_pe.sv"
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def line_of(n): return SITE.read_text().splitlines()[n - 1]

MUT_LINE = 39                         # rtl/qec_pe.sv: the SPEC 4.5 S4-c tie compare
MUT_OLD = "nb_cid[k] < best_cid"      # tie_lt_le replaces it with "nb_cid[k] <= best_cid"


def test_mutant_site_is_the_tie_compare():
    assert line_of(MUT_LINE).count(MUT_OLD) == 1
    assert "tie compare" in line_of(MUT_LINE)


def test_bad_line_rejected():
    r = subprocess.run([str(RM), "bad", "rtl/qec_pe.sv", "1", "NO_SUCH_TEXT_XYZ", "x"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, env=ENV)
    assert r.returncode == 2
    assert "line 1 of rtl/qec_pe.sv does not contain 'NO_SUCH_TEXT_XYZ' exactly once" in r.stderr


def test_noop_mutant_not_caught_and_tree_untouched():
    n = MUT_LINE                      # same line as the real mutant
    old = MUT_OLD
    before = sha(SITE)
    r = subprocess.run([str(RM), "noop", "rtl/qec_pe.sv", str(n), old, old + " /* noop */"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, env=ENV)
    assert r.returncode == 1, r.stdout[-2000:] + r.stderr[-2000:]
    s = (EV / "mutant_noop_summary.txt").read_text().splitlines()
    assert s[-1] == "MUTANT NOT CAUGHT" and "CAUGHT_BY compare: no" in s
    for k in ("invariant", "selftest", "faults"):
        assert f"CAUGHT_BY {k}: no" in s
    assert sha(SITE) == before
    assert (ROOT / "build" / "mutant" / "noop" / "rtl" / "qec_pe.sv").read_text().splitlines()[n - 1] \
        == line_of(n).replace(old, old + " /* noop */")


VAL_LINE = 38                                        # rtl/qec_pe.sv: the port scan of the tie compare
VAL_OLD = "for (int k = 0; k < MAXDEG; k++)"
VAL_NEW = "for (int k = MAXDEG - 1; k >= 0; k--)"     # strict < kept: highest port wins a tie


def test_value_tie_mutant_caught_by_bit_exact_mismatch():
    """SPEC 4.12 item 1 (tie-break by highest edge index) must be caught by value, not by a hang."""
    assert line_of(VAL_LINE).count(VAL_OLD) == 1
    before = sha(SITE)
    r = subprocess.run([str(RM), "tie_hi_port", "rtl/qec_pe.sv", str(VAL_LINE), VAL_OLD, VAL_NEW],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, env=ENV)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    s = (EV / "mutant_tie_hi_port_summary.txt").read_text().splitlines()
    assert s[-1] == "MUTANT CAUGHT" and "CAUGHT_BY compare: yes" in s
    assert any(x.startswith("compare catch d3_r1_xall: bit-exact difference in ") for x in s)
    assert not any("RTL gave no result" in x for x in s)
    assert not any("result timeout" in x for x in s)
    assert sha(SITE) == before


HDR_SITE = ROOT / "rtl" / "qec_axis_out.sv"
HDR_LINE = 77                                   # the header beat: {CYCLES, SEQ, NUM_EVENTS, reserved, ...}
HDR_OLD = "5'b0, res_overflow"
HDR_NEW = "5'b00001, res_overflow"              # reserved bit 3 set: pred and corr unchanged


def test_header_only_mutant_caught_by_header_compare():
    """A mutant that changes only header bits (here the reserved bits) is caught by value through
    sim/hdr_check.py, though every pred and corr compare prints MATCH."""
    assert HDR_SITE.read_text().splitlines()[HDR_LINE - 1].count(HDR_OLD) == 1
    before = sha(HDR_SITE)
    r = subprocess.run([str(RM), "hdr_rsvd", "rtl/qec_axis_out.sv", str(HDR_LINE), HDR_OLD, HDR_NEW],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, env=ENV)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    s = (EV / "mutant_hdr_rsvd_summary.txt").read_text().splitlines()
    assert s[-1] == "MUTANT CAUGHT" and "CAUGHT_BY compare: yes" in s
    assert not any(x.startswith("compare catch") and "bit-exact" in x for x in s)
    assert any(x.startswith("compare d3_r1_xall: MATCH: 16 shots, 0 fail") for x in s)
    assert "compare catch d3_r1_xall: header difference in 16 shot(s)" in s
    assert not any(x.startswith("ERROR") for x in s)
    assert sha(HDR_SITE) == before


def test_build_breaking_mutant_is_run_error_not_catch():
    """A mutant that does not compile must end MUTANT RUN ERROR (exit 3), never a catch."""
    r = subprocess.run([str(RM), "broken", "rtl/qec_pe.sv", str(VAL_LINE), VAL_OLD, "for (int k = 0; k < MAXDEG; k++) ((("],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, env=ENV)
    assert r.returncode == 3, r.stdout[-2000:] + r.stderr[-2000:]
    s = (EV / "mutant_broken_summary.txt").read_text().splitlines()
    assert s[-1] == "MUTANT RUN ERROR"


# Catch rules (sim/mutation/classify.sh, sourced by run_mutant.sh), tested branch by branch on
# step outputs, with no RTL build.
CLS = ROOT / "sim" / "mutation" / "classify.sh"
TRACEBACK = ('Traceback (most recent call last):\n  File "check_selftests.py", line 1, in <module>\n'
             "ModuleNotFoundError: No module named 'numpy'")


def classify(fn, out, rc, tag=None):
    """Run classify_<fn> on (out, rc) under set -euo pipefail; return (caught, err, summary)."""
    flag = "c_sel" if fn == "selftest" else "c_flt"
    args = '"$OUT" "$RC"' + (' "$TAG"' if tag else "")
    script = (f'set -euo pipefail\n. "{CLS}"\nsummary=()\nc_sel=no c_flt=no err=0\n'
              f'classify_{fn} {args}\n'
              f'echo "CAUGHT=${flag}"\necho "ERR=$err"\nprintf "S=%s\\n" "${{summary[@]}}"\n')
    env = {"OUT": out, "RC": str(rc), "TAG": tag or "", "PATH": "/usr/bin:/bin"}
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True,
                       stdin=subprocess.DEVNULL, env=env)
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    caught = lines[0] == "CAUGHT=yes"
    err = lines[1] == "ERR=1"
    return caught, err, [x[2:] for x in lines[2:]]


def test_selftest_rules():
    # A counted failure is a catch, whatever the exit code.
    assert classify("selftest", "TOTAL 21: 15 pass, 6 fail", 1)[:2] == (True, False)
    # All pass, exit 0: no catch, no error.
    assert classify("selftest", "TOTAL 21: 21 pass, 0 fail", 0)[:2] == (False, False)
    # Script crash: nonzero exit, no TOTAL line. Run error, never a catch.
    c, e, s = classify("selftest", TRACEBACK, 1)
    assert (c, e) == (False, True)
    assert "selftest: no TOTAL line (exit 1)" in s
    assert "ERROR selftest: no TOTAL line with fail > 0 to explain exit 1" in s
    # fail = 0 but a nonzero exit: run error.
    assert classify("selftest", "TOTAL 21: 21 pass, 0 fail", 2)[:2] == (False, True)
    # Exit 0 but no TOTAL line (truncated output): run error.
    assert classify("selftest", "t00_empty pass", 0)[:2] == (False, True)
    # Empty output with exit 0: run error.
    assert classify("selftest", "", 0)[:2] == (False, True)


def test_faults_rules():
    t = "d3_r1"
    assert classify("faults", "FAULTS shots=33 logical_fail=4", 1, t)[:2] == (True, False)
    assert classify("faults", "FAULTS shots=33 logical_fail=0", 0, t)[:2] == (False, False)
    c, e, s = classify("faults", "FAULTS shots=33 logical_fail=0", 1, t)
    assert (c, e) == (False, True) and "ERROR faults d3_r1: logical_fail=0 but exit 1" in s
    short = "check_faults.py: run/d3_r1_xfaults1.rtl.pred.01 has 7 shots, run/d3_r1_xfaults1.obs.01 has 33"
    assert classify("faults", short, 1, t)[:2] == (True, False)
    # 0 RTL shots: a tool error, not a catch
    zero = "check_faults.py: run/d3_r1_xfaults1.rtl.pred.01 has 0 shots, run/d3_r1_xfaults1.obs.01 has 33"
    c, e, s = classify("faults", zero, 1, t)
    assert (c, e) == (False, True) and "ERROR faults d3_r1: RTL gave 0 shots, a tool error, not a catch" in s
    # More pred lines than obs lines is not a short RTL run: run error.
    long_ = "check_faults.py: run/d3_r1_xfaults1.rtl.pred.01 has 40 shots, run/d3_r1_xfaults1.obs.01 has 33"
    assert classify("faults", long_, 1, t)[:2] == (False, True)
    # Crash (traceback, no FAULTS line), nonzero exit: run error.
    c, e, s = classify("faults", TRACEBACK, 1, t)
    assert (c, e) == (False, True)
    assert "faults d3_r1: no FAULTS line (exit 1)" in s
    assert "ERROR faults d3_r1: no FAULTS line or short-pred message to explain exit 1" in s
    # Another check_faults.py message (not short pred), and empty output: run error.
    assert classify("faults", "check_faults.py: cannot read obs file", 1, t)[:2] == (False, True)
    assert classify("faults", "", 0, t)[:2] == (False, True)


def classify_header(out, rc, hang=0, tag="d3_r1_xall"):
    """Run classify_header; return (c_cmp, err, cmp_kind, summary)."""
    script = (f'set -euo pipefail\n. "{CLS}"\nsummary=()\ncmp_kind=()\nc_cmp=no err=0\n'
              'classify_header "$OUT" "$RC" "$TAG" "$HANG"\n'
              'echo "CAUGHT=$c_cmp"\necho "ERR=$err"\n'
              'for k in "${cmp_kind[@]}"; do echo "K=$k"; done\n'
              'printf "S=%s\\n" "${summary[@]}"\n')
    env = {"OUT": out, "RC": str(rc), "TAG": tag, "HANG": str(hang), "PATH": "/usr/bin:/bin"}
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True,
                       stdin=subprocess.DEVNULL, env=env)
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    return (lines[0] == "CAUGHT=yes", lines[1] == "ERR=1",
            [x[2:] for x in lines[2:] if x.startswith("K=")],
            [x[2:] for x in lines[2:] if x.startswith("S=")])


HDR_OK = "HDR t MATCH: 16 shots, 0 fail\nCOUNTERS t MATCH"


def test_header_rules():
    """sim/hdr_check.py output after each compare: a header-only mutant is caught by value."""
    # Clean: no catch, no error.
    assert classify_header(HDR_OK, 0)[:3] == (False, False, [])
    # Header-only mutant (reserved bits, SEQ or NUM_EVENTS): caught by the header compare.
    out = ("HDR t FAIL shot 0 field=RSVD A=1 B=0\nHDR t MISMATCH: 16 shots, 16 fail\n"
           "COUNTERS t MATCH")
    c, e, k, s = classify_header(out, 1)
    assert (c, e) == (True, False)
    assert k == ["d3_r1_xall: header difference in 16 shot(s)"]
    assert any(x.startswith("header d3_r1_xall: HDR t MISMATCH: 16 shots, 16 fail") for x in s)
    # A counter difference alone is a catch, one kind line per counter.
    out = ("HDR t MATCH: 16 shots, 0 fail\nCOUNTERS t MISMATCH PRED_ONES rtl=3 model=2\n"
           "COUNTERS t MISMATCH EVENTS_TOTAL rtl=9 model=8")
    c, e, k, _ = classify_header(out, 1)
    assert (c, e) == (True, False)
    assert k == ["d3_r1_xall: counter difference PRED_ONES rtl=3 model=2",
                 "d3_r1_xall: counter difference EVENTS_TOTAL rtl=9 model=8"]
    # No header result after a full RTL run (missing .res.bin or .json): run error.
    c, e, k, s = classify_header("ERROR t: [Errno 2] No such file", 1)
    assert (c, e, k) == (False, True, [])
    assert "ERROR header d3_r1_xall: no HDR summary or COUNTERS line (exit 1)" in s
    # Same after a short (hung) RTL run: expected, no error, no extra catch.
    c, e, k, s = classify_header("ERROR t: [Errno 2] No such file", 1, hang=1)
    assert (c, e, k) == (False, False, [])
    assert "header d3_r1_xall: no header result, expected after the short RTL run" in s
    # HDR line without a COUNTERS line (counters json unreadable): run error.
    c, e, _, _ = classify_header("HDR t MATCH: 16 shots, 0 fail\nERROR t: counters: 'counters'", 1)
    assert (c, e) == (False, True)
    # All MATCH but a nonzero exit: run error.
    assert classify_header(HDR_OK, 1)[:2] == (False, True)
    # MISMATCH with 0 failing shots (shot counts differ) and no short pred run: run error.
    out = "HDR t ERROR shot counts differ: A 15, B 16\nHDR t MISMATCH: 15 shots, 0 fail\nCOUNTERS t MATCH"
    assert classify_header(out, 1)[:2] == (False, True)
    assert classify_header(out, 1, hang=1)[:2] == (False, False)


def test_run_mutant_uses_the_tested_rules():
    """run_mutant.sh must source classify.sh and call every rule, not keep its own copy."""
    src = RM.read_text()
    assert '. "$here/classify.sh"' in src
    assert 'classify_selftest "$out" "$rc"' in src
    assert 'classify_faults "$out" "$rc" "d${d}_r1"' in src
    assert '"$root/sim/hdr_check.py" "$base.rtl" "$base.model" --name "$tag"' in src
    assert 'classify_header "$out" "$rc" "$tag" "$hang"' in src
    # grep -q at the end of a pipe from printf fails under pipefail on a long output (SIGPIPE)
    assert "| grep -q" not in src
    assert "logical_fail=([0-9]+)" not in src and "pass, [0-9]+ fail" not in src
