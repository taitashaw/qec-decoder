#!/usr/bin/env python3
"""Bit-exact compare of two decoder outputs (RTL testbench vs model, or any two sources).

Each output is a prefix with two files (SPEC 6.4 derived views):
  <prefix>.pred.01   one line per shot, '0' or '1' (PRED_OBS0)
  <prefix>.corr.01   one line per shot, NEDGE characters of '0' and '1' (edge order SPEC 3.5)
CYCLES is not compared: the model has no clock.

Usage:
  compare.py PA PB [--per-shot] [--graph G --dets F.b8]
      Compares PA with PB shot by shot. Prints the first 20 failing shots as
      'FAIL shot <i> corr_diff_edges=[<e>, ...] pred A=<a> B=<b>', every passing shot as
      'PASS shot <i>' with --per-shot, then 'MATCH: <n> shots, 0 fail' or
      'MISMATCH: <n> shots, <k> fail'. With --graph and --dets it also runs the invariant
      check (model/invariant.py) on both sides and prints 'INVARIANT A fail=<a> B fail=<b>'.
  compare.py PA PB --hdr
      Compares <prefix>.hdr.u64 (one little-endian uint64 result header per shot, SPEC 5.4)
      bits [31:0] only: PRED_OBS0, LEN_ERR, OVERFLOW, NUM_EVENTS, SEQ (and the reserved bits).
      CYCLES (bits [63:32]) is not compared. Prints the first 20 failing shots as
      'HDR FAIL shot <i> field=<NAME> A=<a> B=<b>' (first differing field in the order above),
      then 'HDR MATCH: <n> shots, 0 fail' or 'HDR MISMATCH: <n> shots, <k> fail'.
  compare.py --dir DA DB [--quiet]
      Compares every <name>.pred.01 / .corr.01 pair found in DA or DB. Prints
      'PASS <name> shots=<n>' or 'FAIL <name> shots=<n> fail=<k>' per file (--quiet: failing
      files only), then 'TOTAL <f> files, <n> shots: <p> pass, <k> fail' (counts in shots).

Exit code 0 only when everything matches and at least one shot was compared. A missing or
malformed file, different shot or edge counts, an empty set, or (with --graph) any invariant
failure gives 1. Bad arguments give 2.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from invariant import check_files  # noqa: E402

MAX_FAIL_LINES = 20
SUFFIXES = (".pred.01", ".corr.01")
# Result header fields compared bit for bit (SPEC 5.4), in report order: (name, low bit, width).
# RESERVED [7:3] is last: it is 0 on both sides unless one side is wrong.
HDR_FIELDS = (("PRED_OBS0", 0, 1), ("LEN_ERR", 1, 1), ("OVERFLOW", 2, 1),
              ("NUM_EVENTS", 8, 16), ("SEQ", 24, 8), ("RESERVED", 3, 5))
HDR_MASK = 0xFFFF_FFFF


def read_01_lines(path: str, width: int | None = None) -> tuple[list[str] | None, str | None]:
    """Lines of a Stim 01 file, all of one width (width, or the first line's). Returns (lines, error)."""
    try:
        with open(path, encoding="ascii") as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError) as e:
        return None, f"cannot read {path}: {e}"
    if width is None and lines:
        width = len(lines[0])
    for i, ln in enumerate(lines):
        if len(ln) != width or not ln or set(ln) - {"0", "1"}:
            return None, f"{path}: line {i} is {ln!r}, expected {width} characters of 0 and 1"
    return lines, None


def read_prefix(prefix: str) -> tuple[list[str] | None, list[str] | None, str | None]:
    """Return (pred lines, corr lines, error) for one output prefix."""
    preds, err = read_01_lines(prefix + ".pred.01", 1)
    if err:
        return None, None, err
    corrs, err = read_01_lines(prefix + ".corr.01")
    if err:
        return None, None, err
    if len(preds) != len(corrs):
        return None, None, f"{prefix}: .pred.01 has {len(preds)} shots, .corr.01 has {len(corrs)}"
    return preds, corrs, None


