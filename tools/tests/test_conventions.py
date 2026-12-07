import pathlib, sys, pytest
import stim
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import gen_shots as g

DS = [3, 5, 7, 9, 11, 13, 15]


def _circuit(d, r):
    # build_circuit stops at d = 13 (SPEC 6.1). d = 15 checks the closed-form map only,
    # on the plain generated circuit (noise adds no detectors, SPEC 0.3).
    if d <= 13:
        return g.build_circuit(d, r, 0.01)
    return stim.Circuit.generated("surface_code:rotated_memory_z", distance=d, rounds=r)


def _observable_data_qubits(c, d):
    flat = c.flattened()
    measured = []
    for inst in flat:
        if stim.gate_data(inst.name).produces_measurements:
            measured.extend(t.value for t in inst.targets_copy())
    coords = c.get_final_qubit_coordinates()
    found = set()
    for inst in flat:
        if inst.name == "OBSERVABLE_INCLUDE":
            for t in inst.targets_copy():
                x, y = (int(v) for v in coords[measured[len(measured) + t.value]])
                found.add(((y - 1) // 2) * d + (x - 1) // 2)
    return found


def _single_x_fires(d, r, q):
    # Noiseless circuit with one certain X_ERROR on data qubit q before the first round
    # (SPEC 0.9). A plain X gate would join the reference sample and fire nothing.
    marked = stim.Circuit.generated("surface_code:rotated_memory_z", distance=d, rounds=r,
                                    before_round_data_depolarization=0.5).flattened()
    i, j = q % d, q // d
    qid = (2 * i + 1) + j * (2 * d + 1)
    out, first = [], True
    for line in str(marked).splitlines():
        if line.startswith("DEPOLARIZE1("):
            if first:
                out.append(f"X_ERROR(1) {qid}")
                first = False
            continue
        out.append(line)
    c = stim.Circuit("\n".join(out))
    row = c.compile_detector_sampler(seed=0).sample(1)[0]
    return [k for k in range(len(row)) if row[k]]


@pytest.mark.parametrize("d", DS)
@pytest.mark.parametrize("mode", ["cc", "phen"])
def test_detector_map_matches_stim(d, mode):
    r = 1 if mode == "cc" else d
    nm = d * d - 1
    c = _circuit(d, r)
    assert c.num_detectors == r * nm
    assert c.num_observables == 1
    coords = c.get_detector_coordinates()
    assert [tuple(int(v) for v in coords[k]) for k in range(c.num_detectors)] == g.detector_xyt(d, r)
    assert _observable_data_qubits(c, d) == set(range(d))
    for q in range(d * d):
        assert _single_x_fires(d, r, q) == g.data_neighbours(d, q)
    zds = [g.stim_to_zd(d, r, k) for k in range(r * nm)]
    kept = [z for z in zds if z is not None]
    assert sorted(kept) == list(range(g.num_zdet(d, r)))


def test_d3_r3_zd_table_from_A1():
    want = [0, 1, 2, 3, None, 5, None, 7, 4, None, 6, None,
            None, 9, None, 11, 8, None, 10, None, 12, 13, 14, 15]
    assert [g.stim_to_zd(3, 3, k) for k in range(24)] == want


def test_d3_r1_drops_t1_layer():
    assert [g.stim_to_zd(3, 1, k) for k in range(8)] == [0, 1, 2, 3, None, None, None, None]


def test_num_zdet():
    assert [g.num_zdet(d, 1) for d in (3, 5, 7, 9, 11)] == [4, 12, 24, 40, 60]
    assert [g.num_zdet(d, d) for d in (3, 5, 7, 9, 11)] == [16, 72, 192, 400, 720]


def test_z_columns_cc_is_round0_only():
    assert g.z_columns(3, 1) == [0, 1, 2, 3]
    assert g.z_columns(5, 1) == list(range(12))


def test_z_columns_d3_r3_inverts_stim_to_zd():
    cols = g.z_columns(3, 3)
    assert len(cols) == 16
    assert all(g.stim_to_zd(3, 3, k) == zd for zd, k in enumerate(cols))
    assert cols[4] == 8 and cols[9] == 13


def test_data_neighbours_d3_from_A1_example():
    assert [g.data_neighbours(3, q) for q in range(9)] == [
        [1], [1], [3], [0, 1], [1, 2], [2, 3], [0], [2], [2]]


def test_observable_targets_are_top_row():
    for d in (3, 5, 7):
        c = g.build_circuit(d, 1, 0.01)
        dem = c.detector_error_model(decompose_errors=True)
        obs_q = set()
        for inst in dem.flattened():
            if inst.type == "error" and any(t.is_logical_observable_id() for t in inst.targets_copy()):
                obs_q.add(frozenset(t.val for t in inst.targets_copy() if t.is_relative_detector_id()))
        want = {frozenset(g.data_neighbours(d, q)) for q in range(d)}
        assert obs_q == want


def test_shot_base():
    assert g.shot_base(3, 1, 0.05, 1) == "d3_r1_p0500_s1"
    assert g.shot_base(11, 11, 0.005, 101) == "d11_r11_p0050_s101"
    with pytest.raises(ValueError):
        g.shot_base(3, 1, 0.00005, 1)


def test_bad_rounds_rejected():
    with pytest.raises(ValueError, match="rounds must be 1 or d"):
        g.build_circuit(5, 3, 0.01)


def test_bad_d_rejected():
    for d in (1, 4, 15):
        with pytest.raises(ValueError, match="d must be odd, 3..13"):
            g.build_circuit(d, 1, 0.01)


def test_noise_is_bitflip_only():
    s = str(g.build_circuit(3, 3, 0.01))
    assert "DEPOLARIZE" not in s and "X_ERROR(0.01)" in s
