"""Threshold plot, below-threshold report and curve crossings from build/results/ler.csv."""
import argparse
import csv
import hashlib
import json
import math
import pathlib
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ler  # noqa: E402
from plan_points import HEADLINE  # noqa: E402,F401  (module attribute, tests may patch it)

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODES = ("cc", "phen")
HWS = ("board", "verilator", "model")
PM = "pymatching"
HW_LABEL = {"board": "ZCU104 UF (board)", "verilator": "UF RTL sim", "model": "UF Python model"}
TITLE = {
    "cc": "Rotated surface code, Z memory, code capacity (bit flip), 1 round",
    "phen": "Rotated surface code, Z memory, phenomenological (bit flip + measurement flip), d rounds",
}
COLOURS = {3: "#1f77b4", 5: "#ff7f0e", 7: "#2ca02c", 9: "#d62728", 11: "#9467bd", 13: "#8c564b"}
P_TOL = 1e-12
GUARD_MSG = "docs/ plots need hw=board; write model or rtl plots under build/plots/"


def _check(mode: str, hw: str | None = None) -> None:
    if mode not in MODES:
        raise ValueError(f"mode must be cc or phen, got {mode!r}")
    if hw is not None and hw not in HWS:
        raise ValueError(f"hw must be board, verilator or model, got {hw!r}")


def load_rows(path: str) -> list[dict]:
    """Rows of ler.csv as dicts of strings."""
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def series(rows, mode: str, decoder: str) -> dict[int, list[tuple[float, int, int, float, float]]]:
    """Per d, sorted by p: (p, errors, shots, wilson_lo, wilson_hi). Wilson from ler.wilson."""
    out: dict[int, list] = {}
    for r in rows:
        if r["mode"] != mode or r["decoder"] != decoder:
            continue
        d, p, k, n = int(r["d"]), float(r["p"]), int(r["errors"]), int(r["shots"])
        lst = out.setdefault(d, [])
        if any(abs(t[0] - p) <= P_TOL for t in lst):
            raise ValueError(f"duplicate row mode={mode} decoder={decoder} d={d} p={p}")
        lo, hi = ler.wilson(k, n)
        lst.append((p, k, n, lo, hi))
    for d in out:
        out[d].sort(key=lambda t: t[0])
    return dict(sorted(out.items()))


def _at(s: dict, d: int, p: float):
    """The tuple of series s at (d, p), or None."""
    for t in s.get(d, []):
        if abs(t[0] - p) <= P_TOL:
            return t
    return None


def _under_docs(path: str) -> bool:
    return "docs" in pathlib.Path(path).resolve().parent.parts


def _lambda(s: dict, lambda_p: float) -> dict:
    ds = [d for d in s if (t := _at(s, d, lambda_p)) is not None and t[1] >= 100]
    fit = None
    if len(ds) >= 2:
        fit = ler.lambda_fit(ds, [_at(s, d, lambda_p)[1] / _at(s, d, lambda_p)[2] for d in ds])
    pair = None
    a, b = _at(s, 3, lambda_p), _at(s, 5, lambda_p)
    if a is not None and b is not None and a[1] > 0 and b[1] > 0:
        pair = list(ler.lambda_pair(a[1], a[2], b[1], b[2]))
    return {"p": lambda_p, "fit": fit, "fit_ds": ds, "pair_d3_d5": pair}


def _uniq(rows, mode: str, decoders, key: str) -> list[str]:
    return sorted({r.get(key, "") for r in rows if r["mode"] == mode and r["decoder"] in decoders})


def source_label(rows, mode: str, hw: str) -> str:
    """Footer <source>: the distinct directories of the hw rows' source paths (one per row in ler.csv)."""
    dirs = set()
    for src in _uniq(rows, mode, (hw,), "source"):
        parent = str(pathlib.PurePosixPath(src).parent)
        dirs.add(src if parent == "." else parent + "/")
    return ", ".join(sorted(dirs))


def _draw(ax, pts, colour, marker, linestyle, filled, label):
    nz = [t for t in pts if t[1] > 0]
    zero = [t for t in pts if t[1] == 0]
    face = colour if filled else "none"
    if nz:
        x = [t[0] for t in nz]
        y = [t[1] / t[2] for t in nz]
        err = [[yy - t[3] for yy, t in zip(y, nz)], [t[4] - yy for yy, t in zip(y, nz)]]
        ax.errorbar(x, y, yerr=err, color=colour, linestyle=linestyle, marker=marker,
                    markerfacecolor=face, markeredgecolor=colour, capsize=2, label=label)
        label = None
    if zero:
        ax.plot([t[0] for t in zero], [t[4] for t in zero], linestyle="none", marker="v",
                color=colour, markerfacecolor=face, markeredgecolor=colour, label=label)


