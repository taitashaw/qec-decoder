"""Fixed test points and shot counts from PyMatching pilots."""
import argparse
import json
import math
import pathlib
import shutil
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import baseline  # noqa: E402
import gen_shots as g  # noqa: E402

DS = [3, 5, 7, 9, 11]
PS = {
    "cc": [0.01, 0.02, 0.03, 0.05, 0.08, 0.10, 0.12, 0.15],
    "phen": [0.005, 0.010, 0.015, 0.020, 0.025, 0.030, 0.040],
}
CAP = {"cc": 2_000_000, "phen": 10_000_000}
SEED_MAIN = 101
SEED_PILOT = 102
PILOT_SHOTS = 100_000
TARGET_ERRORS = 400
HEADLINE = {
    "cc": {"below": [0.02, 0.03], "above": [0.12, 0.15]},
    "phen": {"below": [0.010], "above": [0.040]},
}


def shots_for(k_pilot: int, n_pilot: int, cap: int) -> int:
    """N = clamp(ceil(400 / P / 1e5) * 1e5, 1e5, cap); a pilot with 0 errors gives cap."""
    if k_pilot <= 0:
        return cap
    n = math.ceil(TARGET_ERRORS * n_pilot / k_pilot / 100_000) * 100_000
    return min(max(n, 100_000), cap)


def make_points(modes: list[str], outdir: str = "shots") -> list[dict]:
    """Run one PyMatching pilot per point, write outdir/points.json, return the records."""
    out = pathlib.Path(outdir)
    pilot_dir = out / "pilot"
    points = []
    for mode in modes:
        if mode not in PS:
            raise ValueError(f"mode must be cc or phen, got {mode!r}")
        for d in DS:
            rounds = 1 if mode == "cc" else d
            for p in PS[mode]:
                pbase = pathlib.Path(g.write_shots(d, rounds, p, PILOT_SHOTS, SEED_PILOT,
                                                   str(pilot_dir))).name
                n, k = baseline.run_baseline(pbase, str(pilot_dir / pbase), str(pilot_dir))
                points.append({
                    "mode": mode, "d": d, "rounds": rounds, "p": p, "seed": SEED_MAIN,
                    "shots": shots_for(k, n, CAP[mode]), "pilot_shots": n, "pilot_errors": k,
                    "base": g.shot_base(d, rounds, p, SEED_MAIN),
                })
    shutil.rmtree(pilot_dir, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)
    (out / "points.json").write_text(json.dumps(points, indent=2) + "\n")
    return points


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--modes", default="cc,phen", help="comma list of cc, phen")
    ap.add_argument("--outdir", default="shots")
    args = ap.parse_args(argv)
    pts = make_points([m for m in args.modes.split(",") if m], args.outdir)
    for x in pts:
        print(f"POINT {x['base']} shots={x['shots']} pilot={x['pilot_errors']}/{x['pilot_shots']}")
    print(f"POINTS {len(pts)} total_shots={sum(x['shots'] for x in pts)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
