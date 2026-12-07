#!/usr/bin/env python3
"""Distance check: compare a decoder's predicted observable with the true flip of each fault set.

  check_faults.py --pred P.pred.01 --obs F.obs.01
Prints 'FAULTS shots=<n> logical_fail=<k>', then up to 20 lines
'LOGICAL_FAIL shot <i> pred <p> actual <a>'. Exit 0 only when k = 0 and n > 0. A missing or
malformed file, or different shot counts, gives an error on stderr and exit 1. Bad arguments
give 2.
"""
import argparse
import sys

MAX_FAIL_LINES = 20


def read_bits(path: str) -> list[str]:
    """Lines of a one-observable Stim 01 file; each must be '0' or '1'."""
    with open(path, encoding="ascii") as f:
        lines = f.read().splitlines()
    for i, ln in enumerate(lines):
        if ln not in ("0", "1"):
            raise ValueError(f"{path}: line {i} is {ln!r}, expected 0 or 1")
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Logical-failure count of a fault sweep.")
    ap.add_argument("--pred", required=True, help="decoder PREFIX.pred.01")
    ap.add_argument("--obs", required=True, help="true observable flips F.obs.01")
    a = ap.parse_args(argv)
    try:
        pred, obs = read_bits(a.pred), read_bits(a.obs)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        print(f"check_faults.py: {e}", file=sys.stderr)
        return 1
    if len(pred) != len(obs):
        print(f"check_faults.py: {a.pred} has {len(pred)} shots, {a.obs} has {len(obs)}",
              file=sys.stderr)
        return 1
    fails = [i for i, (p, o) in enumerate(zip(pred, obs)) if p != o]
    print(f"FAULTS shots={len(pred)} logical_fail={len(fails)}")
    for i in fails[:MAX_FAIL_LINES]:
        print(f"LOGICAL_FAIL shot {i} pred {pred[i]} actual {obs[i]}")
    return 0 if not fails and pred else 1


if __name__ == "__main__":
    sys.exit(main())