def plot(rows, mode: str, hw: str, out_png: str, lambda_p: float) -> dict:
    """Write out_png (200 dpi) and out_png + '.json'; return the sidecar dict."""
    _check(mode, hw)
    if _under_docs(out_png) and hw != "board":
        raise ValueError(GUARD_MSG)
    s_hw = series(rows, mode, hw)
    s_pm = series(rows, mode, PM)
    if not s_hw:
        raise ValueError(f"no rows for mode={mode} decoder={hw}")
    lam = _lambda(s_hw, lambda_p)

    fig, ax = plt.subplots(figsize=(8, 6))
    ds = sorted(set(s_hw) | set(s_pm))
    for d in ds:
        c = COLOURS.get(d, "#7f7f7f")
        if d in s_hw:
            _draw(ax, s_hw[d], c, "o", "-", True, f"d={d} {HW_LABEL[hw]}")
        if d in s_pm:
            _draw(ax, s_pm[d], c, "s", "--", False, f"d={d} PyMatching (MWPM)")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("physical error rate p", fontsize=11)
    ax.set_ylabel("logical error rate per shot", fontsize=11)
    ax.tick_params(labelsize=10)
    ax.set_title(TITLE[mode], fontsize=10)
    ax.grid(True, which="both", alpha=0.3)
    # Short legend that stays readable when the PNG is shown at half width:
    # one colour per distance, then one entry per line style.
    handles = [Line2D([], [], color=COLOURS.get(d, "#7f7f7f"), lw=3, label=f"d = {d}") for d in ds]
    handles.append(Line2D([], [], color="0.3", ls="-", marker="o", label=f"solid: {HW_LABEL[hw]}"))
    handles.append(Line2D([], [], color="0.3", ls="--", marker="s", markerfacecolor="none",
                          label="dashed: PyMatching (MWPM)"))
    ax.legend(handles=handles, fontsize=10, loc="lower right", framealpha=0.9)

    fit_txt = "n/a" if lam["fit"] is None else f"{lam['fit']:.2f}"
    pair = lam["pair_d3_d5"]
    pair_txt = "n/a" if pair is None else f"{pair[0]:.2f} [{pair[1]:.2f}, {pair[2]:.2f}]"
    box = (f"Lambda(p={lambda_p}) = {fit_txt} (fit, d={','.join(str(d) for d in lam['fit_ds'])}); "
           f"d3/d5 = {pair_txt}")
    ax.text(0.02, 0.98, box, transform=ax.transAxes, va="top", ha="left", fontsize=9,
            bbox={"facecolor": "white", "edgecolor": "0.5", "alpha": 0.9})

    decs = (hw, PM)
    shots = [t[2] for s in (s_hw, s_pm) for pts in s.values() for t in pts]
    stim_v = "/".join(_uniq(rows, mode, decs, "stim"))
    sources = source_label(rows, mode, hw)
    seeds = ", ".join(_uniq(rows, mode, decs, "seed"))
    footer = (f"Noise simulated with Stim {stim_v}. No qubits. Decoder outputs read back from "
              f"{sources}. Shots per point: {min(shots)} to {max(shots)}. Seeds {seeds}.")
    fig.text(0.5, 0.01, footer, ha="center", va="bottom", fontsize=6.5, wrap=True)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    out = pathlib.Path(out_png)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200)
    plt.close(fig)

    def js(s):
        return {str(d): [list(t) for t in pts] for d, pts in s.items()}

    side = {
        "mode": mode,
        "hw": hw,
        "series_hw": js(s_hw),
        "series_pm": js(s_pm),
        "lambda": lam,
        "versions": {k: "/".join(_uniq(rows, mode, decs, k)) for k in ("stim", "pymatching", "sinter")},
        "sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
    }
    pathlib.Path(str(out) + ".json").write_text(json.dumps(side, indent=2) + "\n")
    return side


def _yn(b: bool) -> str:
    return "yes" if b else "no"


