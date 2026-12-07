import hashlib, json, math, pathlib, re, subprocess, sys
import numpy as np, pytest, stim
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "model"))
import gen_shots as g
import graph_edges

MANIFEST_KEYS = {"d", "rounds", "mode", "p", "pppp", "seed", "shots", "nzdet", "nbytes", "chunk",
                 "dets_sha256", "obs_sha256", "stim_sha256", "stim_version", "numpy_version",
                 "created_pst"}


def edge_set(dem):
    out = set()
    for inst in dem.flattened():
        if inst.type != "error":
            continue
        dets = frozenset(t.val for t in inst.targets_copy() if t.is_relative_detector_id())
        obs = sum(1 for t in inst.targets_copy() if t.is_logical_observable_id()) % 2
        out.add((dets, obs))
    return out


def test_z_only_dem_mode_a_is_one_edge_per_data_qubit_symptom():
    for d in (3, 5, 7):
        dem = g.z_only_dem(d, 1, 0.05)
        assert dem.num_detectors == g.num_zdet(d, 1) and dem.num_observables == 1
        want = {(frozenset(g.data_neighbours(d, q)), int(q < d)) for q in range(d * d)}
        assert edge_set(dem) == want


def test_z_only_dem_d3_r3_sizes_and_time_edge():
    dem = g.z_only_dem(3, 3, 0.01)
    assert dem.num_detectors == 16
    e = edge_set(dem)
    assert (frozenset({1, 5}), 0) in e          # measurement flip of Z1 in round 0
    assert (frozenset({5, 6}), 0) in e          # data q4 flip before round 1
    assert all(max(dets) < 16 for dets, _ in e)


def test_z_only_dem_detector_coordinates():
    dem = g.z_only_dem(3, 3, 0.01)
    xyt, cols = g.detector_xyt(3, 3), g.z_columns(3, 3)
    coords = dem.get_detector_coordinates()
    assert coords == {zd: [float(v) for v in xyt[k]] for zd, k in enumerate(cols)}


