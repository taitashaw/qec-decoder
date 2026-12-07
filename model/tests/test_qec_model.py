import itertools, json, pathlib, sys
import numpy as np, pytest
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "model")); sys.path.insert(0, str(ROOT / "tools"))
import qec_model as m, graph_edges as ge, invariant as inv, gen_shots as gs

def idx(edges, ends):
    return [i for i, (u, v, o) in enumerate(edges) if {u, v} == set(ends)]

def bits(n, on):
    return [1 if i in on else 0 for i in range(n)]

E31 = ge.edges(3, 1)
E33 = ge.edges(3, 3)

def ones(r): return [i for i, b in enumerate(r.corr) if b]

def test_d4_error_gives_single_bulk_edge():
    r = m.decode(bits(4, {1, 2}), 3, 1, E31)
    assert ones(r) == idx(E31, {1, 2}) and r.pred_obs0 == 0 and r.overflow == 0
    assert r.niter == 1  # SPEC 4.10 mode A row 0110

def test_lone_z3_goes_to_boundary_with_obs():
    r = m.decode(bits(4, {3}), 3, 1, E31)
    assert ones(r) == idx(E31, {3, -1}) and r.pred_obs0 == 1
    assert r.niter == 2  # SPEC 4.10 mode A row 1000

def test_lone_z0_goes_to_boundary_without_obs():
    r = m.decode(bits(4, {0}), 3, 1, E31)
    assert ones(r) == idx(E31, {0, -1}) and r.pred_obs0 == 0
    assert r.niter == 2  # SPEC 4.10 mode A row 0001

def test_lone_z1_picks_the_lowest_parallel_boundary_edge():
    r = m.decode(bits(4, {1}), 3, 1, E31)
    assert idx(E31, {1, -1}) == [0, 1]
    assert ones(r) == [0] and r.pred_obs0 == 1   # SPEC 4.10 walk-through of 0010: lowest index wins
    assert r.niter == 2  # SPEC 4.10 mode A row 0010

# SPEC 4.10, all 25 rows: (d, rounds, defects, corrected edges, c as integer, PRED_OBS0, NITER).
# Mode A d3 rows are keyed by syn (Z3..Z0); the c integer is copied from the SPEC table.
_A3 = [("0000", (), 0, 0, 0), ("0001", (6,), 64, 0, 2), ("0010", (0,), 1, 1, 2),
       ("0011", (3,), 8, 0, 1), ("0100", (7,), 128, 0, 2), ("0101", (6, 7), 192, 0, 2),
       ("0110", (4,), 16, 0, 1), ("0111", (0, 6, 7), 193, 1, 2), ("1000", (2,), 4, 1, 2),
       ("1001", (2, 6), 68, 1, 2), ("1010", (0, 2), 5, 0, 2), ("1011", (2, 3), 12, 1, 2),
       ("1100", (5,), 32, 0, 1), ("1101", (5, 6), 96, 0, 2), ("1110", (0, 2, 7), 133, 0, 2),
       ("1111", (3, 5), 40, 0, 1)]
SPEC_4_10 = [(3, 1, tuple(k for k in range(4) if syn[3 - k] == "1"), e, c, o, n)
             for syn, e, c, o, n in _A3]
SPEC_4_10 += [(3, 3, df, e, sum(1 << x for x in e), o, n) for df, e, o, n in [
    ((1, 5), (10,), 0, 1), ((5,), (13,), 1, 2), ((0, 1, 2, 3), (3, 5), 0, 1),
    ((13,), (39,), 1, 2), ((1, 13), (0, 39), 0, 2)]]
SPEC_4_10 += [(5, 1, df, e, sum(1 << x for x in e), o, n) for df, e, o, n in [
    ((0,), (0, 5), 1, 4), ((4,), (0, 6), 1, 4), ((5, 6), (2, 21), 1, 2), ((1, 4), (11, 15), 0, 2)]]


def test_spec_4_10_table_has_25_rows():
    assert len(SPEC_4_10) == 25
    assert [(d, r) for d, r, *_ in SPEC_4_10].count((3, 1)) == 16
    assert [(d, r) for d, r, *_ in SPEC_4_10].count((3, 3)) == 5
    assert [(d, r) for d, r, *_ in SPEC_4_10].count((5, 1)) == 4
    for d, r, df, e, c, o, n in SPEC_4_10:
        assert c == sum(1 << x for x in e)


