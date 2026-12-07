import csv, pathlib, sys
import numpy as np
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "model"))
import sinter_decoders as sd, gen_shots as g

def test_infer_d_rounds():
    assert sd.infer_d_rounds(g.build_circuit(5, 5, 0.01).detector_error_model()) == (5, 5)
    assert sd.infer_d_rounds(g.build_circuit(7, 1, 0.01).detector_error_model()) == (7, 1)

def test_strip_to_z_d3_r3():
    row = np.zeros((2, 3), dtype=np.uint8)
    row[0, 1] = 1 << 0          # Stim k = 8 -> zd 4 (SPEC 0.5 table)
    row[1, 0] = 1 << 4          # Stim k = 4 is X-type -> dropped
    z = sd.strip_to_z(row, 3, 3)
    assert z.shape == (2, 2)
    assert z[0].tolist() == [1 << 4, 0] and z[1].tolist() == [0, 0]

def test_model_decoder_in_sinter(tmp_path):
    out = tmp_path / "s.csv"
    sd.collect_model_vs_pymatching("cc", [3], [0.05], max_shots=2000, max_errors=10**9,
                                   out_csv=str(out), workers=2)
    rows = [r for r in csv.DictReader(open(out)) if r["decoder"] in ("pymatching", "qec_model")]
    assert sorted(r["decoder"] for r in rows) == ["pymatching", "qec_model"]
    assert all(int(r["shots"]) == 2000 for r in rows)

def _fake_run_shot(tmp_path, body):
    s = tmp_path / "fake_run_shot.sh"
    s.write_text("#!/usr/bin/env bash\nset -eu\n" + body)
    s.chmod(0o755)
    return s

def _decode_files(dec, tmp_path, d, rounds, packed):
    c = g.build_circuit(d, rounds, 0.05)
    dem_path = tmp_path / "x.dem"
    c.detector_error_model().to_file(dem_path)
    dets_in = tmp_path / "in.b8"
    packed.tofile(dets_in)
    out = tmp_path / "out.b8"
    work = tmp_path / "work"
    work.mkdir()
    dec.decode_via_files(num_shots=packed.shape[0], num_dets=c.num_detectors, num_obs=1,
                         dem_path=dem_path, dets_b8_in_path=dets_in,
                         obs_predictions_b8_out_path=out, tmp_dir=work)
    return np.fromfile(out, dtype=np.uint8), work

def test_verilator_decoder_files(tmp_path):
    # The fake writes QEC_D, QEC_ROUNDS and the Z-only file size, then predicts 1, 0.
    s = _fake_run_shot(tmp_path, 'echo "$QEC_D $QEC_ROUNDS $(stat -c %s "$1")" > "$2.env"\n'
                                 'printf "1\\n0\\n" > "$2.pred.01"\n')
    row = np.zeros((2, 3), dtype=np.uint8)
    pred, work = _decode_files(sd.VerilatorDecoder(s), tmp_path, 3, 3, row)
    assert pred.tolist() == [1, 0]
    assert (work / "z.env").read_text().split() == ["3", "3", "4"]  # 2 shots x 2 bytes

def test_verilator_decoder_exit_3(tmp_path):
    import pytest
    s = _fake_run_shot(tmp_path, "exit 3\n")
    with pytest.raises(RuntimeError, match="run_shot.sh exit 3"):
        _decode_files(sd.VerilatorDecoder(s), tmp_path, 3, 3, np.zeros((2, 3), dtype=np.uint8))

def test_model_decoder_overflow_raises(monkeypatch):
    import pytest, qec_model
    dem = g.build_circuit(3, 1, 0.05).detector_error_model()
    comp = sd.ModelDecoder().compile_decoder_for_dem(dem=dem)
    monkeypatch.setattr(sd.qec_model, "decode", lambda *a: qec_model.DecodeResult(0, (), 1))
    with pytest.raises(RuntimeError, match="model overflow in 3 shots"):
        comp.decode_shots_bit_packed(bit_packed_detection_event_data=np.zeros((3, 1), np.uint8))
