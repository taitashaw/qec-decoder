import pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "model")); sys.path.insert(0, str(ROOT / "tools"))
import graph_edges as g

H3 = [(1,-1,1),(1,-1,1),(3,-1,1),(0,1,0),(1,2,0),(2,3,0),(0,-1,0),(2,-1,0),(2,-1,0)]

def test_d3_r1_counts():
    assert g.num_zdet(3, 1) == 4
    assert len(g.edges(3, 1)) == 9

def test_d3_r1_matches_hand_layout_h3():
    assert g.edges(3, 1) == H3

def test_d5_r1_counts_and_lone_d3_neighbours():
    e = g.edges(5, 1)
    assert g.num_zdet(5, 1) == 12 and len(e) == 25
    assert e[5] == (0, 2, 0) and e[10] == (0, 3, 0)
    assert [i for i, (u, v, o) in enumerate(e) if v == -1] == [0, 1, 2, 3, 4, 20, 21, 22, 23, 24]

def test_d3_r3_has_time_edges_between_layers():
    e = g.edges(3, 3)
    assert g.num_zdet(3, 3) == 16
    pairs = {frozenset((u, v)) for u, v, o in e if v != -1}
    assert frozenset((4, 8)) in pairs and frozenset((3, 7)) in pairs

def test_file_round_trip(tmp_path):
    p = tmp_path / "d3_r1.edges"
    g.write_edges_file(str(p), 3, 1)
    assert p.read_text().splitlines()[0] == "QECGRAPH v1 3 1 4 9"
    assert g.read_edges_file(str(p)) == (3, 1, 4, H3)

def _zd_map(circ, d, r):
    # Stim index k -> zd (SPEC 0.4, 0.5), from Stim's own detector coordinates; X detectors dropped.
    hz, nz, m = (d - 1) // 2, (d * d - 1) // 2, {}
    for k, (x, y, t) in circ.get_detector_coordinates().items():
        a, b, t = int(x) // 2, int(y) // 2, int(t)
        if a % 2 == b % 2 and (r > 1 or t == 0):     # Z type; ROUNDS 1 keeps round 0 only
            m[k] = t * nz + a * hz + (b - 1) // 2
    return m

def _stim_edges(d, r):
    import gen_shots
    circ = gen_shots.build_circuit(d, r, 0.01)
    zd = _zd_map(circ, d, r)
    dem = circ.detector_error_model(decompose_errors=True)
    out = set()
    def add(dets, obs):
        z = frozenset(zd[k] for k in dets if k in zd)
        if z: out.add((z, obs))
    for inst in dem.flattened():
        if inst.type != "error":
            continue
        dets, obs = [], 0
        for t in inst.targets_copy():
            if t.is_relative_detector_id(): dets.append(t.val)
            elif t.is_logical_observable_id(): obs ^= 1
            elif t.is_separator():
                add(dets, obs); dets, obs = [], 0
        add(dets, obs)
    return out

def _our_edges(d, r):
    return {(frozenset([u] if v == -1 else [u, v]), o) for u, v, o in g.edges(d, r)}

def test_matches_stim_dem_d3_r1(): assert _our_edges(3, 1) == _stim_edges(3, 1)
def test_matches_stim_dem_d5_r1(): assert _our_edges(5, 1) == _stim_edges(5, 1)
def test_matches_stim_dem_d3_r3(): assert _our_edges(3, 3) == _stim_edges(3, 3)
