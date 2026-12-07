#!/usr/bin/env python3
"""Board versus Verilator: bit-exact corrections and isolated-shot cycle equality.

Usage:
  board_vs_sim.py --board DIR --sim DIR [--sim DIR ...]

For each board prefix (a <base>.pred.01 directly in --board) the same base is looked up in the
first --sim dir that has <base>.pred.01. The two outputs are compared with
model/compare.py compare_prefixes (pred and corr, CYCLES masked). When the board has fewer
shots than the sim file, only the first n_board sim shots are compared.

Cycles (SPEC 6.4 JSON key `cycles`, the header CYCLES field per shot):
  - Isolated: <board>/iso/<base>.json holds shots the board decoded one at a time. Its `cycles`
    must equal the first len() entries of the sim `cycles` (the testbench decodes shots one at
    a time). Any difference is a failure.
  - Streaming: <board>/<base>.json `cycles` against the sim `cycles`, information only.

Last line:
  BOARD_VS_SIM TOTAL <f> files, <n> shots: <p> pass, <k> fail; isolated cycles <ce> of <cn> equal
Exit 0 only when k = 0, ce = cn, f >= 1 and no ERROR line was printed. Otherwise 1.
"""
import argparse
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "model"))
from compare import compare_prefixes, read_prefix  # noqa: E402

MAX_FAIL_LINES = 20
PRED = ".pred.01"


def board_bases(board: str) -> list[str]:
    """Base names of every <base>.pred.01 directly in the board dir, sorted."""
    try:
        entries = os.listdir(board)
    except OSError:
        return []
    return sorted(fn[: -len(PRED)] for fn in entries
                  if fn.endswith(PRED) and len(fn) > len(PRED)
                  and os.path.isfile(os.path.join(board, fn)))


def find_sim(base: str, sims: list[str]) -> str | None:
    """Prefix of base in the first sim dir that has <base>.pred.01, else None."""
    for s in sims:
        if os.path.isfile(os.path.join(s, base + PRED)):
            return os.path.join(s, base)
    return None


def load_cycles(path: str) -> tuple[list[int] | None, str | None]:
    """The `cycles` list of a result JSON. Returns (cycles, error); cycles None if the key is absent."""
    try:
        with open(path, encoding="utf-8") as f:
            j = json.load(f)
    except (OSError, ValueError) as e:
        return None, f"cannot read {path}: {e}"
    if not isinstance(j, dict) or "cycles" not in j:
        return None, None
    try:
        return [int(c) for c in j["cycles"]], None
    except (TypeError, ValueError):
        return None, f"{path}: cycles is not a list of ints"


def truncated_copy(prefix: str, n: int, tmp: str) -> str:
    """Write the first n shots of prefix's .pred.01 and .corr.01 into tmp. Returns the new prefix."""
    out = os.path.join(tmp, os.path.basename(prefix))
    for suf in (PRED, ".corr.01"):
        with open(prefix + suf, encoding="ascii") as f:
            lines = f.read().splitlines()[:n]
        with open(out + suf, "w", encoding="ascii") as f:
            f.write("".join(ln + "\n" for ln in lines))
    return out


def board_vs_sim(board: str, sims: list[str] | str) -> int:
    """Compare every board prefix with its Verilator match. Prints the report, returns the exit code."""
    if isinstance(sims, str):
        sims = [sims]
    errors = 0
    files = shots = pass_shots = fail_shots = 0
    ce = cn = 0

    def error(msg: str) -> None:
        nonlocal errors
        errors += 1
        print("ERROR " + msg)

    with tempfile.TemporaryDirectory() as tmp:
        for base in board_bases(board):
            bp = os.path.join(board, base)
            sp = find_sim(base, sims)
            if sp is None:
                print(f"SKIP {base} (no Verilator output)")
                continue
            files += 1
            b_pred, _, eb = read_prefix(bp)
            s_pred, _, es = read_prefix(sp)
            if eb or es:
                for e in (eb, es):
                    if e:
                        error(e)
                continue
            nb, ns = len(b_pred), len(s_pred)
            if nb > ns:
                error(f"{base} board has {nb} shots, sim {ns}")
                continue
            sp_cmp = sp
            if nb < ns:
                print(f"NOTE {base} board shots {nb} of sim {ns}")
                sp_cmp = truncated_copy(sp, nb, tmp)
            ok, summ = compare_prefixes(bp, sp_cmp)
            n, k = summ["shots"], summ["fail"]
            shots += n
            fail_shots += k
            pass_shots += n - k
            if summ["err"]:
                for ln in summ["lines"]:
                    if ln.startswith("ERROR "):
                        error(ln[len("ERROR "):])
            elif ok:
                print(f"PASS {base} shots={n}")
            else:
                print(f"FAIL {base} shots={n} fail={k}")
                for ln in [x for x in summ["lines"] if x.startswith("FAIL ")][:MAX_FAIL_LINES]:
                    print(ln)

            sim_json = sp + ".json"
            iso_json = os.path.join(board, "iso", base + ".json")
            board_json = bp + ".json"
            need_sim = os.path.isfile(iso_json) or os.path.isfile(board_json)
            if not need_sim:
                continue
            s_cyc, e = load_cycles(sim_json)
            if e:
                error(e)
                continue
            if s_cyc is None:
                error(f"sim json has no cycles: {sim_json}")
                continue

            if os.path.isfile(iso_json):
                i_cyc, e = load_cycles(iso_json)
                if e or i_cyc is None:
                    error(e or f"iso json has no cycles: {iso_json}")
                else:
                    eq = sum(1 for a, b in zip(i_cyc, s_cyc) if a == b)
                    print(f"CYCLES_ISOLATED {base} equal={eq} of {len(i_cyc)}")
                    ce += eq
                    cn += len(i_cyc)

            if os.path.isfile(board_json):
                b_cyc, e = load_cycles(board_json)
                if e:
                    error(e)
                elif b_cyc is not None:
                    pairs = list(zip(b_cyc[:nb], s_cyc[:nb]))
                    eq = sum(1 for a, b in pairs if a == b)
                    mb = max((a for a, _ in pairs), default=0)
                    ms = max((b for _, b in pairs), default=0)
                    print(f"CYCLES_STREAM {base} equal={eq} of {len(pairs)} max_board={mb} max_sim={ms}")

    if files == 0:
        error("no board file has a Verilator match")
    print(f"BOARD_VS_SIM TOTAL {files} files, {shots} shots: {pass_shots} pass, {fail_shots} fail; "
          f"isolated cycles {ce} of {cn} equal")
    return 0 if fail_shots == 0 and ce == cn and files >= 1 and errors == 0 else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Board versus Verilator bit-exact compare.")
    ap.add_argument("--board", required=True, help="board result dir (with optional iso/ subdir)")
    ap.add_argument("--sim", required=True, action="append", help="Verilator result dir; repeatable")
    a = ap.parse_args(argv)
    return board_vs_sim(a.board, a.sim)


if __name__ == "__main__":
    sys.exit(main())
