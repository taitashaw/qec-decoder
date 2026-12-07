"""Union-Find surface-code decoder reference model, written from SPEC.md only (see NOTES.md).

decode() follows SPEC section 4 step by step: the growth loop of 4.4 (merge, stop test,
watchdog, simultaneous grow by half-edges), the rebuilt peel tree of 4.6 and the outputs of 4.7.
header_word() packs the SPEC 5.4 result header with CYCLES = 0. run_file() decodes a .dets.b8
file and writes the SPEC 6.4 result files plus the header words and the SPEC 1.1 counters.

CLI: .venv/bin/python model/qec_model.py --graph G --dets F.b8 --out PREFIX
         [--max-shots N] [--no-corr]
prints: MODEL shots=<n> pred_ones=<a> overflows=<b> events=<c>
"""
import argparse
import json
import pathlib
import sys
from dataclasses import dataclass
from typing import Sequence

_HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_HERE.parent / "tools"))
import graph_edges  # noqa: E402
import gen_shots  # noqa: E402

COUNTER_MAX = 0xFFFF_FFFF  # SPEC 0.1: every counter is 32 bits and saturates
NUM_EVENTS_MAX = 0xFFFF  # SPEC 5.4: NUM_EVENTS is header bits [23:8]


@dataclass(frozen=True)
class DecodeResult:
    """pred_obs0, corr, overflow per SPEC 4.7. niter is NITER of SPEC 4.4, normative per SPEC
    4.11 and reported by the model; it is a trailing field with a default, so the three-field
    form DecodeResult(pred_obs0, corr, overflow) still works."""
    pred_obs0: int
    corr: tuple[int, ...]
    overflow: int
    niter: int = 0


def _key(x: int, b: int) -> int:
    """SPEC 4.1 vertex key: key(B) = 0, key(v) = v + 1 for a real vertex v."""
    return 0 if x == b else x + 1


def _ends(edges: list[tuple[int, int, int]], nv: int) -> list[tuple[int, int]]:
    """SPEC 4.2 endpoints (u, v) per edge, with the boundary (-1 in the graph file) as B = nv."""
    out = []
    for e, (u, v, obs) in enumerate(edges):
        if v == -1:
            v = nv
        if not (0 <= u < nv and 0 <= v <= nv and u != v) or obs not in (0, 1):
            raise ValueError(f"edge {e}: bad edge ({u}, {v}, {obs}) for NV = {nv}")
        out.append((u, v))
    return out


def _clusters(nv: int, adj: list[list[tuple[int, int]]], s: list[int],
              syn: Sequence[int]) -> tuple[list[int], list[int], list[int], list[list[int]]]:
    """SPEC 4.4 step (1) merge and the SPEC 4.6 peel-tree distances.

    Clusters are the connected components of (V plus B, full edges). Vertices are visited in
    increasing key order (B first, then v = 0, 1, ...), so the first vertex of each component is
    its lowest key: that vertex is the root r and cid = key(r) (SPEC 4.3). A breadth-first
    search from r over full edges gives dist(x) (SPEC 4.6).
    Returns (root, dist, par, order): root[x] is the root vertex of x's cluster, par[r] the
    cluster parity stored at its root, order the vertices of each cluster in BFS order.
    """
    b = nv
    root = [-1] * (nv + 1)
    dist = [0] * (nv + 1)
    par = [0] * (nv + 1)
    order = []
    for r in [b] + list(range(nv)):
        if root[r] != -1:
            continue
        root[r] = r
        seen = [r]
        p = 0
        i = 0
        while i < len(seen):
            x = seen[i]
            i += 1
            if x != b:
                p ^= syn[x]
            for e, y in adj[x]:
                if s[e] == 2 and root[y] == -1:
                    root[y] = r
                    dist[y] = dist[x] + 1
                    seen.append(y)
        par[r] = p
        order.append(seen)
    return root, dist, par, order