def _spec3_keys(d, rounds, p):
    """Keys and XOR-combined probabilities of the SPEC 3.2 to 3.4 graph, written from SPEC 3 only."""
    hz, nz = (d - 1) // 2, (d * d - 1) // 2
    nzt = 1 if rounds == 1 else rounds + 1
    out = {}

    def add(key):
        q0 = out.get(key, 0.0)
        out[key] = q0 * (1 - p) + p * (1 - q0)

    for t in range(nzt):
        for q in range(d * d):
            i, j = q % d, q // d
            cand = [(i, j), (i + 1, j + 1)] if (i - j) % 2 == 0 else [(i + 1, j), (i, j + 1)]
            zis = sorted(a * hz + (b - 1) // 2 for a, b in cand if 1 <= b <= d - 1)
            add((frozenset(t * nz + z for z in zis), frozenset({0}) if j == 0 else frozenset()))
        if t < nzt - 1:
            for zi in range(nz):
                add((frozenset({t * nz + zi, (t + 1) * nz + zi}), frozenset()))
    return out


def _graph_keys(d, rounds, p, edge_list):
    """Keys and XOR-combined probabilities of an edge list (u, v, obs), each edge at probability p."""
    out = {}
    for u, v, obs in edge_list:
        key = (frozenset({u} if v == -1 else {u, v}), frozenset({0}) if obs else frozenset())
        q0 = out.get(key, 0.0)
        out[key] = q0 * (1 - p) + p * (1 - q0)
    return out


def _check_graph_matches_stim(d, rounds, edge_list, p=0.01):
    """SPEC 3.8 steps for one (D, ROUNDS): Stim's Z-only DEM equals the graph of edge_list."""
    nz = (d * d - 1) // 2
    raw = g.build_circuit(d, rounds, p).detector_error_model(decompose_errors=True).flattened()
    for inst in raw:
        if inst.type != "error":
            continue
        tg = inst.targets_copy()
        assert not any(t.is_separator() for t in tg)          # step 2: one component
        if rounds == 1:                                         # step 5
            assert not any(t.is_relative_detector_id() and nz <= t.val < 2 * nz for t in tg)
    stim_side = {}
    for inst in g.z_only_dem(d, rounds, p).flattened():
        if inst.type != "error":
            continue
        tg = inst.targets_copy()
        zds = frozenset(t.val for t in tg if t.is_relative_detector_id())
        if rounds == 1:
            assert max(zds) < nz
        key = (zds, frozenset(t.val for t in tg if t.is_logical_observable_id()))
        pr, q0 = inst.args_copy()[0], stim_side.get(key, 0.0)
        stim_side[key] = q0 * (1 - pr) + pr * (1 - q0)
    ours = _graph_keys(d, rounds, p, edge_list)
    assert set(stim_side) == set(ours), (d, rounds)
    for key, pk in ours.items():
        assert stim_side[key] == pytest.approx(pk, rel=1e-9), (d, rounds, key)
    want = d * d - d + 1 if rounds == 1 else (d + 1) * (d * d - d + 1) + rounds * nz
    assert len(ours) == want
    assert sorted(ours.values()).count(pytest.approx(0.0198, rel=1e-9)) == \
        (d - 1) * (1 if rounds == 1 else d + 1)
    return ours


GRAPH_PAIRS = [(d, r) for d in (3, 5, 7, 9, 11) for r in (1, d)]


@pytest.mark.parametrize("d,rounds", GRAPH_PAIRS)
def test_graph_matches_stim_dem(d, rounds):
    """SPEC 3.8: the Z-only DEM equals the graph that model/graph_edges.py builds (the one the
    model, the testbench and the board use), keys, multiplicity and probabilities."""
    p = 0.01
    ours = _check_graph_matches_stim(d, rounds, graph_edges.edges(d, rounds), p)
    assert ours == _spec3_keys(d, rounds, p)          # the in-test SPEC 3 copy agrees too


@pytest.mark.parametrize("d,rounds,drop", [(3, 1, 0), (5, 5, 17), (11, 11, -1)])
def test_graph_gate_catches_a_dropped_edge(d, rounds, drop):
    e = graph_edges.edges(d, rounds)
    del e[drop]
    with pytest.raises(AssertionError):
        _check_graph_matches_stim(d, rounds, e)


def test_write_shots_sizes_and_manifest(tmp_path):
    b = g.write_shots(3, 1, 0.05, 1000, 7, outdir=str(tmp_path))
    assert b == str(tmp_path / "d3_r1_p0500_s7")
    assert (tmp_path / "d3_r1_p0500_s7.dets.b8").stat().st_size == 1000
    assert (tmp_path / "d3_r1_p0500_s7.obs.01").stat().st_size == 2000
    stim_file = tmp_path / "d3_r1_p0500.stim"
    assert stim.Circuit(stim_file.read_text()) == g.build_circuit(3, 1, 0.05)
    m = g.manifest_record("d3_r1_p0500_s7", outdir=str(tmp_path))
    assert set(m) == MANIFEST_KEYS
    assert (m["d"], m["rounds"], m["mode"], m["p"], m["pppp"], m["seed"], m["shots"], m["nzdet"],
            m["nbytes"], m["chunk"]) == (3, 1, "cc", 0.05, 500, 7, 1000, 4, 1, 65536)
    sha = lambda f: hashlib.sha256((tmp_path / f).read_bytes()).hexdigest()
    assert m["dets_sha256"] == sha("d3_r1_p0500_s7.dets.b8")
    assert m["obs_sha256"] == sha("d3_r1_p0500_s7.obs.01")
    assert m["stim_sha256"] == sha("d3_r1_p0500.stim")
    assert m["stim_version"] == "1.16.0" and m["numpy_version"] == np.__version__
    assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d PST", m["created_pst"])
    g.write_shots(3, 3, 0.05, 10, 7, outdir=str(tmp_path))
    g.write_shots(3, 1, 0.05, 20, 7, outdir=str(tmp_path))
    man = json.loads((tmp_path / "manifest.json").read_text())
    assert sorted(man) == ["d3_r1_p0500_s7", "d3_r3_p0500_s7"]
    assert man["d3_r1_p0500_s7"]["shots"] == 20 and man["d3_r3_p0500_s7"]["mode"] == "phen"


def test_mode_b_bytes_per_shot(tmp_path):
    g.write_shots(5, 5, 0.01, 1000, 7, outdir=str(tmp_path))
    assert (tmp_path / "d5_r5_p0100_s7.dets.b8").stat().st_size == 9000


def test_padding_bits_zero(tmp_path):
    g.write_shots(5, 1, 0.1, 2000, 3, outdir=str(tmp_path))
    raw = np.frombuffer((tmp_path / "d5_r1_p1000_s3.dets.b8").read_bytes(), dtype=np.uint8).reshape(-1, 2)
    assert int((raw[:, 1] & 0xF0).max()) == 0


def test_b8_bits_are_stim_z_columns(tmp_path):
    g.write_shots(3, 3, 0.05, 500, 4, outdir=str(tmp_path))
    dets, obs = g.build_circuit(3, 3, 0.05).compile_detector_sampler(seed=4).sample(
        500, separate_observables=True)
    got = g.read_b8(str(tmp_path / "d3_r3_p0500_s4.dets.b8"), 16)
    assert got.dtype == bool and got.shape == (500, 16)
    assert np.array_equal(got, dets[:, g.z_columns(3, 3)])
    assert np.array_equal(g.read_obs01(str(tmp_path / "d3_r3_p0500_s4.obs.01")), obs[:, 0].astype(np.uint8))


def test_same_seed_same_bytes_other_seed_differs(tmp_path):
    a, b, c = tmp_path / "a", tmp_path / "b", tmp_path / "c"
    for p_, s in ((a, 11), (b, 11), (c, 12)):
        p_.mkdir(); g.write_shots(3, 3, 0.05, 1000, s, outdir=str(p_))
    ha = (a / "d3_r3_p0500_s11.dets.b8").read_bytes()
    assert ha == (b / "d3_r3_p0500_s11.dets.b8").read_bytes()
    assert ha != (c / "d3_r3_p0500_s12.dets.b8").read_bytes()


def test_observable_rate_proves_bitflip_noise(tmp_path):
    g.write_shots(3, 1, 0.05, 200_000, 5, outdir=str(tmp_path))     # 4 chunks of CHUNK
    obs = g.read_obs01(str(tmp_path / "d3_r1_p0500_s5.obs.01"))
    assert obs.dtype == np.uint8 and obs.shape == (200_000,)
    k, n, z = int(obs.sum()), len(obs), 3.2905           # 99.9% Wilson
    ph = k / n; den = 1 + z*z/n
    c = (ph + z*z/(2*n)) / den; h = z/den*math.sqrt(ph*(1-ph)/n + z*z/(4*n*n))
    assert c - h <= 0.1355 <= c + h


def test_mode_a_dropped_detector_raises(tmp_path, monkeypatch):
    bad = stim.Circuit(str(stim.Circuit.generated("surface_code:rotated_memory_z", distance=3, rounds=1,
                                                  before_measure_flip_probability=0.3)))
    monkeypatch.setattr(g, "build_circuit", lambda d, rounds, p: bad)
    with pytest.raises(RuntimeError, match=r"dropped t=1 detector fired in shot \d+"):
        g.write_shots(3, 1, 0.05, 100, 1, outdir=str(tmp_path))
    assert not (tmp_path / "manifest.json").exists()
    assert not (tmp_path / "d3_r1_p0500_s1.dets.b8").exists()
    assert g.main(["--d", "3", "--rounds", "1", "--p", "0.05", "--shots", "100", "--seed", "1",
                   "--outdir", str(tmp_path)]) == 1


def test_read_b8_rejects_wrong_size(tmp_path):
    f = tmp_path / "x.dets.b8"; f.write_bytes(b"\x00" * 5)
    with pytest.raises(ValueError, match=r"bad \.dets\.b8 size 5 for NBYTES 2"):
        g.read_b8(str(f), 12)


def test_cli(tmp_path):
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "gen_shots.py"), "--d", "3", "--rounds", "1",
                        "--p", "0.05", "--shots", "100", "--seed", "1", "--outdir", str(tmp_path)],
                       capture_output=True, text=True)
    assert r.returncode == 0
    assert r.stdout.strip() == f"WROTE {tmp_path}/d3_r1_p0500_s1 shots=100 nzdet=4 nbytes=1"
