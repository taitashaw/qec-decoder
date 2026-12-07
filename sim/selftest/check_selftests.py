#!/usr/bin/env python3
"""Run the hand-worked self-tests through sim/run_shot.sh and check the results.

Every expected value below was worked out by hand from SPEC sections 0, 3 and 4
(derivations in sim/selftest/NOTES.md). Nothing here re-implements the decoder.
The model compare (model/compare.py) checks the exact bits of every other syndrome.

Usage: check_selftests.py [--randreset] [--stub] [--results PATH]
  default variant: plain host timing, flops start at the Verilator default
  --randreset adds two variants: random power-up values in every flop
              (+verilator+rand+reset+2 +verilator+seed+7), and staggered AXI host timing
              (--axi-stagger)
  --stub      runs the port-exact stub (QEC_STUB=1, ID "QSTB") instead of the core.
              It needs --results PATH (exit 2 without it), so a stub run never
              writes the committed results.txt.
  --results PATH  writes the summary to PATH. Without it the summary goes to
              results.txt next to this file, except when QEC_RTL_DIR is set (sim/mutation
              mutant runs): then no summary file is written, so a mutant run never
              overwrites the committed results.txt.
Prints "PASS|FAIL [<variant>] <test>: <message>" per test and a last line
"TOTAL <n>: <p> pass, <f> fail". Exit 0 only when f = 0.
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.dirname(HERE)
ROOT = os.path.dirname(SIM)
RUN = os.path.join(SIM, "run_shot.sh")
# QEC_SELFTEST_OUT: output root (run_mutant.sh gives each mutant its own, so runs can overlap)
OUT = os.environ.get("QEC_SELFTEST_OUT") or os.path.join(ROOT, "build", "selftest")

ID_CORE = "ID 0x51454344"  # "QECD", SPEC 1.1
ID_STUB = "ID 0x51535442"  # "QSTB", sim/stub/qec_top_stub.sv

# Hand table (NOTES.md). corr_exact for t03 and t04 is the SPEC 4.10 tie-break result.
EXPECT = {
    "t00_empty":      dict(d=3, r=1, corr_exact=[], pred=0),
    "t01_bulk":       dict(d=3, r=1, corr_exact=[4], pred=0),
    "t02_boundary":   dict(d=3, r=1, corr_exact=[2], pred=1),
    "t03_chain":      dict(d=5, r=1, weight=2, must=[5], one_of=[0, 1], corr_exact=[0, 5], pred=1),
    "t04_tie":        dict(d=3, r=1, weight=1, one_of=[0, 1], corr_exact=[0], pred=1),
    "t05_meas":       dict(d=3, r=3, weight=1, edge_endpoints=(4, 8), pred=0),
    "t06_meas_first": dict(d=3, r=3, weight=1, edge_endpoints=(3, 7), pred=0),
}


def read_graph(d, r):
    """Edge list [(u, v, obs)] of sim/graphs/d<D>_r<R>.edges (SPEC 3.9)."""
    with open(os.path.join(SIM, "graphs", f"d{d}_r{r}.edges")) as f:
        lines = f.read().split("\n")
    head = lines[0].split()
    nedge = int(head[5])
    return [tuple(int(x) for x in ln.split()) for ln in lines[1:1 + nedge]]


def edge_by_endpoints(edges, a, b):
    """Index of the one edge joining a and b, found by endpoints, not by edge order."""
    hits = [e for e, (u, v, _o) in enumerate(edges) if {u, v} == {a, b}]
    if len(hits) != 1:
        raise ValueError(f"graph has {len(hits)} edge(s) with endpoints {{{a}, {b}}}")
    return hits[0]


def check_result(exp, edges, corr, pred):
    """Return '' when corr (list of set edge indices) and pred meet exp, else the reason."""
    if "edge_endpoints" in exp:
        try:
            exact = [edge_by_endpoints(edges, *exp["edge_endpoints"])]
        except ValueError as err:
            return str(err)
    else:
        exact = exp.get("corr_exact")
    if "weight" in exp and len(corr) != exp["weight"]:
        return f"weight {len(corr)}, want {exp['weight']}"
    missing = [e for e in exp.get("must", []) if e not in corr]
    if missing:
        return f"edge(s) {missing} not set"
    if "one_of" in exp and sum(e in corr for e in exp["one_of"]) != 1:
        return f"want exactly one of edges {exp['one_of']}"
    if exact is not None and corr != sorted(exact):
        return f"corr {corr}, want {sorted(exact)}"
    if pred != exp["pred"]:
        return f"pred {pred}, want {exp['pred']}"
    return ""


def run_test(name, exp, variant, extra, stub):
    b8 = os.path.join(HERE, name + ".b8")
    if not os.path.isfile(b8):
        return False, f"missing {name}.b8 (run make_selftests.py)"
    prefix = os.path.join(OUT, variant, name)
    env = dict(os.environ, QEC_D=str(exp["d"]), QEC_ROUNDS=str(exp["r"]),
               QEC_STUB="1" if stub else "0")
    p = subprocess.run([RUN, b8, prefix] + extra, env=env, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True)
    if p.returncode != 0:
        tail = p.stderr.strip().splitlines()[-1:] if p.stderr.strip() else []
        for ln in tail:
            print(f"  {variant} {name}: {ln}", file=sys.stderr)
        return False, f"simulator exit {p.returncode}"
    want_id = ID_STUB if stub else ID_CORE
    if want_id not in p.stdout.splitlines():
        got = [ln for ln in p.stdout.splitlines() if ln.startswith("ID ")]
        return False, f"ID line {got}, want '{want_id}'"
    with open(prefix + ".corr.01") as f:
        corr_lines = f.read().split()
    with open(prefix + ".pred.01") as f:
        pred_lines = f.read().split()
    if len(corr_lines) != 1 or len(pred_lines) != 1:
        return False, f"{len(corr_lines)} corr and {len(pred_lines)} pred line(s), want 1 shot"
    edges = read_graph(exp["d"], exp["r"])
    if len(corr_lines[0]) != len(edges):
        return False, f"corr line has {len(corr_lines[0])} bits, graph NEDGE {len(edges)}"
    corr = [e for e, c in enumerate(corr_lines[0]) if c == "1"]
    pred = int(pred_lines[0])
    why = check_result(exp, edges, corr, pred)
    if why:
        return False, why
    return True, f"corr {corr} pred {pred}"


def main(argv):
    args = argv[1:]
    results = None
    if "--results" in args:
        i = args.index("--results")
        if i + 1 >= len(args):
            print(__doc__, file=sys.stderr)
            return 2
        results = args[i + 1]
        del args[i:i + 2]
    elif not os.environ.get("QEC_RTL_DIR"):
        results = os.path.join(HERE, "results.txt")
    flags = set(args)
    bad = flags - {"--randreset", "--stub"}
    if bad:
        print(__doc__, file=sys.stderr)
        return 2
    stub = "--stub" in flags
    if stub and results is None or stub and os.path.abspath(results) == os.path.join(HERE, "results.txt"):
        print("check_selftests.py: --stub needs --results PATH other than sim/selftest/results.txt",
              file=sys.stderr)
        return 2
    variants = [("default", [])]
    if "--randreset" in flags:
        variants += [("randreset", ["+verilator+rand+reset+2", "+verilator+seed+7"]),
                     ("axi-stagger", ["--axi-stagger"])]
    lines = []
    npass = nfail = 0
    for variant, extra in variants:
        for name, exp in EXPECT.items():
            ok, msg = run_test(name, exp, variant, extra, stub)
            npass += ok
            nfail += not ok
            lines.append(f"{'PASS' if ok else 'FAIL'} [{variant}] {name}: {msg}")
            print(lines[-1], flush=True)
    total = f"TOTAL {npass + nfail}: {npass} pass, {nfail} fail"
    stamp = time.strftime("%Y-%m-%d %H:%M", time.gmtime(time.time() - 8 * 3600))
    if results:
        with open(results, "w") as f:
            f.write(f"qec hand self-tests ({'stub' if stub else 'core'}; flags: "
                    f"{' '.join(sorted(flags)) or 'none'}), {stamp} PST\n")
            f.write("\n".join(lines) + "\n" + total + "\n")
    print(total)
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