def _grow(nv: int, ends: list[tuple[int, int]], adj: list[list[tuple[int, int]]],
          syn: Sequence[int]):
    """SPEC 4.4 growth loop (normative).

    loop: (1) merge, (2) stop when no cluster is active, (3) watchdog NITER == ITER_MAX =
    2*NEDGE sets OVERFLOW, (4) grow every edge with s[e] < 2 and cid(u) != cid(v), all at once
    from the step (1) state: s[e] = min(2, s[e] + act(u) + act(v)), act(B) = 0, (5) NITER += 1.
    Returns (s, niter, overflow, clusters of the final step (1)).
    """
    ne = len(ends)
    iter_max = 2 * ne
    s = [0] * ne
    niter = 0
    while True:
        cl = _clusters(nv, adj, s, syn)
        root, _, par, _ = cl
        act = [0] * (nv + 1)
        # act(C) = par(C) and not bnd(C). B is visited first, so B's cluster has root B and
        # no real vertex is its root: that cluster never grows (SPEC 4.4).
        for r in range(nv):
            if root[r] == r and par[r]:
                act[r] = 1
        if not any(act):
            return s, niter, 0, cl
        if niter == iter_max:
            return s, niter, 1, cl
        new = s[:]
        for e, (u, v) in enumerate(ends):
            ru, rv = root[u], root[v]
            if s[e] < 2 and ru != rv:
                new[e] = min(2, s[e] + act[ru] + act[rv])
        s = new
        niter += 1


def _peel(nv: int, ends: list[tuple[int, int]], adj: list[list[tuple[int, int]]],
          s: list[int], syn: Sequence[int], cl) -> list[int]:
    """SPEC 4.6 peel (normative), sequential form.

    The tree is rebuilt from the final full edges: pe(x) is the full edge from x to a vertex at
    dist(x) - 1 with the lowest edge index. Vertices x != r are processed in decreasing dist; a
    working bit w[x] starts at syn[x] (0 for B); if w[x] = 1, c[pe(x)] = 1 and the other
    endpoint's w flips. Edges that are not tree edges stay 0.
    """
    root, dist, _, order = cl
    c = [0] * len(ends)
    w = [0] * (nv + 1)
    for x in range(nv):
        w[x] = syn[x]
    for members in order:
        for x in reversed(members):  # BFS order reversed is decreasing dist
            if x == root[x]:
                continue
            pe = -1
            for e, y in adj[x]:  # adj[x] is sorted by edge index
                if s[e] == 2 and dist[y] == dist[x] - 1:
                    pe = e
                    break
            if w[x]:
                c[pe] = 1
                u, v = ends[pe]
                w[v if u == x else u] ^= 1
    return c


def decode(syn: Sequence[int], d: int, rounds: int,
           edges: list[tuple[int, int, int]]) -> DecodeResult:
    """SPEC 4.4, 4.6, 4.7: decode one shot of NZDET Z-detector bits in zd order.

    SPEC 4.1: vertex v is zd = v, plus the boundary vertex B. SPEC 4.7: PRED_OBS0 is the XOR
    of obs(e) over the correction; when OVERFLOW = 1, c is all 0 and PRED_OBS0 = 0.
    SPEC 4.11: the result also carries NITER, the grow steps done by the 4.4 loop (ITER_MAX when
    the watchdog fired).
    """
    nv = graph_edges.num_zdet(d, rounds)
    if len(syn) != nv:
        raise ValueError(f"syn has {len(syn)} bits, NZDET is {nv}")
    if any(x not in (0, 1) for x in syn):
        raise ValueError("syn bits must be 0 or 1")
    syn = [int(x) for x in syn]
    ends = _ends(edges, nv)
    adj: list[list[tuple[int, int]]] = [[] for _ in range(nv + 1)]
    for e, (u, v) in enumerate(ends):  # appended in edge order, so each list is sorted
        adj[u].append((e, v))
        adj[v].append((e, u))
    s, niter, overflow, cl = _grow(nv, ends, adj, syn)
    if overflow:
        return DecodeResult(0, (0,) * len(edges), 1, niter)
    c = _peel(nv, ends, adj, s, syn, cl)
    pred = 0
    for e, ce in enumerate(c):
        if ce:
            pred ^= edges[e][2]
    return DecodeResult(pred, tuple(c), 0, niter)


def header_word(pred_obs0: int, len_err: int, overflow: int, num_events: int, seq: int) -> int:
    """SPEC 5.4 result header with CYCLES = 0: [0] PRED_OBS0, [1] LEN_ERR, [2] OVERFLOW,
    [7:3] 0, [23:8] NUM_EVENTS, [31:24] SEQ mod 256, [63:32] CYCLES."""
    for name, val in (("pred_obs0", pred_obs0), ("len_err", len_err), ("overflow", overflow)):
        if val not in (0, 1):
            raise ValueError(f"{name} must be 0 or 1, got {val}")
    if not 0 <= num_events <= NUM_EVENTS_MAX:
        raise ValueError(f"num_events {num_events} does not fit 16 bits")
    if seq < 0:
        raise ValueError(f"seq must be >= 0, got {seq}")
    return pred_obs0 | (len_err << 1) | (overflow << 2) | (num_events << 8) | ((seq % 256) << 24)


