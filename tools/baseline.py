"""PyMatching baseline on the same Z-detector shot files the hardware decodes."""
import argparse
import itertools
import math
import pathlib
import sys
from typing import Callable

import numpy
import pymatching

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "model"))
import gen_shots as g  # noqa: E402
import graph_edges  # noqa: E402
import ler  # noqa: E402

CHUNK_SHOTS = 100_000


def matching_for(d: int, rounds: int, p: float) -> pymatching.Matching:
    """SPEC 3.10: one add_edge or add_boundary_edge per section 3 edge of model/graph_edges.py,
    weight ln((1-p)/p), error_probability p, merge_strategy "independent"."""
    if not 0.0 < p < 0.5:
        raise ValueError(f"matching_for: p = {p} must be in (0, 0.5)")
    w = math.log((1.0 - p) / p)
    m = pymatching.Matching()
    for u, v, obs in graph_edges.edges(d, rounds):
        fid = {0} if obs else set()
        if v == -1:
            m.add_boundary_edge(u, fault_ids=fid, weight=w, error_probability=p,
                                merge_strategy="independent")
        else:
            m.add_edge(u, v, fault_ids=fid, weight=w, error_probability=p,
                       merge_strategy="independent")
    return m


def matching_from_dem(d: int, rounds: int, p: float) -> pymatching.Matching:
    """The Z-only DEM graph through from_detector_error_model, kept only as a cross-check."""
    return pymatching.Matching.from_detector_error_model(g.z_only_dem(d, rounds, p))


def decode_file(base: str, outdir: str = "shots") -> numpy.ndarray:
    """uint8 prediction per shot of outdir/<base>.dets.b8, 100,000 shots per decode_batch call."""
    rec = g.manifest_record(base, outdir)
    d, rounds, p, nzdet = rec["d"], rec["rounds"], rec["p"], rec["nzdet"]
    nbytes = (nzdet + 7) // 8
    matching = matching_for(d, rounds, p)
    path = pathlib.Path(outdir) / f"{base}.dets.b8"
    raw = numpy.fromfile(path, dtype=numpy.uint8)
    if raw.size % nbytes:
        raise ValueError(f"{path}: bad .dets.b8 size {raw.size} for NBYTES {nbytes}")
    rows = raw.reshape(-1, nbytes)
    parts = []
    for i in range(0, rows.shape[0], CHUNK_SHOTS):
        bits = numpy.unpackbits(rows[i:i + CHUNK_SHOTS], axis=1, count=nzdet, bitorder="little")
        pred = matching.decode_batch(bits)
        parts.append(numpy.asarray(pred, dtype=numpy.uint8).reshape(bits.shape[0], -1)[:, 0])
    if not parts:
        return numpy.zeros(0, dtype=numpy.uint8)
    return numpy.concatenate(parts)


def run_baseline(base: str, out_prefix: str, outdir: str = "shots") -> tuple[int, int]:
    """Decode base, write out_prefix.pred.01, return (shots, errors)."""
    pred = decode_file(base, outdir)
    obs = g.read_obs01(str(pathlib.Path(outdir) / f"{base}.obs.01"))
    if pred.shape != obs.shape:
        raise ValueError(f"{base}: {pred.size} predictions for {obs.size} observables")
    with open(f"{out_prefix}.pred.01", "wb") as f:
        f.write(numpy.stack([pred + ord("0"), numpy.full_like(pred, ord("\n"))], axis=1)
                .astype(numpy.uint8).tobytes())
    return int(pred.size), int(ler.logical_errors(pred, obs).sum())


def _d3_patterns() -> list[tuple[tuple[int, ...], int, int]]:
    """(syndrome, observable, weight) of all 512 X patterns on the 9 data qubits at d = 3."""
    nbrs = [g.data_neighbours(3, q) for q in range(9)]
    out = []
    for bits in itertools.product((0, 1), repeat=9):
        syn = [0] * 4
        for q, e in enumerate(bits):
            if e:
                for zi in nbrs[q]:
                    syn[zi] ^= 1
        out.append((tuple(syn), sum(bits[:3]) & 1, sum(bits)))
    return out


def exact_ler_d3(p: float, decoder: Callable[[tuple[int, ...]], int]) -> float:
    """Exact code-capacity LER at d = 3: sum p^w (1-p)^(9-w) over patterns the decoder gets wrong."""
    return sum(p ** w * (1 - p) ** (9 - w)
               for syn, obs, w in _d3_patterns() if decoder(syn) != obs)


def minweight_decoder_d3() -> Callable[[tuple[int, ...]], int]:
    """Brute-force minimum-weight class per syndrome, ties go to observable 0."""
    best: dict[tuple[int, ...], tuple[int, set[int]]] = {}
    for syn, obs, w in _d3_patterns():
        cur = best.get(syn)
        if cur is None or w < cur[0]:
            best[syn] = (w, {obs})
        elif w == cur[0]:
            cur[1].add(obs)
    table = {syn: (0 if 0 in obs else 1) for syn, (_, obs) in best.items()}
    return lambda s: table[tuple(s)]


def pymatching_decoder_d3(p: float) -> Callable[[tuple[int, ...]], int]:
    matching = matching_for(3, 1, p)
    return lambda s: int(matching.decode(numpy.array(s, dtype=numpy.uint8))[0])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="PyMatching baseline on Z-detector shots.")
    ap.add_argument("--base", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--outdir", default="shots")
    a = ap.parse_args(argv)
    try:
        rec = g.manifest_record(a.base, a.outdir)
        n, k = run_baseline(a.base, a.out, a.outdir)
    except (KeyError, ValueError, OSError) as exc:
        print(f"baseline: {exc}", file=sys.stderr)
        return 1
    lo, hi = ler.wilson(k, n)
    print(f"BASELINE d={rec['d']} rounds={rec['rounds']} p={rec['p']:.4f} shots={n} "
          f"errors={k} ler={k / n:.4e} wilson=[{lo:.4e}, {hi:.4e}]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