def compare_prefixes(pa: str, pb: str, per_shot: bool = False) -> tuple[bool, dict]:
    """Compare two outputs shot by shot. Returns (ok, {shots, fail, err, lines}).

    shots is the number of shots compared, fail the number that differ, err the number of
    structural errors, lines the report lines (without the final MATCH/MISMATCH line).
    """
    summ = {"shots": 0, "fail": 0, "err": 0, "lines": []}
    lines = summ["lines"]

    def error(msg: str) -> tuple[bool, dict]:
        summ["err"] += 1
        lines.append("ERROR " + msg)
        return False, summ

    pa_pred, pa_corr, ea = read_prefix(pa)
    pb_pred, pb_corr, eb = read_prefix(pb)
    if ea or eb:
        for e in (ea, eb):
            if e:
                error(e)
        return False, summ
    na, nb = len(pa_pred), len(pb_pred)
    if na == 0 and nb == 0:
        return error(f"no shots in {pa} or {pb}")
    if na != nb:
        error(f"shot counts differ: A {na}, B {nb}")
    if na and nb and len(pa_corr[0]) != len(pb_corr[0]):
        return error(f"edge counts differ: A {len(pa_corr[0])}, B {len(pb_corr[0])}")
    n = min(na, nb)
    summ["shots"] = n
    for i in range(n):
        ca, cb = pa_corr[i], pb_corr[i]
        diff = [e for e in range(len(ca)) if ca[e] != cb[e]] if ca != cb else []
        if diff or pa_pred[i] != pb_pred[i]:
            summ["fail"] += 1
            if summ["fail"] <= MAX_FAIL_LINES:
                lines.append(f"FAIL shot {i} corr_diff_edges={diff} pred A={pa_pred[i]} B={pb_pred[i]}")
        elif per_shot:
            lines.append(f"PASS shot {i}")
    return summ["fail"] == 0 and summ["err"] == 0, summ


def read_hdr(prefix: str) -> tuple[list[int] | None, str | None]:
    """Header words of <prefix>.hdr.u64 (little-endian uint64 per shot). Returns (words, error)."""
    path = prefix + ".hdr.u64"
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        return None, f"cannot read {path}: {e}"
    if len(data) % 8:
        return None, f"{path}: size {len(data)} is not a multiple of 8"
    return [int.from_bytes(data[i:i + 8], "little") for i in range(0, len(data), 8)], None


def compare_headers(pa: str, pb: str) -> tuple[bool, dict]:
    """Compare result header bits [31:0] shot by shot. Returns (ok, {shots, fail, lines}).

    lines holds the report lines without the final HDR MATCH/MISMATCH line. A read error,
    different shot counts or zero shots give ok False with an 'ERROR ...' line.
    """
    summ = {"shots": 0, "fail": 0, "lines": []}
    lines = summ["lines"]
    ha, ea = read_hdr(pa)
    hb, eb = read_hdr(pb)
    if ea or eb:
        lines.extend("ERROR " + e for e in (ea, eb) if e)
        return False, summ
    na, nb = len(ha), len(hb)
    if na == 0 and nb == 0:
        lines.append(f"ERROR no shots in {pa} or {pb}")
        return False, summ
    ok = True
    if na != nb:
        lines.append(f"ERROR shot counts differ: A {na}, B {nb}")
        ok = False
    n = min(na, nb)
    summ["shots"] = n
    for i in range(n):
        wa, wb = ha[i] & HDR_MASK, hb[i] & HDR_MASK
        if wa == wb:
            continue
        summ["fail"] += 1
        if summ["fail"] <= MAX_FAIL_LINES:
            for name, lo, width in HDR_FIELDS:
                fa, fb = (wa >> lo) & ((1 << width) - 1), (wb >> lo) & ((1 << width) - 1)
                if fa != fb:
                    lines.append(f"HDR FAIL shot {i} field={name} A={fa} B={fb}")
                    break
    return ok and summ["fail"] == 0, summ