def run_file(graph: str, dets_b8: str, out_prefix: str, max_shots: int | None = None,
             write_corr: bool = True) -> dict:
    """Decode every shot of a .dets.b8 file (SPEC 6.2) on the SPEC 3.9 graph file.

    Writes out_prefix.res.bin (SPEC 6.4: RES_BEATS little-endian beats per shot, CYCLES = 0),
    out_prefix.pred.01, out_prefix.corr.01 (when write_corr), out_prefix.hdr.u64 (one header
    word per shot) and out_prefix.counters.json (SPEC 1.1 counters, saturating per SPEC 0.1).
    SEQ of shot i is i % 256 (the run starts after reset or CLEAR). LEN_ERRS is 0: a file
    always holds whole shots.
    """
    d, rounds, nzdet, edges = graph_edges.read_edges_file(graph)
    if nzdet != graph_edges.num_zdet(d, rounds):
        raise ValueError(f"{graph}: NZDET {nzdet} does not match d = {d}, rounds = {rounds}")
    shots = gen_shots.read_b8(dets_b8, nzdet)
    if max_shots is not None:
        shots = shots[:max_shots]
    ebeats = (len(edges) + 63) // 64  # SPEC 0.1 ceil_div, 4.8
    mask = (1 << 64) - 1
    cnt = {"SHOTS_IN": 0, "SHOTS_DONE": 0, "LEN_ERRS": 0, "OVERFLOWS": 0,
           "PRED_ONES": 0, "EVENTS_TOTAL": 0}

    def bump(k: str, n: int) -> None:
        cnt[k] = min(COUNTER_MAX, cnt[k] + n)

    pre = str(out_prefix)
    corr_f = open(pre + ".corr.01", "w", encoding="ascii", newline="\n") if write_corr else None
    with open(pre + ".res.bin", "wb") as res_f, open(pre + ".hdr.u64", "wb") as hdr_f, \
            open(pre + ".pred.01", "w", encoding="ascii", newline="\n") as pred_f:
        try:
            for i, row in enumerate(shots):
                syn = [int(x) for x in row]
                r = decode(syn, d, rounds, edges)
                nev = sum(syn)
                hdr = header_word(r.pred_obs0, 0, r.overflow, nev, i)
                vec = 0
                for e, ce in enumerate(r.corr):
                    if ce:
                        vec |= 1 << e
                hdr_b = hdr.to_bytes(8, "little")
                hdr_f.write(hdr_b)
                res_f.write(hdr_b + b"".join(((vec >> (64 * w)) & mask).to_bytes(8, "little")
                                             for w in range(ebeats)))
                pred_f.write(f"{r.pred_obs0}\n")
                if corr_f is not None:
                    corr_f.write("".join(str(x) for x in r.corr) + "\n")
                bump("SHOTS_IN", 1)
                bump("SHOTS_DONE", 1)
                bump("OVERFLOWS", r.overflow)
                bump("PRED_ONES", r.pred_obs0)
                bump("EVENTS_TOTAL", nev)
        finally:
            if corr_f is not None:
                corr_f.close()
    with open(pre + ".counters.json", "w", encoding="ascii", newline="\n") as f:
        f.write(json.dumps(cnt, indent=2) + "\n")
    return cnt


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Union-Find reference model (SPEC section 4).")
    ap.add_argument("--graph", required=True, help="SPEC 3.9 graph file")
    ap.add_argument("--dets", required=True, help="Z-detector .dets.b8 shot file")
    ap.add_argument("--out", required=True, help="output prefix")
    ap.add_argument("--max-shots", type=int, default=None)
    ap.add_argument("--no-corr", action="store_true", help="do not write PREFIX.corr.01")
    a = ap.parse_args(argv)
    c = run_file(a.graph, a.dets, a.out, max_shots=a.max_shots, write_corr=not a.no_corr)
    print(f"MODEL shots={c['SHOTS_DONE']} pred_ones={c['PRED_ONES']} "
          f"overflows={c['OVERFLOWS']} events={c['EVENTS_TOTAL']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
