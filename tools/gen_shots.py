"""Stim circuits, the Z-detector map, the Z-only DEM and shot files (SPEC 0.2 to 0.5, 3.8, 6)."""
import argparse
import datetime
import hashlib
import json
import pathlib
import sys

import numpy
import stim

ROOT = pathlib.Path(__file__).resolve().parents[1]
SUPPORTED_D = (3, 5, 7, 9, 11, 13)
CHUNK = 65536  # sampling chunk, part of the record (SPEC 6.2)


def _frozen_versions(names):
    """Read name==version lines from requirements.txt (the pinned versions)."""
    found = {}
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        key, _, ver = line.strip().partition("==")
        if key.lower() in names:
            found[key.lower()] = ver
    return found


PINS: dict[str, str] = {"stim": "1.16.0", "sinter": "1.16.0", "pymatching": "2.4.0",
                        **_frozen_versions(("numpy", "matplotlib"))}


def installed_versions() -> dict[str, str]:
    import matplotlib
    import numpy
    import pymatching
    import sinter
    return {"stim": stim.__version__, "sinter": sinter.__version__,
            "pymatching": pymatching.__version__, "numpy": numpy.__version__,
            "matplotlib": matplotlib.__version__}


def _pppp(p: float) -> int:
    """p in units of 1e-4 (SPEC 6.3). Raises unless p is a whole multiple in [0.0001, 0.9999]."""
    n = round(p * 10000)
    if abs(n / 10000 - p) >= 1e-12 or not 1 <= n <= 9999:
        raise ValueError("p must be a multiple of 1e-4 below 1")
    return n


def build_circuit(d: int, rounds: int, p: float) -> stim.Circuit:
    """Bit-flip memory-Z circuit of SPEC 6.1."""
    if d not in SUPPORTED_D:
        raise ValueError("d must be odd, 3..13")
    if rounds not in (1, d):
        raise ValueError("rounds must be 1 or d")
    _pppp(p)
    c = stim.Circuit.generated("surface_code:rotated_memory_z", distance=d, rounds=rounds,
                               before_round_data_depolarization=p,
                               before_measure_flip_probability=(p if rounds == d else 0.0))
    return stim.Circuit(str(c).replace("DEPOLARIZE1(", "X_ERROR("))


def _check_shape(d: int, rounds: int) -> None:
    if d < 3 or d % 2 == 0:
        raise ValueError("d must be odd and at least 3")
    if rounds not in (1, d):
        raise ValueError("rounds must be 1 or d")


def _zi_to_ab(d: int, zi: int) -> tuple[int, int]:
    hz = (d - 1) // 2
    a, m = zi // hz, zi % hz
    return a, 2 * m + 2 - (a % 2)


def _slot_to_ab(d: int, s: int) -> tuple[int, int]:
    hz = (d - 1) // 2
    if s < hz:
        return 2 * s + 1, 0
    if s < hz + d * (d - 1):
        s2 = s - hz
        b = 1 + s2 // d
        return s2 % d + (b % 2), b
    return 2 * (s - hz - d * (d - 1)) + 2, d


