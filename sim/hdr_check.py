#!/usr/bin/env python3
"""Header and counter compare of RTL (tb_qec) results against the model (SPEC 6.4, 0.8).

The pred and corr compare (model/compare.py) does not look at the result header. This tool
completes the bit-exact check of SPEC 6.4: every header beat equal after masking bits 63:32
(CYCLES), and the model counters (SPEC 1.1) equal the registers the testbench read.

  hdr_check.py PA PB [--name NAME]
      PA: an RTL prefix (PA.res.bin and PA.json from sim/tb_qec.cpp). PB: a model prefix
      (PB.hdr.u64 and PB.counters.json from model/qec_model.py). D and ROUNDS come from the
      json. Writes PA.hdr.u64 with tools/resfile.py unpack, then prints the model/compare.py
      --hdr lines with 'HDR <name> ' in front ('HDR <name> MATCH: <n> shots, 0 fail' or
      'HDR <name> MISMATCH: ...'), then 'COUNTERS <name> MATCH' or one
      'COUNTERS <name> MISMATCH <reg> rtl=<a> model=<b>' line per differing counter.
  hdr_check.py --dir DA DB
      Every <name>.res.bin in DA against DB/<name>, then
      'HDR TOTAL <f> files: <m> match, <k> fail'.
Exit 0 only when every compared file matches (and at least one was compared).
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "model"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import compare  # noqa: E402
import resfile  # noqa: E402

# Counters the model defines (SPEC 0.8); the timing words are not compared.
COUNTERS = ("SHOTS_IN", "SHOTS_DONE", "LEN_ERRS", "OVERFLOWS", "PRED_ONES", "EVENTS_TOTAL")


def check_pair(pa: str, pb: str, name: str) -> bool:
    try:
        with open(pa + ".json") as f:
            tj = json.load(f)
        d, rounds = int(tj["d"]), int(tj["rounds"])
        hdr, _ = resfile.unpack(pa + ".res.bin", d, rounds)
    except (OSError, ValueError, KeyError) as e:
        print(f"ERROR {name}: {e}")
        return False
    with open(pa + ".hdr.u64", "wb") as f:
        f.write(hdr.astype("<u8").tobytes())
    ok, summ = compare.compare_headers(pa, pb)
    for ln in summ["lines"]:
        print(f"HDR {name} {ln[4:] if ln.startswith('HDR ') else ln}")
    print(f"HDR {name} {'MATCH' if ok else 'MISMATCH'}: {summ['shots']} shots, {summ['fail']} fail")
    try:
        with open(pb + ".counters.json") as f:
            mc = json.load(f)
        rc = tj["counters"]
    except (OSError, ValueError, KeyError) as e:
        print(f"ERROR {name}: counters: {e}")
        return False
    bad = [(k, rc.get(k), mc.get(k)) for k in COUNTERS if rc.get(k) != mc.get(k)]
    for k, a, b in bad:
        print(f"COUNTERS {name} MISMATCH {k} rtl={a} model={b}")
    if not bad:
        print(f"COUNTERS {name} MATCH")
    return ok and not bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="RTL vs model header and counter compare")
    ap.add_argument("--dir", action="store_true")
    ap.add_argument("--name")
    ap.add_argument("a")
    ap.add_argument("b")
    a = ap.parse_args(argv)
    if not a.dir:
        return 0 if check_pair(a.a, a.b, a.name or os.path.basename(a.a)) else 1
    names = sorted(n[:-len(".res.bin")] for n in os.listdir(a.a) if n.endswith(".res.bin"))
    good = sum(check_pair(os.path.join(a.a, n), os.path.join(a.b, n), n) for n in names)
    print(f"HDR TOTAL {len(names)} files: {good} match, {len(names) - good} fail")
    return 0 if names and good == len(names) else 1


if __name__ == "__main__":
    sys.exit(main())