def names_in(d: str) -> set[str]:
    """Base names <name> of every <name>.pred.01 or <name>.corr.01 in directory d."""
    out = set()
    try:
        entries = os.listdir(d)
    except OSError:
        return out
    for fn in entries:
        for suf in SUFFIXES:
            if fn.endswith(suf) and len(fn) > len(suf):
                out.add(fn[: -len(suf)])
    return out


def compare_dirs(da: str, db: str, quiet: bool = False) -> bool:
    """Compare every output in da with the same name in db. True only when all pass and shots > 0."""
    sa, sb = names_in(da), names_in(db)
    names = sorted(sa | sb)
    tot_shots = tot_fail = 0
    all_ok = True
    for name in names:
        if name not in sa or name not in sb:
            all_ok = False
            print(f"FAIL {name} shots=0 fail=0 errors=1: missing in {'A' if name not in sa else 'B'}")
            continue
        ok, summ = compare_prefixes(os.path.join(da, name), os.path.join(db, name))
        tot_shots += summ["shots"]
        tot_fail += summ["fail"]
        if ok:
            if not quiet:
                print(f"PASS {name} shots={summ['shots']}")
            continue
        all_ok = False
        line = f"FAIL {name} shots={summ['shots']} fail={summ['fail']}"
        if summ["err"]:
            first = next(ln for ln in summ["lines"] if ln.startswith("ERROR "))
            line += f" errors={summ['err']}: {first[len('ERROR '):]}"
        print(line)
    print(f"TOTAL {len(names)} files, {tot_shots} shots: {tot_shots - tot_fail} pass, {tot_fail} fail")
    return all_ok and tot_shots > 0


def invariant_fails(graph: str, dets: str, prefix: str) -> tuple[int | None, str | None]:
    """Invariant fail count for one output prefix, or (None, error)."""
    try:
        _, fails, _ = check_files(graph, dets, prefix + ".corr.01", prefix + ".pred.01")
    except (OSError, ValueError) as e:
        return None, str(e)
    return fails, None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Bit-exact compare of two decoder outputs.")
    ap.add_argument("--dir", action="store_true", help="compare two directories of outputs")
    ap.add_argument("--quiet", action="store_true", help="--dir: print failing files only")
    ap.add_argument("--per-shot", action="store_true", help="also print PASS shot lines")
    ap.add_argument("--graph", help="SPEC 3.9 graph file, for the invariant check")
    ap.add_argument("--dets", help=".dets.b8 shot file, for the invariant check")
    ap.add_argument("--hdr", action="store_true", help="compare <prefix>.hdr.u64 bits [31:0] only")
    ap.add_argument("a")
    ap.add_argument("b")
    a = ap.parse_args(argv)
    if (a.graph is None) != (a.dets is None):
        ap.error("--graph and --dets go together")
    if a.dir:
        if a.per_shot or a.graph or a.hdr:
            ap.error("--per-shot, --graph, --dets and --hdr are for prefix mode only")
        return 0 if compare_dirs(a.a, a.b, quiet=a.quiet) else 1
    if a.quiet:
        ap.error("--quiet is for --dir mode only")
    if a.hdr:
        if a.per_shot or a.graph:
            ap.error("--hdr does not take --per-shot, --graph or --dets")
        ok, summ = compare_headers(a.a, a.b)
        for ln in summ["lines"]:
            print(ln)
        print(f"HDR {'MATCH' if ok else 'MISMATCH'}: {summ['shots']} shots, {summ['fail']} fail")
        return 0 if ok else 1
    ok, summ = compare_prefixes(a.a, a.b, per_shot=a.per_shot)
    for ln in summ["lines"]:
        print(ln)
    if a.graph:
        fa, ea = invariant_fails(a.graph, a.dets, a.a)
        fb, eb = invariant_fails(a.graph, a.dets, a.b)
        for side, e in (("A", ea), ("B", eb)):
            if e:
                print(f"ERROR invariant {side}: {e}")
        print(f"INVARIANT A fail={'?' if fa is None else fa} B fail={'?' if fb is None else fb}")
        if fa != 0 or fb != 0:
            ok = False
    print(f"{'MATCH' if ok else 'MISMATCH'}: {summ['shots']} shots, {summ['fail']} fail")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
