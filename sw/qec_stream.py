"""Shot packing, result parsing, latency statistics and counter checks for qec_top.

Pure Python plus numpy, no pynq import, so it runs on the PC and on the board.
Bit layouts: SPEC.md 0.6 (input beats), 2.3 and 5.4 (result beats), 1.3 (histogram),
1.4 (counter consistency), 3.9 (graph file header), 6.2 (.dets.b8), 6.4 (.res.bin).
"""
import argparse
import math
import sys
from dataclasses import dataclass

import numpy as np


def read_graph_header(path: str) -> tuple[int, int, int, int]:
    """Return (d, rounds, nzdet, nedge) from line 1 `QECGRAPH v1 <D> <R> <NZDET> <NEDGE>`."""
    with open(path) as f:
        parts = f.readline().split()
    if len(parts) != 6 or parts[:2] != ["QECGRAPH", "v1"]:
        raise ValueError(f"{path}: bad graph header")
    try:
        return tuple(int(x) for x in parts[2:])
    except ValueError:
        raise ValueError(f"{path}: bad graph header") from None


def beats_in(nzdet: int) -> int:
    """BEATS: input beats per shot."""
    return -(-nzdet // 64)


def rbeats(nedge: int) -> int:
    """RES_BEATS = 1 + EBEATS: result beats per shot."""
    return 1 + -(-nedge // 64)


def nbytes(nzdet: int) -> int:
    """NBYTES: bytes per shot in a .dets.b8 file."""
    return -(-nzdet // 8)


def _shot_bytes(raw: bytes, nzdet: int) -> np.ndarray:
    nb = nbytes(nzdet)
    if len(raw) % nb:
        raise ValueError(f"bad .dets.b8 size {len(raw)} for NBYTES {nb}")
    return np.frombuffer(raw, dtype=np.uint8).reshape(-1, nb)


def pack_shots(raw: bytes, nzdet: int) -> np.ndarray:
    """Turn .dets.b8 bytes into the input stream: BEATS little-endian 64-bit words per shot."""
    shots = _shot_bytes(raw, nzdet)
    padded = np.zeros((shots.shape[0], 8 * beats_in(nzdet)), dtype=np.uint8)
    padded[:, :shots.shape[1]] = shots
    return padded.view("<u8").reshape(-1)


def popcounts(raw: bytes, nzdet: int) -> np.ndarray:
    """Detection events per shot, counting only bits zd < nzdet."""
    bits = np.unpackbits(_shot_bytes(raw, nzdet), axis=1, bitorder="little")
    return bits[:, :nzdet].sum(axis=1, dtype=np.int64)


def make_header(pred: int, len_err: int, overflow: int, num_events: int, seq: int,
                cycles: int) -> int:
    """Header beat of SPEC 5.4."""
    return ((pred & 1) | (len_err & 1) << 1 | (overflow & 1) << 2
            | (num_events & 0xFFFF) << 8 | (seq & 0xFF) << 24 | (cycles & 0xFFFFFFFF) << 32)


@dataclass
class Result:
    pred: int
    len_err: int
    overflow: int
    num_events: int
    seq: int
    cycles: int
    corr: np.ndarray  # uint8, length NEDGE


def parse_results(words: np.ndarray, nedge: int, nshots: int) -> list[Result]:
    """Split the result stream into nshots results of RES_BEATS beats each."""
    rb = rbeats(nedge)
    if len(words) != nshots * rb:
        raise ValueError(f"{len(words)} result words, expected {nshots * rb}")
    beats = np.asarray(words, dtype="<u8").reshape(nshots, rb)
    edges = np.unpackbits(np.ascontiguousarray(beats[:, 1:]).view(np.uint8), axis=1,
                          bitorder="little")
    out = []
    for i in range(nshots):
        h = int(beats[i, 0])
        v = (h >> 3) & 0x1F
        if v:
            raise ValueError(f"shot {i}: reserved header bits 7:3 = {v:#x}")
        extra = np.flatnonzero(edges[i, nedge:])
        if extra.size:
            e = nedge + int(extra[0])
            raise ValueError(f"shot {i}: correction bit {e} set beyond NEDGE {nedge}")
        out.append(Result(pred=h & 1, len_err=(h >> 1) & 1, overflow=(h >> 2) & 1,
                          num_events=(h >> 8) & 0xFFFF, seq=(h >> 24) & 0xFF,
                          cycles=h >> 32, corr=edges[i, :nedge].copy()))
    return out


def corr_line(corr: np.ndarray) -> str:
    """NEDGE characters '0'/'1', character e is corr[e]; no newline."""
    return "".join("1" if b else "0" for b in corr)


def quantile(sorted_vals: list[int], q: float) -> int:
    """Nearest-rank quantile: sorted_vals[ceil(q*n) - 1]."""
    return sorted_vals[max(math.ceil(q * len(sorted_vals)), 1) - 1]


def latency_stats(cycles: list[int], clk_mhz: float) -> dict:
    """Summary of header CYCLES values; ns = cycles * 1000 / clk_mhz."""
    v = sorted(int(c) for c in cycles)
    mean = sum(v) / len(v)
    return {"shots": len(v), "mean": mean, "p50": quantile(v, 0.5), "p99": quantile(v, 0.99),
            "p999": quantile(v, 0.999), "max": v[-1], "max_ns": v[-1] * 1000 / clk_mhz,
            "mean_ns": mean * 1000 / clk_mhz}


def hist16(cycles: list[int], shift: int) -> list[int]:
    """SPEC 1.3: bin = min(c >> shift, 15)."""
    h = [0] * 16
    for c in cycles:
        h[min(int(c) >> shift, 15)] += 1
    return h


def check_counters(regs: dict[str, int], results: list[Result], hist: list[int],
                   shift: int) -> list[str]:
    """SPEC 1.4 rules: one "<NAME> <reg value> != <expected>" message per broken rule."""
    cyc = [r.cycles for r in results]
    expected = [
        ("SHOTS_IN", regs["SHOTS_IN"], len(results)),
        ("SHOTS_DONE", regs["SHOTS_DONE"], len(results)),
        ("LEN_ERRS", regs["LEN_ERRS"], sum(r.len_err for r in results)),
        ("OVERFLOWS", regs["OVERFLOWS"], sum(r.overflow for r in results)),
        ("PRED_ONES", regs["PRED_ONES"], sum(r.pred for r in results)),
        ("EVENTS_TOTAL", regs["EVENTS_TOTAL"], sum(r.num_events for r in results)),
        ("CYCLES_LAST", regs["CYCLES_LAST"], cyc[-1] if cyc else 0),
        ("CYCLES_MAX", regs["CYCLES_MAX"], max(cyc, default=0)),
        ("CYCLES_SUM", regs["CYCLES_SUM_LO"] | regs["CYCLES_SUM_HI"] << 32, sum(cyc)),
    ]
    expected += [(f"HIST[{k}]", got, want)
                 for k, (got, want) in enumerate(zip(hist, hist16(cyc, shift)))]
    return [f"{name} {got} != {want}" for name, got, want in expected if got != want]


def unpack_file(graph: str, res: str, out: str, max_shots: int | None = None) -> int:
    """Read a raw .res.bin file and write out.pred.01 and out.corr.01; return the shot count."""
    _, _, _, nedge = read_graph_header(graph)
    rb = rbeats(nedge)
    words = np.fromfile(res, dtype="<u8")
    if len(words) % rb:
        raise ValueError(f"{res}: {len(words) * 8} bytes is not a multiple of {rb * 8}")
    nshots = len(words) // rb
    if max_shots is not None:
        nshots = min(nshots, max_shots)
    results = parse_results(words[:nshots * rb], nedge, nshots)
    with open(out + ".pred.01", "w") as f:
        f.writelines(f"{r.pred}\n" for r in results)
    with open(out + ".corr.01", "w") as f:
        f.writelines(corr_line(r.corr) + "\n" for r in results)
    return nshots


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="qec result stream helpers")
    sub = ap.add_subparsers(dest="cmd", required=True)
    u = sub.add_parser("unpack", help="write .pred.01 and .corr.01 from a .res.bin file")
    u.add_argument("--graph", required=True)
    u.add_argument("--res", required=True)
    u.add_argument("--max-shots", type=int, default=None)
    u.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    n = unpack_file(a.graph, a.res, a.out, a.max_shots)
    print(f"{n} shots -> {a.out}.pred.01, {a.out}.corr.01")
    return 0


if __name__ == "__main__":
    sys.exit(main())
