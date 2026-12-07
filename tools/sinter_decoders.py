"""The Python model and the Verilator build as sinter decoders.

sinter is the cross-check path: it samples fresh shots and stops at max_errors, so it gives an
independent model versus PyMatching curve. The primary result path is the plain loop of tools/collect.py on
fixed shot files. The board is never driven through sinter.
"""
import argparse
import os
import pathlib
import subprocess
import sys

import numpy
import sinter
import stim

_HERE = pathlib.Path(__file__).resolve().parent
ROOT = _HERE.parent
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(ROOT / "model"))
import gen_shots  # noqa: E402
import graph_edges  # noqa: E402
import qec_model  # noqa: E402

RUN_SHOT = ROOT / "sim" / "run_shot.sh"
MODES = {"cc", "phen"}


def infer_d_rounds(dem: stim.DetectorErrorModel) -> tuple[int, int]:
    """D = max x / 2, ROUNDS = max t over the detector coordinates (SPEC 0.4, 0.5)."""
    coords = dem.get_detector_coordinates().values()
    return int(max(c[0] for c in coords)) // 2, int(max(c[2] for c in coords))


def strip_to_z(packed: numpy.ndarray, d: int, rounds: int) -> numpy.ndarray:
    """Full-detector b8 rows to Z-only b8 rows in zd order (SPEC 6.2)."""
    ndet = rounds * (d * d - 1)
    bits = numpy.unpackbits(packed, axis=1, count=ndet, bitorder="little")
    return numpy.packbits(bits[:, gen_shots.z_columns(d, rounds)], axis=1, bitorder="little")


def _check_one_obs(num_obs: int) -> None:
    if num_obs != 1:
        raise ValueError(f"expected 1 observable, got {num_obs}")


class _CompiledModel(sinter.CompiledDecoder):
    def __init__(self, d: int, rounds: int):
        self.d, self.rounds = d, rounds
        self.edges = graph_edges.edges(d, rounds)
        self.nzdet = graph_edges.num_zdet(d, rounds)

    def decode_shots_bit_packed(self, *, bit_packed_detection_event_data: numpy.ndarray) -> numpy.ndarray:
        z = strip_to_z(bit_packed_detection_event_data, self.d, self.rounds)
        syn = numpy.unpackbits(z, axis=1, count=self.nzdet, bitorder="little")
        pred = numpy.zeros((syn.shape[0], 1), dtype=numpy.uint8)
        overflows = 0
        for i, row in enumerate(syn):
            r = qec_model.decode(row.tolist(), self.d, self.rounds, self.edges)
            overflows += r.overflow
            pred[i, 0] = r.pred_obs0
        if overflows:
            raise RuntimeError(f"model overflow in {overflows} shots")
        return pred


class ModelDecoder(sinter.Decoder):
    """qec_model.decode per shot; any overflow raises, so no row hides a dropped shot."""

    def compile_decoder_for_dem(self, *, dem: stim.DetectorErrorModel) -> sinter.CompiledDecoder:
        _check_one_obs(dem.num_observables)
        return _CompiledModel(*infer_d_rounds(dem))


class VerilatorDecoder(sinter.Decoder):
    """Runs sim/run_shot.sh on the Z-only shots of each sinter batch."""

    def __init__(self, script: str | os.PathLike = RUN_SHOT):
        self.script = str(script)

    def decode_via_files(self, *, num_shots: int, num_dets: int, num_obs: int,
                         dem_path: pathlib.Path, dets_b8_in_path: pathlib.Path,
                         obs_predictions_b8_out_path: pathlib.Path,
                         tmp_dir: pathlib.Path) -> None:
        _check_one_obs(num_obs)
        d, rounds = infer_d_rounds(stim.DetectorErrorModel.from_file(dem_path))
        raw = numpy.fromfile(dets_b8_in_path, dtype=numpy.uint8)
        packed = raw.reshape(num_shots, (num_dets + 7) // 8)
        tmp = pathlib.Path(tmp_dir)
        dets = tmp / "z.dets.b8"
        prefix = tmp / "z"
        strip_to_z(packed, d, rounds).tofile(dets)
        env = dict(os.environ, QEC_D=str(d), QEC_ROUNDS=str(rounds))
        c = subprocess.run([self.script, str(dets), str(prefix)], env=env,
                           stdin=subprocess.DEVNULL).returncode
        if c != 0:
            raise RuntimeError(f"run_shot.sh exit {c}")
        lines = pathlib.Path(str(prefix) + ".pred.01").read_text(encoding="ascii").split()
        if len(lines) != num_shots or any(x not in ("0", "1") for x in lines):
            raise RuntimeError(f"bad .pred.01: {len(lines)} lines for {num_shots} shots")
        pred = numpy.array([[int(x)] for x in lines], dtype=numpy.uint8)
        pred.tofile(obs_predictions_b8_out_path)


def _merge_csv(path: str) -> None:
    """Rewrite sinter's per-batch resume rows as one merged row per task and decoder.

    The header names are written without sinter's padding, so csv.DictReader keys are plain
    (shots, errors, ...); sinter still reads the file back for resume.
    """
    stats = sinter.read_stats_from_csv_files(path)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="ascii", newline="\n") as f:
        f.write(",".join(h.strip() for h in sinter.CSV_HEADER.split(",")) + "\n")
        for s in stats:
            f.write(s.to_csv_line() + "\n")
    os.replace(tmp, path)


def collect_model_vs_pymatching(mode: str, ds: list[int], ps: list[float], max_shots: int,
                                max_errors: int, out_csv: str, workers: int) -> None:
    """sinter.collect of PyMatching and the model on fresh bit-flip shots, rows in out_csv."""
    if mode not in MODES:
        raise ValueError(f"mode must be cc or phen, got {mode!r}")
    tasks = []
    for d in ds:
        r = 1 if mode == "cc" else d
        for p in ps:
            tasks.append(sinter.Task(circuit=gen_shots.build_circuit(d, r, p),
                                     json_metadata={"mode": mode, "d": d, "r": r, "p": p}))
    pathlib.Path(out_csv).parent.mkdir(parents=True, exist_ok=True)
    sinter.collect(num_workers=workers, tasks=tasks, decoders=["pymatching", "qec_model"],
                   custom_decoders={"qec_model": ModelDecoder()}, max_shots=max_shots,
                   max_errors=max_errors, save_resume_filepath=out_csv)
    _merge_csv(out_csv)


def main(argv: list[str] | None = None) -> int:
    import plan_points
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mode", required=True, choices=sorted(MODES))
    ap.add_argument("--max-shots", type=int, required=True)
    ap.add_argument("--max-errors", type=int, required=True)
    ap.add_argument("--workers", type=int, required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    collect_model_vs_pymatching(a.mode, plan_points.DS, plan_points.PS[a.mode], a.max_shots,
                                a.max_errors, a.out, a.workers)
    return 0


if __name__ == "__main__":
    sys.exit(main())
