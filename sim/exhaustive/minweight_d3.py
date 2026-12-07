#!/usr/bin/env python3
"""Correction weight vs the brute-force minimum, for every syndrome of a small graph.

  minweight_d3.py --graph sim/graphs/d3_r1.edges --corr P.corr.01
P.corr.01 is a decoder's output on the 'make_exhaustive.py --mode all' file, so shot i has
syndrome i (detector k = (i >> k) & 1). The minimum weight per syndrome comes from all
2^NEDGE edge sets. Prints 'syndromes=<n> weight_equal=<a> weight_above=<b>', then one line
'ABOVE shot <i> weight <w> min <m>' per syndrome above the minimum. Recorded only: Union-Find
need not be minimum weight, so weight_above > 0 still exits 0.
Exit 1 when a file is missing or malformed, the shot count is not 2^NZDET, or a correction does
not produce its syndrome (SPEC 3.6 invariant). Exit 2 for bad arguments or NEDGE > 20.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_exhaustive import read_graph  # noqa: E402

MAX_NEDGE = 20


def syndrome(masks: list[int], corr: int) -> int:
    """XOR of the detector masks of the edges set in corr (bit e = edge e)."""
    s = 0
    e = 0
    while corr:
        if corr & 1:
            s ^= masks[e]
        corr >>= 1
        e += 1
    return s


def min_weights(nzdet: int, masks: list[int]) -> list[int | None]:
    """Minimum weight of an edge set with each syndrome, None when no set reaches it."""
    best: list[int | None] = [None] * (1 << nzdet)
    for corr in range(1 << len(masks)):
        s, w = syndrome(masks, corr), corr.bit_count()
        if best[s] is None or w < best[s]:
            best[s] = w
    return best


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Decoder correction weight vs minimum weight.")
    ap.add_argument("--graph", required=True, help="SPEC 3.9 graph file")
    ap.add_argument("--corr", required=True, help="decoder PREFIX.corr.01 on the all-syndrome file")
    a = ap.parse_args(argv)
    try:
        _, _, nzdet, edges = read_graph(a.graph)
    except (OSError, ValueError) as e:
        print(f"minweight_d3.py: {e}", file=sys.stderr)
        return 2
    if len(edges) > MAX_NEDGE:
        print(f"minweight_d3.py: NEDGE {len(edges)} > {MAX_NEDGE}, brute force too large",
              file=sys.stderr)
        return 2
    try:
        with open(a.corr, encoding="ascii") as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError) as e:
        print(f"minweight_d3.py: {e}", file=sys.stderr)
        return 1
    nsyn = 1 << nzdet
    if len(lines) != nsyn:
        print(f"minweight_d3.py: {a.corr} has {len(lines)} shots, expected 2^NZDET = {nsyn}",
              file=sys.stderr)
        return 1
    masks = [(1 << u) | ((1 << v) if v >= 0 else 0) for u, v, _ in edges]
    best = min_weights(nzdet, masks)
    equal, above = 0, []
    for i, ln in enumerate(lines):
        if len(ln) != len(edges) or set(ln) - {"0", "1"}:
            print(f"minweight_d3.py: {a.corr} line {i} is {ln!r}, expected {len(edges)} "
                  "characters of 0 and 1", file=sys.stderr)
            return 1
        corr = sum(1 << e for e, ch in enumerate(ln) if ch == "1")
        if syndrome(masks, corr) != i:
            print(f"minweight_d3.py: shot {i}: correction does not produce syndrome {i}",
                  file=sys.stderr)
            return 1
        w = corr.bit_count()
        if w == best[i]:
            equal += 1
        else:
            above.append((i, w, best[i]))
    print(f"syndromes={nsyn} weight_equal={equal} weight_above={len(above)}")
    for i, w, m in above:
        print(f"ABOVE shot {i} weight {w} min {m}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