def detector_xyt(d: int, rounds: int) -> list[tuple[int, int, int]]:
    """(x, y, t) of Stim detector k, SPEC 0.5 groups 1 to 3 (closed form, no Stim call)."""
    _check_shape(d, rounds)
    nz, nm = (d * d - 1) // 2, d * d - 1
    out = []
    for zi in range(nz):
        a, b = _zi_to_ab(d, zi)
        out.append((2 * a, 2 * b, 0))
    for k in range((rounds - 1) * nm):
        a, b = _slot_to_ab(d, k % nm)
        out.append((2 * a, 2 * b, 1 + k // nm))
    for zi in range(nz):
        a, b = _zi_to_ab(d, zi)
        out.append((2 * a, 2 * b, rounds))
    return out


def num_zdet(d: int, rounds: int) -> int:
    """NZDET = NZT * NZ (SPEC 0.2)."""
    _check_shape(d, rounds)
    nzt = 1 if rounds == 1 else rounds + 1
    return nzt * (d * d - 1) // 2


def stim_to_zd(d: int, rounds: int, k: int) -> int | None:
    """zd = t*NZ + zi for a kept Z detector k, else None (SPEC 0.5)."""
    _check_shape(d, rounds)
    hz, nz, nm = (d - 1) // 2, (d * d - 1) // 2, d * d - 1
    if not 0 <= k < rounds * nm:
        raise ValueError("k out of range")
    if k < nz:
        return k
    if rounds == 1:
        return None
    if k >= nz + (rounds - 1) * nm:
        return rounds * nz + k - nz - (rounds - 1) * nm
    t = 1 + (k - nz) // nm
    a, b = _slot_to_ab(d, (k - nz) % nm)
    if a % 2 != b % 2:
        return None
    return t * nz + a * hz + (b - 1) // 2


def z_columns(d: int, rounds: int) -> list[int]:
    """zcols[zd] = Stim index k of Z detector zd (SPEC 6.2)."""
    cols = [-1] * num_zdet(d, rounds)
    for k in range(rounds * (d * d - 1)):
        zd = stim_to_zd(d, rounds, k)
        if zd is not None:
            cols[zd] = k
    return cols


def data_neighbours(d: int, q: int) -> list[int]:
    """zi of the Z stabilizers that check data qubit q, ascending (SPEC 0.4)."""
    if not 0 <= q < d * d:
        raise ValueError("q out of range")
    hz = (d - 1) // 2
    i, j = q % d, q // d
    out = []
    for a in (i, i + 1):
        for b in (j, j + 1):
            if a % 2 == b % 2 and 1 <= b <= d - 1:
                out.append(a * hz + (b - 1) // 2)
    return sorted(out)


def shot_base(d: int, rounds: int, p: float, seed: int) -> str:
    """Base name d{D}_r{R}_p{PPPP}_s{SEED} (SPEC 6.3)."""
    if d not in SUPPORTED_D:
        raise ValueError("d must be odd, 3..13")
    if rounds not in (1, d):
        raise ValueError("rounds must be 1 or d")
    if not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be in 0..2^32-1")
    return f"d{d}_r{rounds}_p{_pppp(p):04d}_s{seed}"


def _is_z_detector(d: int, rounds: int, k: int) -> bool:
    """True when Stim detector k is a Z-type detector (SPEC 0.5 groups 1 to 3)."""
    nz, nm = (d * d - 1) // 2, d * d - 1
    if k < nz or k >= nz + (rounds - 1) * nm:
        return True
    a, b = _slot_to_ab(d, (k - nz) % nm)
    return a % 2 == b % 2


def z_only_dem(d: int, rounds: int, p: float) -> stim.DetectorErrorModel:
    """Z-detector part of Stim's DEM, detectors renumbered to zd (SPEC 3.8 step 2)."""
    dem = build_circuit(d, rounds, p).detector_error_model(decompose_errors=True).flattened()
    xyt, cols = detector_xyt(d, rounds), z_columns(d, rounds)
    out = stim.DetectorErrorModel()
    for inst in dem:
        if inst.type != "error":
            continue
        pr = inst.args_copy()[0]
        comps, cur = [], []
        for t in inst.targets_copy():
            if t.is_separator():
                comps.append(cur)
                cur = []
            else:
                cur.append(t)
        comps.append(cur)
        for comp in comps:
            ks = [t.val for t in comp if t.is_relative_detector_id()]
            zflags = {_is_z_detector(d, rounds, k) for k in ks}
            if zflags == {False}:
                continue
            if zflags == {True, False}:
                raise ValueError("mixed X/Z component")
            targets = []
            for t in comp:
                if t.is_relative_detector_id():
                    zd = stim_to_zd(d, rounds, t.val)
                    if zd is None:
                        raise ValueError(f"component on dropped detector k={t.val}")
                    targets.append(stim.target_relative_detector_id(zd))
                else:
                    targets.append(t)
            out.append("error", pr, targets)
    for zd, k in enumerate(cols):
        out.append("detector", list(xyt[k]), [stim.target_relative_detector_id(zd)])
    return out


def _sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _now_pst() -> str:
    t = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=8)
    return t.strftime("%Y-%m-%d %H:%M PST")


def _sample_to_files(sampler, shots, rounds, nz, cols, dets_path, obs_path) -> None:
    """One sampler, CHUNK shots per call, so the chunks continue one random stream (SPEC 6.2)."""
    done = 0
    with open(dets_path, "wb") as fd, open(obs_path, "wb") as fo:
        while done < shots:
            n = min(CHUNK, shots - done)
            dets, obs = sampler.sample(n, separate_observables=True)
            if rounds == 1:
                fired = numpy.flatnonzero(dets[:, nz:2 * nz].any(axis=1))
                if fired.size:
                    raise RuntimeError(f"dropped t=1 detector fired in shot {done + int(fired[0])}")
            fd.write(numpy.packbits(dets[:, cols], axis=1, bitorder="little").tobytes())
            lines = numpy.full((n, 2), ord("\n"), dtype=numpy.uint8)
            lines[:, 0] = ord("0") + obs[:, 0]
            fo.write(lines.tobytes())
            done += n


def write_shots(d: int, rounds: int, p: float, shots: int, seed: int, outdir: str = "shots") -> str:
    """Sample Z-detector shots to outdir/<base>.dets.b8 and .obs.01, record them (SPEC 6.1 to 6.6)."""
    base = shot_base(d, rounds, p, seed)
    if shots < 1:
        raise ValueError("shots must be at least 1")
    out = pathlib.Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    circuit = build_circuit(d, rounds, p)
    stim_path = out / f"d{d}_r{rounds}_p{_pppp(p):04d}.stim"
    stim_path.write_text(str(circuit) + "\n")
    nz = (d * d - 1) // 2
    cols = z_columns(d, rounds)
    dets_path, obs_path = out / f"{base}.dets.b8", out / f"{base}.obs.01"
    sampler = circuit.compile_detector_sampler(seed=seed)
    try:
        _sample_to_files(sampler, shots, rounds, nz, cols, dets_path, obs_path)
    except RuntimeError:
        dets_path.unlink(missing_ok=True)
        obs_path.unlink(missing_ok=True)
        raise
    nzdet = len(cols)
    record = {
        "d": d, "rounds": rounds, "mode": "cc" if rounds == 1 else "phen", "p": p,
        "pppp": _pppp(p), "seed": seed, "shots": shots, "nzdet": nzdet,
        "nbytes": (nzdet + 7) // 8, "chunk": CHUNK,
        "dets_sha256": _sha256(dets_path), "obs_sha256": _sha256(obs_path),
        "stim_sha256": _sha256(stim_path), "stim_version": stim.__version__,
        "numpy_version": numpy.__version__, "created_pst": _now_pst(),
    }
    man_path = out / "manifest.json"
    manifest = json.loads(man_path.read_text()) if man_path.exists() else {}
    manifest[base] = record
    tmp = man_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    tmp.replace(man_path)
    return str(out / base)


def read_b8(path: str, nbits: int) -> numpy.ndarray:
    """Read a Z-detector .dets.b8 file to a bool array (shots, nbits) (SPEC 6.2)."""
    nbytes = (nbits + 7) // 8
    raw = numpy.fromfile(path, dtype=numpy.uint8)
    if raw.size % nbytes:
        raise ValueError(f"{path}: bad .dets.b8 size {raw.size} for NBYTES {nbytes}")
    rows = raw.reshape(-1, nbytes)
    return numpy.unpackbits(rows, axis=1, count=nbits, bitorder="little").astype(bool)


def read_obs01(path: str) -> numpy.ndarray:
    """Read a one-observable .obs.01 file to uint8 (shots,) (SPEC 6.5)."""
    raw = numpy.fromfile(path, dtype=numpy.uint8)
    if raw.size % 2 or not numpy.all(raw[1::2] == ord("\n")):
        raise ValueError(f"{path}: not a one-observable 01 file")
    bits = raw[0::2] - ord("0")
    if bits.size and bits.max() > 1:
        raise ValueError(f"{path}: not a one-observable 01 file")
    return bits


def manifest_record(base: str, outdir: str = "shots") -> dict:
    """The manifest record of base name base (SPEC 6.6)."""
    manifest = json.loads((pathlib.Path(outdir) / "manifest.json").read_text())
    if base not in manifest:
        raise KeyError(f"no manifest record for {base}")
    return manifest[base]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Write Z-detector shot files (SPEC 6).")
    ap.add_argument("--d", type=int, required=True)
    ap.add_argument("--rounds", type=int, required=True)
    ap.add_argument("--p", type=float, required=True)
    ap.add_argument("--shots", type=int, required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--outdir", default="shots")
    a = ap.parse_args(argv)
    try:
        base = write_shots(a.d, a.rounds, a.p, a.shots, a.seed, outdir=a.outdir)
    except (RuntimeError, ValueError) as exc:
        print(f"gen_shots: {exc}", file=sys.stderr)
        return 1
    nzdet = num_zdet(a.d, a.rounds)
    print(f"WROTE {base} shots={a.shots} nzdet={nzdet} nbytes={(nzdet + 7) // 8}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
