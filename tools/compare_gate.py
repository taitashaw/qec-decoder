"""Gate-level versus RTL comparator.

Compares the outputs of a routed-netlist XSim run with the Verilator run
of the same shot file: predictions (<name>.pred.01), corrections
(<name>.corr.01) and header cycle counts (<name>.json, key "cycles").

CLI: python3 tools/compare_gate.py GATE_DIR REF_DIR NAME...
Prints PASS or FAIL lines per name, then ALL_MATCH (exit 0) or MISMATCH (exit 1).
"""
import json
import os
import sys

MAX_SHOT_MESSAGES = 10


def _complete(d: str, name: str) -> bool:
    return all(os.path.exists(os.path.join(d, name + ext))
               for ext in (".pred.01", ".corr.01", ".json"))


def _lines(path: str) -> list[str]:
    with open(path) as f:
        return f.read().split()


def _cycles(path: str) -> list[int]:
    with open(path) as f:
        return [int(c) for c in json.load(f)["cycles"]]


def compare(gate_dir: str, ref_dir: str, name: str) -> list[str]:
    """Return [] when equal, else messages (gate value first, shot index from 0)."""
    if not _complete(gate_dir, name):
        return ["no gate-level output"]
    if not _complete(ref_dir, name):
        return ["no RTL output"]
    gp = _lines(os.path.join(gate_dir, name + ".pred.01"))
    rp = _lines(os.path.join(ref_dir, name + ".pred.01"))
    if len(gp) != len(rp):
        return [f"shot count {len(gp)} vs {len(rp)}"]
    gc = _lines(os.path.join(gate_dir, name + ".corr.01"))
    rc = _lines(os.path.join(ref_dir, name + ".corr.01"))
    gy = _cycles(os.path.join(gate_dir, name + ".json"))
    ry = _cycles(os.path.join(ref_dir, name + ".json"))
    n = len(gp)
    if len(gc) != len(rc) or len(gc) != n:
        return [f"shot count {len(gc)} vs {len(rc)} (corrections)"]
    if len(gy) != len(ry) or len(gy) != n:
        return [f"shot count {len(gy)} vs {len(ry)} (cycles)"]
    msgs = []
    for i in range(n):
        if gp[i] != rp[i]:
            msgs.append(f"shot {i} pred {gp[i]} vs {rp[i]}")
        if gc[i] != rc[i]:
            msgs.append(f"shot {i} corr differs")
        if gy[i] != ry[i]:
            msgs.append(f"shot {i} cycles {gy[i]} vs {ry[i]}")
    if len(msgs) > MAX_SHOT_MESSAGES:
        extra = len(msgs) - MAX_SHOT_MESSAGES
        msgs = msgs[:MAX_SHOT_MESSAGES] + [f"... {extra} more"]
    return msgs


def main(argv: list[str]) -> int:
    if len(argv) < 4:
        print("usage: compare_gate.py GATE_DIR REF_DIR NAME...", file=sys.stderr)
        return 2
    gate_dir, ref_dir, names = argv[1], argv[2], argv[3:]
    ok = True
    for name in names:
        msgs = compare(gate_dir, ref_dir, name)
        if msgs:
            ok = False
            for m in msgs:
                print(f"FAIL {name}: {m}")
        else:
            n = len(_lines(os.path.join(gate_dir, name + ".pred.01")))
            print(f"PASS {name}: {n} shots, predictions, corrections and cycles equal")
    print("ALL_MATCH" if ok else "MISMATCH")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
