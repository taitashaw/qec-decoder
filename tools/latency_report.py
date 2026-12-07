#!/usr/bin/env python3
"""Latency table and histograms from board JSON files (header CYCLES, register CLK_MHZ)."""
import argparse, json, pathlib, sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "sw"))
import qec_stream as s

HEADER = ("| D | ROUNDS | CLK_MHZ | shots | mean cycles | p99 cycles | p99.9 cycles | max cycles | max ns "
          "| mean cycles per round (batch decode, not streaming) | 1 us round budget cycles |")
MAX_BARS = 200


def _check(path, j):
    """Return a list of cross-check failure texts for one board JSON."""
    cyc = j["cycles"]
    c = j.get("counters")
    if c is None:
        return []
    bad = []
    want = s.hist16(cyc, int(j.get("hist_shift", 0)))
    if list(c.get("HIST", [])) != want:
        bad.append(f"HIST {c.get('HIST')} != {want}")
    if int(c.get("CYCLES_MAX", -1)) != max(cyc):
        bad.append(f"CYCLES_MAX {c.get('CYCLES_MAX')} != {max(cyc)}")
    return bad


def _plot(png, cyc, clk, st):
    v = np.asarray(cyc)
    uniq = np.unique(v)
    if len(uniq) <= MAX_BARS:
        xs, ys, w = uniq, np.array([(v == u).sum() for u in uniq]), 0.8
    else:
        ys, edges = np.histogram(v, bins=MAX_BARS)
        w = edges[1] - edges[0]
        xs = edges[:-1] + w / 2
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.bar(xs, ys, width=w)
    ax.set_yscale("log")
    ax.axvline(st["max"], color="red", label=f"max {st['max']} cycles = {st['max_ns']:.1f} ns")
    ax.set_xlabel(f"decode latency (cycles at {clk:g} MHz)")
    ax.set_ylabel("shots")
    ax.legend()
    fig.tight_layout()
    fig.savefig(png)
    plt.close(fig)


def report(json_paths, out_md, png_dir):
    groups, rc = {}, 0
    for p in json_paths:
        if "iso" in pathlib.Path(p).parts[:-1]:
            continue
        j = json.loads(pathlib.Path(p).read_text())
        bad = _check(p, j)
        for b in bad:
            print(f"LATENCY_CHECK FAIL {p}: {b}")
        rc = rc or (1 if bad else 0)
        g = groups.setdefault((int(j["d"]), int(j["rounds"])), {"clk": j["clk_mhz"], "cyc": []})
        g["cyc"] += [int(c) for c in j["cycles"]]
    lines = [HEADER, "|" + " --- |" * 11]
    total, worst = 0, None
    for (d, r), g in sorted(groups.items()):
        clk, cyc = g["clk"], g["cyc"]
        st = s.latency_stats(cyc, clk)
        lines.append(f"| {d} | {r} | {clk:g} | {st['shots']} | {st['mean']:.2f} | {st['p99']} | {st['p999']} "
                     f"| {st['max']} | {st['max_ns']:.1f} | {st['mean'] / r:.2f} | {clk:g} |")
        _plot(pathlib.Path(png_dir) / f"latency_hist_d{d}_r{r}.png", cyc, clk, st)
        total += st["shots"]
        if worst is None or st["max"] > worst[0]:
            worst = (st["max"], d, r)
    pathlib.Path(out_md).write_text("\n".join(lines) + "\n")
    if worst:
        print(f"LATENCY_REPORT {len(groups)} groups, {total} shots, worst {worst[0]} cycles (d{worst[1]}_r{worst[2]})")
    else:
        print("LATENCY_REPORT 0 groups, 0 shots, worst 0 cycles (none)")
    return rc


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True)
    ap.add_argument("--png-dir", required=True)
    ap.add_argument("json", nargs="+")
    a = ap.parse_args(argv)
    return report(a.json, a.out, a.png_dir)


if __name__ == "__main__":
    sys.exit(main())
