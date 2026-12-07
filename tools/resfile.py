"""Unpack a raw result stream (<prefix>.res.bin, SPEC 6.4) and check it.

A result is RES_BEATS = 1 + ceil(NEDGE / 64) little-endian uint64 beats (SPEC 2.1, 2.3, 5.4):
one header beat, then the correction edge vector, edge e = bit e % 64 of edge beat e // 64.

run() reads the stream in chunks of CHUNK_SHOTS shots, writes <out>.hdr.u64 (one header word
per shot), <out>.pred.01 and, on request, <out>.corr.01, and checks the invariant of SPEC 3.6
on every shot with LEN_ERR = 0 and OVERFLOW = 0: the syndrome of the correction equals the
shot, and the observable of the correction equals PRED_OBS0 (the rule of model/invariant.py
check_shot, vectorised with a sparse edge-by-detector matrix). It also checks the header rules of
SPEC 5.3 and 5.4 on every shot: a LEN_ERR or OVERFLOW shot has PRED_OBS0 = 0 and an all-zero
edge vector, NUM_EVENTS is the popcount of the shot (0 when LEN_ERR = 1), LEN_ERR and OVERFLOW
are never both 1, and reserved bits [7:3] are 0. A shot that breaks any rule counts once in
invariant_fail.

CLI: .venv/bin/python tools/resfile.py --raw P.res.bin --graph G --dets F.b8 --out PREFIX [--corr01]
Prints RESULTS shots=<n> invariant_fail=<k> seq_breaks=<s> len_errs=<a> overflows=<b> cycles_max=<c>.
Exit 0 only when shots > 0, invariant_fail = 0 and seq_breaks = 0.
"""
import argparse
import os
import pathlib
import sys

import numpy as np
import scipy.sparse

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "model"))
import graph_edges  # noqa: E402
from ler import header_fields  # noqa: E402

CHUNK_SHOTS = 100_000
BEAT_BYTES = 8


def beats_per_result(nedge: int) -> int:
    """RES_BEATS = 1 + EBEATS, EBEATS = ceil_div(NEDGE, 64) (SPEC 2.1)."""
    return 1 + (nedge + 63) // 64


def split_results(raw: bytes, nedge: int) -> tuple[np.ndarray, np.ndarray]:
    """Split raw result bytes into headers (shots,) and edge words (shots, EBEATS), both uint64."""
    bpr = beats_per_result(nedge)
    if len(raw) % (BEAT_BYTES * bpr):
        raise ValueError(f"raw length {len(raw)} is not a multiple of {BEAT_BYTES * bpr}")
    beats = np.frombuffer(raw, dtype="<u8").astype(np.uint64).reshape(-1, bpr)
    return beats[:, 0].copy(), beats[:, 1:].copy()


def corr_bits(words: np.ndarray, nedge: int) -> np.ndarray:
    """Edge words (shots, EBEATS) to corr bits uint8 (shots, nedge); edge e = bit e % 64 of word e // 64."""
    words = np.ascontiguousarray(words, dtype="<u8")
    nshots = words.shape[0]
    bits = np.unpackbits(words.view(np.uint8).reshape(nshots, -1), axis=1, bitorder="little")
    pad = bits[:, nedge:].any(axis=1)
    if pad.any():
        raise ValueError(f"padding bit set in shot {int(np.flatnonzero(pad)[0])}")
    return bits[:, :nedge]


def seq_breaks(headers: np.ndarray, start: int = 0) -> list[int]:
    """Shot indexes i (counted from start) whose header SEQ is not i % 256 (SPEC 5.4)."""
    seq = header_fields(headers)["seq"].astype(np.int64)
    idx = np.arange(start, start + seq.size, dtype=np.int64)
    return [int(i) for i in idx[seq != idx % 256]]


def unpack(path: str, d: int, rounds: int) -> tuple[np.ndarray, np.ndarray]:
    """Read a whole .res.bin for (d, rounds). Returns headers uint64 (shots,) and corr uint8
    (shots, NEDGE), NEDGE from the SPEC 3.5 edge list. For small runs: no chunking."""
    nedge = len(graph_edges.edges(d, rounds))
    with open(path, "rb") as f:
        h, words = split_results(f.read(), nedge)
    return h, corr_bits(words, nedge)


def _incidence(edges: list[tuple[int, int, int]], ndet: int) -> scipy.sparse.csr_matrix:
    """Sparse (NEDGE, NZDET) matrix: 1 at (e, u) and (e, v) for every endpoint that is not -1."""
    rows, cols = [], []
    for e, (u, v, _) in enumerate(edges):
        for x in (u, v):
            if x != -1:
                rows.append(e)
                cols.append(x)
    data = np.ones(len(rows), dtype=np.int32)
    return scipy.sparse.csr_matrix((data, (rows, cols)), shape=(len(edges), ndet))


def _write_01(f, bits: np.ndarray) -> None:
    """Write a (shots, width) 0/1 array as Stim 01 lines."""
    if bits.shape[0] == 0:
        return
    txt = np.empty((bits.shape[0], bits.shape[1] + 1), dtype=np.uint8)
    txt[:, :-1] = bits + ord("0")
    txt[:, -1] = ord("\n")
    f.write(txt.tobytes())


