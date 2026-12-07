"""Decoding-graph edge list and graph file, written from SPEC section 3 only.

Vertices are the kept Z detectors zd = t*NZ + zi (SPEC 0.5, 3.2). Edges follow SPEC 3.3 to
3.5: one space edge per data qubit per layer, then (phenomenological only) one time edge per
Z stabilizer between consecutive layers, numbered layer by layer. A boundary edge is written
with v = -1 (SPEC 3.9); its side is fixed by obs (south iff obs = 1).

CLI: python3 model/graph_edges.py --d D --rounds R --out PATH
"""
import argparse

SUPPORTED_D = (3, 5, 7, 9, 11, 13)
MAGIC = "QECGRAPH"
VERSION = "v1"


def _check(d: int, rounds: int) -> None:
    if d not in SUPPORTED_D:
        raise ValueError(f"d must be one of {SUPPORTED_D}, got {d}")
    if rounds not in (1, d):
        raise ValueError(f"rounds must be 1 or d = {d}, got {rounds}")


def _nzt(d: int, rounds: int) -> int:
    """Z-detector layers kept (SPEC 0.2): 1 for code capacity, ROUNDS + 1 otherwise."""
    return 1 if rounds == 1 else rounds + 1


def num_zdet(d: int, rounds: int) -> int:
    """NZDET = NZT * NZ (SPEC 0.2). This module keeps its own copy, apart from tools/."""
    _check(d, rounds)
    return _nzt(d, rounds) * ((d * d - 1) // 2)


def _space_layer(d: int) -> list[tuple[int, int, int]]:
    """Layer-0 space edges (zi1, zi2 or -1, obs), one per data qubit q in order (SPEC 3.3)."""
    hz = (d - 1) // 2
    out = []
    for q in range(d * d):
        i, j = q % d, q // d
        if (i - j) % 2 == 0:
            cands = [(i, j), (i + 1, j + 1)]
        else:
            cands = [(i + 1, j), (i, j + 1)]
        zis = sorted(a * hz + (b - 1) // 2 for a, b in cands if 1 <= b <= d - 1)
        obs = 1 if j == 0 else 0
        if len(zis) == 2:
            out.append((zis[0], zis[1], obs))
        else:
            out.append((zis[0], -1, obs))
    return out


def edges(d: int, rounds: int) -> list[tuple[int, int, int]]:
    """All NEDGE edges (u, v, obs) in SPEC 3.5 order; v = -1 marks a boundary edge."""
    _check(d, rounds)
    nz = (d * d - 1) // 2
    nzt = _nzt(d, rounds)
    layer = _space_layer(d)
    out = []
    for t in range(nzt):
        base = t * nz
        for z1, z2, obs in layer:
            out.append((base + z1, -1 if z2 == -1 else base + z2, obs))
        if t < nzt - 1:
            for zi in range(nz):
                out.append((base + zi, base + nz + zi, 0))
    return out


def write_edges_file(path: str, d: int, rounds: int) -> None:
    """Write sim/graphs/d<D>_r<R>.edges in the SPEC 3.9 format."""
    e = edges(d, rounds)
    lines = [f"{MAGIC} {VERSION} {d} {rounds} {num_zdet(d, rounds)} {len(e)}"]
    lines += [f"{u} {v} {o}" for u, v, o in e]
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


def read_edges_file(path: str) -> tuple[int, int, int, list[tuple[int, int, int]]]:
    """Read a SPEC 3.9 graph file. Returns (d, rounds, nzdet, edges)."""
    with open(path, encoding="ascii") as f:
        lines = f.read().splitlines()
    head = lines[0].split() if lines else []
    if len(head) != 6 or head[0] != MAGIC or head[1] != VERSION:
        raise ValueError(f"{path}: bad header {lines[:1]}")
    d, rounds, nzdet, nedge = (int(x) for x in head[2:])
    body = [tuple(int(x) for x in ln.split()) for ln in lines[1:]]
    if len(body) != nedge or any(len(r) != 3 for r in body):
        raise ValueError(f"{path}: expected {nedge} lines of '<u> <v> <obs>'")
    return d, rounds, nzdet, body


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Write a SPEC 3.9 decoding-graph file.")
    ap.add_argument("--d", type=int, required=True)
    ap.add_argument("--rounds", type=int, required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    write_edges_file(args.out, args.d, args.rounds)


if __name__ == "__main__":
    main()
