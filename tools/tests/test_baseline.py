import math, pathlib, sys
import numpy as np, pytest
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import baseline as b, gen_shots as g, ler

@pytest.mark.parametrize("p,want", [(0.01, 1.7310e-3), (0.02, 6.6558e-3), (0.05, 3.6864e-2), (0.12, 1.5820e-1)])
def test_exact_minweight_d3_matches_thresholds_notes(p, want):
    assert b.exact_ler_d3(p, b.minweight_decoder_d3()) == pytest.approx(want, rel=1e-4)

@pytest.mark.parametrize("p", [0.01, 0.05, 0.12])
def test_pymatching_equals_minweight_exactly_at_d3(p):
    assert b.exact_ler_d3(p, b.pymatching_decoder_d3(p)) == pytest.approx(
        b.exact_ler_d3(p, b.minweight_decoder_d3()), rel=1e-9)

def test_sampled_baseline_inside_exact_interval(tmp_path):
    base = g.write_shots(3, 1, 0.05, 200_000, 9, outdir=str(tmp_path))
    n, k = b.run_baseline("d3_r1_p0500_s9", str(tmp_path / "pm"), outdir=str(tmp_path))
    lo, hi = ler.wilson(k, n, z=3.2905)
    assert n == 200_000 and lo <= 3.6864e-2 <= hi
    assert len((tmp_path / "pm.pred.01").read_text().splitlines()) == 200_000

def test_phenom_matching_size():
    assert b.matching_for(5, 5, 0.01).num_detectors == 72


@pytest.mark.parametrize("d,rounds,p,seed", [(3, 3, 0.03, 21), (5, 1, 0.08, 22)])
def test_spec_graph_and_dem_graph_decode_identically(d, rounds, p, seed):
    """SPEC 3.10 graph (graph_edges, add_edge per edge) and the Z-only DEM graph agree on 10,000 shots."""
    c = g.build_circuit(d, rounds, p)
    dets = c.compile_detector_sampler(seed=seed).sample(10_000)[:, g.z_columns(d, rounds)]
    dets = dets.astype(np.uint8)
    spec, dem = b.matching_for(d, rounds, p), b.matching_from_dem(d, rounds, p)
    assert spec.num_detectors == dem.num_detectors == g.num_zdet(d, rounds)
    assert spec.num_edges == dem.num_edges
    a, z = spec.decode_batch(dets), dem.decode_batch(dets)
    assert a.shape == z.shape == (10_000, 1)
    assert np.array_equal(a, z)
    assert 0 < int(a.sum()) < 10_000

def test_matching_for_rejects_bad_p():
    with pytest.raises(ValueError):
        b.matching_for(3, 1, 0.0)
    with pytest.raises(ValueError):
        b.matching_for(3, 1, 0.5)

def _undirected(m):
    out = {}
    for u, v, a in m.edges():
        key = frozenset({u}) if v is None else frozenset({u, v})
        assert key not in out
        out[key] = (a["weight"], frozenset(a["fault_ids"]), a["error_probability"])
    return out

@pytest.mark.parametrize("d,rounds", [(d, r) for d in (3, 5, 7, 9, 11) for r in (1, d)])
def test_spec_graph_equals_dem_graph(d, rounds):
    """Same undirected edges, weights, fault ids and merged probabilities on all 10 pairs.
    The two builds differ only in edge order and orientation, which can change PyMatching's
    pick among equal-weight matchings (a tie), never the matching weight."""
    p = 0.02
    a, z = _undirected(b.matching_for(d, rounds, p)), _undirected(b.matching_from_dem(d, rounds, p))
    assert set(a) == set(z)
    for k in a:
        assert a[k][1] == z[k][1]
        assert a[k][0] == pytest.approx(z[k][0], rel=1e-12)
        assert a[k][2] == pytest.approx(z[k][2], rel=1e-12)


def _reduced_pymatching_rows():
    import csv, json
    ev = ROOT / "build" / "evidence"
    if not (ev / "ler_reduced.csv").exists():
        pytest.skip("build/evidence/ler_reduced.csv not in this checkout")
    pts = json.loads((ev / "points_reduced.json").read_text())
    rows = {(r["mode"], int(r["d"]), int(r["rounds"]), float(r["p"]), int(r["seed"])): r
            for r in csv.DictReader((ev / "ler_reduced.csv").open()) if r["decoder"] == "pymatching"}
    return pts, rows


def test_reduced_pymatching_rows_reproduce(tmp_path):
    """The committed reduced pymatching rows come back exactly from matching_for (M3 proof)."""
    pts, rows = _reduced_pymatching_rows()
    assert len(pts) == len(rows) == 10
    for pt in pts:
        r = rows[(pt["mode"], pt["d"], pt["rounds"], pt["p"], pt["seed"])]
        g.write_shots(pt["d"], pt["rounds"], pt["p"], pt["shots"], pt["seed"], outdir=str(tmp_path))
        base = g.shot_base(pt["d"], pt["rounds"], pt["p"], pt["seed"])
        assert base == pt["base"]
        n, k = b.run_baseline(base, str(tmp_path / base), outdir=str(tmp_path))
        assert (n, k) == (int(r["shots"]), int(r["errors"])), base


@pytest.mark.parametrize("d,shot", [(5, 15511), (7, 8345), (9, 8560)])
def test_reduced_phen_tie_shots(tmp_path, d, shot):
    """The three shots where the SPEC 3.10 graph and the DEM graph pick different equal-weight matchings."""
    g.write_shots(d, d, 0.02, 20_000, 101, outdir=str(tmp_path))
    base = g.shot_base(d, d, 0.02, 101)
    rec = g.manifest_record(base, str(tmp_path))
    nb = (rec["nzdet"] + 7) // 8
    raw = np.fromfile(tmp_path / f"{base}.dets.b8", dtype=np.uint8).reshape(-1, nb)
    bits = np.unpackbits(raw[shot], count=rec["nzdet"], bitorder="little")
    obs = int(g.read_obs01(str(tmp_path / f"{base}.obs.01")).reshape(-1)[shot])
    a, wa = b.matching_for(d, d, 0.02).decode(bits, return_weight=True)
    z, wz = b.matching_from_dem(d, d, 0.02).decode(bits, return_weight=True)
    assert (obs, int(a[0]), int(z[0])) == (0, 0, 1)
    assert wa == pytest.approx(wz, rel=1e-12)
