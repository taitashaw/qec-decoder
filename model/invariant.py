"""Invariant check: the correction's syndrome must equal the input syndrome, and the predicted
observable must equal the correction's observable.

Inputs (SPEC 3.9, 6.2 file formats): a decoding-graph file, a .dets.b8 shot file, and a
decoder's <prefix>.corr.01 and <prefix>.pred.01 output.

CLI: python3 model/invariant.py --graph G --dets F.b8 --corr P.corr.01 --pred P.pred.01
Prints INVARIANT shots=<n> fail=<k>, then up to 20 fail lines. Exit 0 only when k == 0 and n > 0.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from graph_edges import read_edges_file  # noqa: E402

MAX_FAIL_LINES = 20


def read_b8(path: str, ndet: int) -> list[list[int]]:
    """Read a Stim b8 file of ndet bits per shot (LSB first) into one bit list per shot."""
    nbytes = (ndet + 7) // 8
    with open(path, "rb") as f:
        data = f.read()
    if len(data) % nbytes:
        raise ValueError(f"{path}: bad .dets.b8 size {len(data)} for NBYTES {nbytes}")
    return [[(data[s + j // 8] >> (j % 8)) & 1 for j in range(ndet)]
            for s in range(0, len(data), nbytes)]


def read_01(path: str, width: int) -> list[list[int]]:
    """Read a Stim 01 file with exactly width characters per line."""
    with open(path, encoding="ascii") as f:
        lines = f.read().splitlines()
    out = []
    for i, ln in enumerate(lines):
        if len(ln) != width or set(ln) - {"0", "1"}:
            raise ValueError(f"{path}: line {i} is not {width} characters of 0 and 1: {ln!r}")
        out.append([int(ch) for ch in ln])
    return out


def syndrome_of(corr: list[int], edges: list[tuple[int, int, int]], ndet: int) -> list[int]:
    """Detectors flipped by the correction; boundary endpoints (-1) are skipped."""
    syn = [0] * ndet
    for bit, (u, v, _) in zip(corr, edges):
        if bit:
            for x in (u, v):
                if x != -1:
                    syn[x] ^= 1
    return syn


def obs_of(corr: list[int], edges: list[tuple[int, int, int]]) -> int:
    """Logical observable flip of the correction."""
    o = 0
    for bit, (_, _, obs) in zip(corr, edges):
        o ^= bit & obs
    return o


def _bits(b: list[int]) -> str:
    return "".join(str(x) for x in b)


def check_shot(dets: list[int], corr: list[int], pred: int, edges, ndet: int) -> str | None:
    """None when the shot is consistent, else the failure reason."""
    syn = syndrome_of(corr, edges, ndet)
    if syn != list(dets):
        return f"syndrome mismatch: dets {_bits(dets)} corr {_bits(syn)}"
    o = obs_of(corr, edges)
    if pred != o:
        return f"observable mismatch: pred {pred} corr {o}"
    return None


def check_files(graph: str, dets_b8: str, corr_01: str, pred_01: str) -> tuple[int, int, list[str]]:
    """Check every shot. Returns (shots, fails, first 20 fail lines 'shot <i>: <reason>')."""
    _, _, ndet, edges = read_edges_file(graph)
    dets = read_b8(dets_b8, ndet)
    corrs = read_01(corr_01, len(edges))
    preds = read_01(pred_01, 1)
    if not len(dets) == len(corrs) == len(preds):
        raise ValueError(f"shot counts differ: dets {len(dets)} corr {len(corrs)} pred {len(preds)}")
    fails, lines = 0, []
    for i, (d, c, p) in enumerate(zip(dets, corrs, preds)):
        reason = check_shot(d, c, p[0], edges, ndet)
        if reason is not None:
            fails += 1
            if len(lines) < MAX_FAIL_LINES:
                lines.append(f"shot {i}: {reason}")
    return len(dets), fails, lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Check decoder output against the input syndrome.")
    ap.add_argument("--graph", required=True)
    ap.add_argument("--dets", required=True)
    ap.add_argument("--corr", required=True)
    ap.add_argument("--pred", required=True)
    a = ap.parse_args(argv)
    shots, fails, lines = check_files(a.graph, a.dets, a.corr, a.pred)
    print(f"INVARIANT shots={shots} fail={fails}")
    for ln in lines:
        print(ln)
    return 0 if fails == 0 and shots > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