def report(rows, mode: str, hw: str) -> list[str]:
    """BELOW / ABOVE / RATIO_UF_OVER_MWPM lines, then VERDICT below-threshold SHOWN|NOT SHOWN."""
    _check(mode, hw)
    s_hw = series(rows, mode, hw)
    s_pm = series(rows, mode, PM)
    head = HEADLINE[mode]
    lines, ok, seen = [], True, 0
    for p in head["below"]:
        pts = [(d, t) for d in sorted(s_hw) if (t := _at(s_hw, d, p)) is not None]
        lers = [t[1] / t[2] for _, t in pts]
        falling = len(lers) >= 2 and all(b < a for a, b in zip(lers, lers[1:]))
        by_d = dict(pts)
        sep = all(d in by_d for d in (3, 5, 7)) and all(
            by_d[d2][4] < by_d[d1][3] for d1, d2 in ((3, 5), (5, 7)))
        ok = ok and falling and sep
        seen += 1 if pts else 0
        lines.append(f"BELOW p={p} {hw} ler={','.join(f'{x:.3e}' for x in lers)} "
                     f"strictly_falling={_yn(falling)} separated_3_5_7={_yn(sep)}")
    for p in head["above"]:
        lers = [t[1] / t[2] for d in sorted(s_hw) if (t := _at(s_hw, d, p)) is not None]
        rising = len(lers) >= 2 and all(b > a for a, b in zip(lers, lers[1:]))
        ok = ok and rising
        lines.append(f"ABOVE p={p} {hw} rising={_yn(rising)}")
    for p in list(head["below"]) + list(head["above"]):
        for d in sorted(s_hw):
            a, b = _at(s_hw, d, p), _at(s_pm, d, p)
            if a is None or b is None:
                continue
            x = (a[1] / a[2]) / (b[1] / b[2]) if b[1] > 0 else math.inf
            lines.append(f"RATIO_UF_OVER_MWPM p={p} d={d} {x:.3f}")
    ok = ok and seen > 0
    lines.append(f"VERDICT below-threshold {'SHOWN' if ok else 'NOT SHOWN'}")
    return lines


def crossing(rows, mode: str, hw: str) -> list[str]:
    """For (3, 5) and (5, 7): p where the ln(ler) curves cross, linear in ln(p)."""
    _check(mode, hw)
    s = series(rows, mode, hw)
    out = []
    for da, db in ((3, 5), (5, 7)):
        tag = f"CROSS d{da}-d{db}"
        ps = [t[0] for t in s.get(da, []) if t[1] > 0]
        pts = []
        for p in ps:
            a, b = _at(s, da, p), _at(s, db, p)
            if b is not None and b[1] > 0:
                pts.append((math.log(p), math.log(a[1] / a[2]) - math.log(b[1] / b[2])))
        hit = None
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if y0 == 0:
                hit = x0
                break
            if (y0 > 0) != (y1 > 0) or y1 == 0:
                hit = x0 + (x1 - x0) * y0 / (y0 - y1)
                break
        out.append(f"{tag} none" if hit is None else f"{tag} p={math.exp(hit):.4f}")
    return out


def report_path(mode: str, hw: str) -> pathlib.Path:
    if hw == "board":
        return ROOT / "build" / "evidence" / f"threshold_report_{mode}.txt"
    return ROOT / "build" / "plots" / f"threshold_report_{mode}_{hw}.txt"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv", required=True)
    ap.add_argument("--mode", required=True, choices=MODES)
    ap.add_argument("--hw", required=True, choices=HWS)
    ap.add_argument("--out", required=True)
    ap.add_argument("--lambda-p", type=float, required=True)
    a = ap.parse_args(argv)
    rows = load_rows(a.csv)
    side = plot(rows, a.mode, a.hw, a.out, a.lambda_p)
    lines = crossing(rows, a.mode, a.hw) + report(rows, a.mode, a.hw)
    rp = report_path(a.mode, a.hw)
    rp.parent.mkdir(parents=True, exist_ok=True)
    rp.write_text("\n".join(lines) + "\n")
    if a.hw == "board":
        sha = ROOT / "build" / "evidence" / "threshold_board.sha256"
        prev = sha.read_text().splitlines() if sha.exists() else []
        name = pathlib.Path(a.out).name
        keep = [x for x in prev if not x.endswith("  " + name)]
        sha.write_text("\n".join(keep + [f"{side['sha256']}  {name}"]) + "\n")
    for x in lines:
        print(x)
    print(f"WROTE {a.out} {a.out}.json {rp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