def run(raw_path: str, graph: str, dets_b8: str, out_prefix: str, write_corr01: bool = False) -> dict:
    """Unpack raw_path, write the derived views and check every shot (see the module docstring)."""
    _, _, ndet, edges = graph_edges.read_edges_file(graph)
    nedge = len(edges)
    bpr = beats_per_result(nedge)
    res_bytes = BEAT_BYTES * bpr
    raw_size = os.path.getsize(raw_path)
    if raw_size % res_bytes:
        raise ValueError(f"raw length {raw_size} is not a multiple of {res_bytes}")
    shots = raw_size // res_bytes
    nbytes = (ndet + 7) // 8
    dets_size = os.path.getsize(dets_b8)
    if dets_size != shots * nbytes:
        raise ValueError(f"{dets_b8}: bad .dets.b8 size {dets_size} for NBYTES {nbytes} "
                         f"and {shots} results")
    inc = _incidence(edges, ndet)
    obs = np.array([o for _, _, o in edges], dtype=np.int32)

    out = {"shots": shots, "invariant_fail": 0, "seq_breaks": [], "len_errs": 0,
           "overflows": 0, "cycles_max": 0, "cycles_mean": 0.0}
    cycles_sum = 0
    pre = str(out_prefix)
    corr_f = open(pre + ".corr.01", "wb") if write_corr01 else None
    try:
        with open(raw_path, "rb") as raw_f, open(dets_b8, "rb") as dets_f, \
                open(pre + ".hdr.u64", "wb") as hdr_f, open(pre + ".pred.01", "wb") as pred_f:
            for start in range(0, shots, CHUNK_SHOTS):
                n = min(CHUNK_SHOTS, shots - start)
                h, words = split_results(raw_f.read(n * res_bytes), nedge)
                corr = corr_bits(words, nedge)
                dets = np.unpackbits(np.frombuffer(dets_f.read(n * nbytes), dtype=np.uint8)
                                     .reshape(n, nbytes), axis=1, count=ndet, bitorder="little")
                f = header_fields(h)
                ok = (f["len_err"] == 0) & (f["overflow"] == 0)
                syn = np.asarray(inc.T @ corr.T.astype(np.int32)).T & 1
                cobs = (corr.astype(np.int32) @ obs) & 1
                bad = ok & ((syn != dets).any(axis=1) | (cobs != f["pred_obs0"]))
                # SPEC 5.3, 5.4: a LEN_ERR or OVERFLOW shot has PRED_OBS0 = 0 and all edges 0.
                bad |= ~ok & (corr.any(axis=1) | (f["pred_obs0"] != 0))
                # SPEC 5.4: NUM_EVENTS is the popcount of the shot (0 when LEN_ERR = 1).
                le = f["len_err"] == 1
                pop = dets.sum(axis=1, dtype=np.int64)
                bad |= ~le & (f["num_events"].astype(np.int64) != pop)
                bad |= le & (f["num_events"] != 0)
                # SPEC 5.3, 5.4: a LEN_ERR shot has OVERFLOW = 0; reserved bits [7:3] are 0.
                bad |= le & (f["overflow"] == 1)
                bad |= ((h >> np.uint64(3)) & np.uint64(0x1F)) != 0
                out["invariant_fail"] += int(bad.sum())
                out["seq_breaks"] += seq_breaks(h, start)
                out["len_errs"] += int(f["len_err"].sum())
                out["overflows"] += int(f["overflow"].sum())
                out["cycles_max"] = max(out["cycles_max"], int(f["cycles"].max()))
                cycles_sum += int(f["cycles"].astype(np.int64).sum())
                hdr_f.write(h.astype("<u8").tobytes())
                _write_01(pred_f, f["pred_obs0"].reshape(-1, 1))
                if corr_f is not None:
                    _write_01(corr_f, corr)
    finally:
        if corr_f is not None:
            corr_f.close()
    if shots:
        out["cycles_mean"] = cycles_sum / shots
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Unpack a .res.bin result stream and check every shot.")
    ap.add_argument("--raw", required=True, help="<prefix>.res.bin (SPEC 6.4)")
    ap.add_argument("--graph", required=True, help="sim/graphs/d<D>_r<R>.edges (SPEC 3.9)")
    ap.add_argument("--dets", required=True, help="the shot file the results came from (.dets.b8)")
    ap.add_argument("--out", required=True, help="output prefix")
    ap.add_argument("--corr01", action="store_true", help="also write <out>.corr.01")
    a = ap.parse_args(argv)
    r = run(a.raw, a.graph, a.dets, a.out, a.corr01)
    print(f"RESULTS shots={r['shots']} invariant_fail={r['invariant_fail']} "
          f"seq_breaks={len(r['seq_breaks'])} len_errs={r['len_errs']} "
          f"overflows={r['overflows']} cycles_max={r['cycles_max']}")
    return 0 if r["shots"] > 0 and r["invariant_fail"] == 0 and not r["seq_breaks"] else 1


if __name__ == "__main__":
    sys.exit(main())