@pytest.mark.parametrize("d,rounds,defects,edges_on,c_int,pred,niter", SPEC_4_10)
def test_spec_4_10_worked_examples(d, rounds, defects, edges_on, c_int, pred, niter):
    E = ge.edges(d, rounds); n = gs.num_zdet(d, rounds)
    r = m.decode(bits(n, set(defects)), d, rounds, E)
    assert len(r.corr) == len(E)
    assert sum(int(b) << i for i, b in enumerate(r.corr)) == c_int
    assert ones(r) == list(edges_on)
    assert r.pred_obs0 == pred and r.overflow == 0 and r.niter == niter


def test_empty_syndrome():
    r = m.decode([0] * 16, 3, 3, E33)
    assert sum(r.corr) == 0 and r.pred_obs0 == 0 and r.overflow == 0
    assert r.niter == 0  # SPEC 4.9 invariant I4

def test_phenom_measurement_flip_is_time_edge():
    r = m.decode(bits(16, {5, 9}), 3, 3, E33)
    assert ones(r) == idx(E33, {5, 9}) and r.pred_obs0 == 0
    assert r.niter == 1  # SPEC 4.4: two adjacent active defects merge in one grow step

def test_phenom_data_flip_is_space_edge():
    r = m.decode(bits(16, {5, 6}), 3, 3, E33)
    assert ones(r) == idx(E33, {5, 6}) and r.pred_obs0 == 0
    assert r.niter == 1  # SPEC 4.4: two adjacent active defects merge in one grow step

@pytest.mark.parametrize("d,r", [(3, 1), (3, 3)])
def test_exhaustive_invariant_d3(d, r):
    E = ge.edges(d, r); n = gs.num_zdet(d, r)
    for i in range(2 ** n):
        s = [(i >> k) & 1 for k in range(n)]
        res = m.decode(s, d, r, E)
        if res.overflow == 0:
            assert inv.syndrome_of(list(res.corr), E, n) == s, i
            assert inv.obs_of(list(res.corr), E) == res.pred_obs0, i

@pytest.mark.parametrize("d", [3, 5, 7])
def test_weight_guarantee_code_capacity(d):
    E = ge.edges(d, 1); n = gs.num_zdet(d, 1)
    nb = [gs.data_neighbours(d, q) for q in range(d * d)]
    w = (d - 1) // 2; count = 0
    for k in range(1, w + 1):
        for qs in itertools.combinations(range(d * d), k):
            s = [0] * n; o = 0
            for q in qs:
                for z in nb[q]: s[z] ^= 1
                o ^= int(q < d)
            res = m.decode(s, d, 1, E)
            assert res.overflow == 0 and res.pred_obs0 == o, qs
            count += 1
    assert count == {3: 9, 5: 325, 7: 19649}[d]

def test_random_invariant_d5_r5():
    rng = np.random.default_rng(1); E = ge.edges(5, 5); n = 72
    for _ in range(2000):
        s = (rng.random(n) < 0.05).astype(int).tolist()
        res = m.decode(s, 5, 5, E)
        if res.overflow == 0:
            assert inv.syndrome_of(list(res.corr), E, n) == s

def test_header_word():
    assert m.header_word(1, 0, 0, 2, 0) == 0x0000_0000_0000_0201
    assert m.header_word(0, 1, 0, 0, 0) == 0x0000_0000_0000_0002
    assert m.header_word(0, 0, 1, 1792, 0x1FF) == 0x0000_0000_FF07_0004

def test_run_file_three_shots(tmp_path):
    f = tmp_path / "t.dets.b8"; f.write_bytes(bytes([0x00, 0x06, 0x08]))
    g = tmp_path / "d3_r1.edges"; ge.write_edges_file(str(g), 3, 1)
    c = m.run_file(str(g), str(f), str(tmp_path / "o"))
    assert c == {"SHOTS_IN": 3, "SHOTS_DONE": 3, "LEN_ERRS": 0, "OVERFLOWS": 0,
                 "PRED_ONES": 1, "EVENTS_TOTAL": 3}
    assert (tmp_path / "o.pred.01").read_text() == "0\n0\n1\n"
    h = np.fromfile(tmp_path / "o.hdr.u64", dtype="<u8").tolist()
    assert h == [0x0, 0x0100_0200, 0x0200_0101]
    assert json.loads((tmp_path / "o.counters.json").read_text()) == c
    r = np.fromfile(tmp_path / "o.res.bin", dtype="<u8").tolist()
    assert r == [0x0, 0x0, 0x0100_0200, 0x10, 0x0200_0101, 0x4]
