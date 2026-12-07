#!/usr/bin/env python3
"""Decode latency from the RTL simulation rows of ler.csv: table (CSV) and plot (PNG).

For each verilator row of ler.csv, reads the per-shot header CYCLES list from <source>.json
(tb_qec output). When <source>.res.bin is present, its header beats must give the same CYCLES.
The clock of each (d, rounds) is the pl_clk0 line of docs/build_summary_d<d>_r<rounds>.txt, the
clock of the delivered bitstream, so ns = CYCLES * 1000 / clock. CYCLES runs from the edge that
accepts the last input beat of a shot to the first edge where the result header is valid (SPEC
2.4). These are simulation numbers, not hardware measurements.
"""
import argparse
import csv
import json
import pathlib
import re
import struct
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sw"))
import qec_stream as s  # noqa: E402

FIELDS = ["mode", "d", "rounds", "p", "shots", "min", "p50", "mean", "p99", "max", "clk_mhz",
          "mean_ns", "p99_ns", "max_ns", "len_err", "overflow", "source"]
COLOURS = {"cc": "#1f77b4", "phen": "#ff7f0e"}
LABEL = {"cc": "code capacity (1 round)", "phen": "phenomenological (d rounds)"}


def clock_mhz(summary_dir: pathlib.Path, d: int, rounds: int) -> float:
    path = summary_dir / f"build_summary_d{d}_r{rounds}.txt"
    m = re.search(r"^pl_clk0\s+requested\s+([0-9.]+)\s*MHz", path.read_text(), re.M)
    if not m:
        raise ValueError(f"no pl_clk0 line in {path}")
    return float(m.group(1))


def res_cycles(path: pathlib.Path, nedge: int) -> list[int]:
    """CYCLES (header bits 63:32) of every result in a res.bin file."""
    rb = 8 * (1 + (nedge + 63) // 64)
    raw = path.read_bytes()
    if len(raw) % rb:
        raise ValueError(f"{path}: {len(raw)} bytes is not a whole number of {rb}-byte results")
    return [struct.unpack_from("<Q", raw, i)[0] >> 32 for i in range(0, len(raw), rb)]


def table(ler_csv: pathlib.Path, results_root: pathlib.Path, summary_dir: pathlib.Path) -> list[dict]:
    rows = []
    with open(ler_csv) as f:
        for r in csv.DictReader(f):
            if r["decoder"] != "verilator":
                continue
            d, rounds = int(r["d"]), int(r["rounds"])
            base = results_root / r["source"]
            j = json.loads(base.with_name(base.name + ".json").read_text())
            cyc = [int(c) for c in j["cycles"]]
            res = base.with_name(base.name + ".res.bin")
            if res.exists() and res_cycles(res, int(j["num_edges"])) != cyc:
                raise ValueError(f"{res}: header CYCLES differ from {base.name}.json")
            clk = clock_mhz(summary_dir, d, rounds)
            st = s.latency_stats(cyc, clk)
            rows.append({"mode": r["mode"], "d": d, "rounds": rounds, "p": float(r["p"]),
                         "shots": st["shots"], "min": min(cyc), "p50": st["p50"],
                         "mean": round(st["mean"], 3), "p99": st["p99"], "max": st["max"],
                         "clk_mhz": f"{clk:g}", "mean_ns": round(st["mean_ns"], 1),
                         "p99_ns": round(st["p99"] * 1000 / clk, 1), "max_ns": round(st["max_ns"], 1),
                         "len_err": int(j["len_err"]), "overflow": int(j["overflow"]),
                         "source": r["source"]})
    if not rows:
        raise ValueError(f"no verilator rows in {ler_csv}")
    return rows


def plot(rows: list[dict], p: float, png: pathlib.Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.8))
    for mode in ("cc", "phen"):
        pts = sorted((r for r in rows if r["mode"] == mode and abs(r["p"] - p) < 1e-12), key=lambda r: r["d"])
        if not pts:
            continue
        ds = [r["d"] for r in pts]
        c = COLOURS[mode]
        ax.plot(ds, [r["mean_ns"] for r in pts], color=c, lw=2, marker="o", ms=8,
                label=f"{LABEL[mode]}: mean")
        ax.plot(ds, [r["p99_ns"] for r in pts], color=c, lw=2, ls="--", marker="s", ms=8, mfc="white",
                label=f"{LABEL[mode]}: 99th percentile")
        ax.plot(ds, [r["max_ns"] for r in pts], color=c, lw=0, marker="x", ms=8, mew=2,
                label=f"{LABEL[mode]}: largest of {pts[0]['shots']:,} shots")
        last = pts[-1]
        ax.annotate(f"{last['mean_ns']:.0f} ns mean", (last["d"], last["mean_ns"]), xytext=(8, -4),
                    textcoords="offset points", fontsize=9, color="#1f2328")
    ax.set_xticks([3, 5, 7, 9, 11])
    ax.set_xlim(2.5, 12.6)
    ax.set_ylim(bottom=0)
    ax.set_xlabel("code distance d")
    ax.set_ylabel("decode latency per shot (ns)")
    ax.set_title(f"Decode latency in RTL simulation (Verilator), p = {p:g}")
    ax.grid(True, color="#e5e5e5", lw=0.8)
    ax.set_axisbelow(True)
    ax.legend(fontsize=8, loc="upper left", frameon=False)
    fig.text(0.5, 0.01, "Header CYCLES (last input beat accepted to result header valid) at the clock of each "
             "delivered bitstream: 150 MHz, 125 MHz for d7_r7 and d9_r9, 100 MHz for d11_r11. "
             "Not measured on hardware.", ha="center", fontsize=6.5, color="#59636e", wrap=True)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(png, dpi=150)
    plt.close(fig)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--csv", default=str(ROOT / "build/results/ler.csv"))
    ap.add_argument("--results-root", default=str(ROOT), help="directory the ler.csv source column is relative to")
    ap.add_argument("--summary-dir", default=str(ROOT / "docs"))
    ap.add_argument("--out-csv", required=True)
    ap.add_argument("--png")
    ap.add_argument("--plot-p", type=float, default=0.01)
    a = ap.parse_args(argv)
    try:
        rows = table(pathlib.Path(a.csv), pathlib.Path(a.results_root), pathlib.Path(a.summary_dir))
    except (OSError, ValueError, KeyError) as e:
        print(f"latency_sim: {e}", file=sys.stderr)
        return 1
    with open(a.out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    if a.png:
        plot(rows, a.plot_p, pathlib.Path(a.png))
    worst = max(rows, key=lambda r: r["max_ns"])
    print(f"LATENCY_SIM {len(rows)} points, {sum(r['shots'] for r in rows)} shots, "
          f"len_err {sum(r['len_err'] for r in rows)}, overflow {sum(r['overflow'] for r in rows)}, "
          f"largest {worst['max']} cycles = {worst['max_ns']} ns ({worst['mode']} d{worst['d']}_r{worst['rounds']} "
          f"p={worst['p']:g})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
