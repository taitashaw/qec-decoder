#!/usr/bin/env python3
"""Exhaustive shot generators driven by a decoding-graph file (SPEC 3.9).

  make_exhaustive.py --graph G --mode all --out F.b8
      Every detection-event vector: 2^NZDET shots, shot i has detector k = (i >> k) & 1
      (SPEC 6.3 synthetic xall order). Refuses NZDET > 16 (exit 2).
  make_exhaustive.py --graph G --mode faults --max-weight W --out F.b8 --obs-out F.obs.01
      Every set of 1 to W distinct edges used as the error, weight 1 first, then weight 2, each
      weight in lexicographic edge order. The shot is the syndrome of the set (SPEC 3.6: each
      real endpoint flips; the boundary has no parity), the .obs.01 line is the XOR of obs over
      the set (the true observable flip).

Output: Stim b8 (NBYTES = ceil(NZDET / 8) bytes per shot, detector zd in byte zd // 8, bit
zd % 8, LSB first) and Stim 01. Prints one summary line. Bad arguments give exit 2.
"""
import argparse
import itertools
import sys

MAX_ALL_NZDET = 16


def read_graph(path: str) -> tuple[int, int, int, list[tuple[int, int, int]]]:
    """Parse a SPEC 3.9 graph file. Returns (d, rounds, nzdet, edges as (u, v, obs))."""
    with open(path, encoding="ascii") as f:
        lines = f.read().splitlines()
    head = lines[0].split() if lines else []
    if len(head) != 6 or head[:2] != ["QECGRAPH", "v1"]:
        raise ValueError(f"{path}: bad header {lines[:1]}")
    d, rounds, nzdet, nedge = (int(x) for x in head[2:])
    edges = []
    for ln in lines[1:]:
        u, v, obs = (int(x) for x in ln.split())
        if not (0 <= u < nzdet and (v == -1 or 0 <= v < nzdet) and obs in (0, 1)):
            raise ValueError(f"{path}: bad edge line {ln!r}")
        edges.append((u, v, obs))
    if len(edges) != nedge:
        raise ValueError(f"{path}: header says {nedge} edges, file has {len(edges)}")
    return d, rounds, nzdet, edges


def all_shots(nzdet: int) -> bytes:
    """2^nzdet shots in b8, shot i = i written LSB first."""
    nbytes = (nzdet + 7) // 8
    return b"".join(i.to_bytes(nbytes, "little") for i in range(1 << nzdet))


def fault_shots(nzdet: int, edges: list[tuple[int, int, int]],
                max_weight: int) -> tuple[bytes, list[int]]:
    """Every edge set of weight 1..max_weight. Returns (b8 data, true observable per shot)."""
    nbytes = (nzdet + 7) // 8
    masks = [(1 << u) | ((1 << v) if v >= 0 else 0) for u, v, _ in edges]
    out, obs = [], []
    for w in range(1, max_weight + 1):
        for subset in itertools.combinations(range(len(edges)), w):
            syn = flip = 0
            for e in subset:
                syn ^= masks[e]
                flip ^= edges[e][2]
            out.append(syn.to_bytes(nbytes, "little"))
            obs.append(flip)
    return b"".join(out), obs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Exhaustive syndrome and fault-set shot files.")
    ap.add_argument("--graph", required=True, help="SPEC 3.9 graph file")
    ap.add_argument("--mode", required=True, choices=("all", "faults"))
    ap.add_argument("--max-weight", type=int, help="faults: largest edge-set weight W")
    ap.add_argument("--out", required=True, help="output .b8 file")
    ap.add_argument("--obs-out", help="faults: output .obs.01 file")
    a = ap.parse_args(argv)
    try:
        d, rounds, nzdet, edges = read_graph(a.graph)
    except (OSError, ValueError) as e:
        print(f"make_exhaustive.py: {e}", file=sys.stderr)
        return 2
    if a.mode == "all":
        if a.max_weight is not None or a.obs_out is not None:
            ap.error("--max-weight and --obs-out are for --mode faults only")
        if nzdet > MAX_ALL_NZDET:
            print(f"make_exhaustive.py: --mode all needs NZDET <= {MAX_ALL_NZDET}; "
                  f"{a.graph} has NZDET {nzdet} > {MAX_ALL_NZDET}", file=sys.stderr)
            return 2
        data = all_shots(nzdet)
        with open(a.out, "wb") as f:
            f.write(data)
        print(f"EXHAUSTIVE d={d} rounds={rounds} mode=all nzdet={nzdet} shots={1 << nzdet}")
        return 0
    if a.max_weight is None or a.obs_out is None:
        ap.error("--mode faults needs --max-weight and --obs-out")
    if not 1 <= a.max_weight <= len(edges):
        ap.error(f"--max-weight must be 1 to NEDGE ({len(edges)}), got {a.max_weight}")
    data, obs = fault_shots(nzdet, edges, a.max_weight)
    with open(a.out, "wb") as f:
        f.write(data)
    with open(a.obs_out, "w", encoding="ascii") as f:
        f.write("".join(f"{x}\n" for x in obs))
    print(f"EXHAUSTIVE d={d} rounds={rounds} mode=faults max_weight={a.max_weight} "
          f"nedge={len(edges)} shots={len(obs)} obs_ones={sum(obs)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
