#!/usr/bin/env python3
"""Build one directory per bitstream that is copied to the board as is."""
import argparse, hashlib, json, pathlib, re, shutil, sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SW_REQUIRED = ("qec_host.py", "qec_stream.py", "qec_regs.py")
SW_OPTIONAL = ("board_smoke.py",)
TAG = re.compile(r"^d(\d+)_r(\d+)(?:_|\.|$)")
HEAD = """#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
PY=${PYNQ_PYTHON:-python3}
mkdir -p out out/iso
"""
TAIL = """echo "RUN_BOARD DONE $(TZ=Etc/GMT+8 date '+%Y-%m-%d %H:%M:%S') PST"
"""


class BundleError(Exception):
    pass


def _tag(name):
    m = TAG.match(pathlib.Path(name).name)
    return (int(m.group(1)), int(m.group(2))) if m else None


def _line(base, d, r, iso, no_corr):
    out = f"out/iso/{base}" if iso else f"out/{base}"
    s = (f"$PY sw/qec_host.py --bit overlay/qec_zcu104.bit --dets shots/{base}.dets.b8 "
         f"--graph graphs/d{d}_r{r}.edges --out {out}")
    if iso:
        s += " --batch 1 --max-shots 1000"
    if no_corr:
        s += " --no-corr"
    return s


def make_bundle(overlay, graph, shots, iso, out, no_corr=()):
    ov, o = pathlib.Path(overlay), pathlib.Path(out)
    info = json.loads((ov / "overlay.json").read_text())
    d, r = int(info["d"]), int(info["rounds"])
    gt = _tag(graph)
    if gt != (d, r):
        got = f"d{gt[0]}_r{gt[1]}" if gt else pathlib.Path(graph).name
        raise BundleError(f"graph {got} is not d{d}_r{r}")
    for f in list(shots) + list(iso):
        if _tag(f) != (d, r):
            raise BundleError(f"{f} is not d{d}_r{r}")
    sw = ROOT / "sw"
    for n in SW_REQUIRED:
        if not (sw / n).is_file():
            raise BundleError(f"{sw / n} is missing")
    rs = lambda f: pathlib.Path(f).resolve()
    nc = {rs(f) for f in no_corr}
    known = {rs(f) for f in list(shots) + list(iso)}
    for f in no_corr:
        if rs(f) not in known:
            raise BundleError(f"--no-corr-for {f} is not in --shots or --iso")
    ro = o.resolve()
    for f in [ov, graph] + list(shots) + list(iso):
        rf = rs(f)
        if rf == ro or ro in rf.parents or rf in ro.parents:
            raise BundleError(f"--out {out} overlaps input {f}")
    if o.exists():
        if not o.is_dir():
            raise BundleError(f"--out {out} exists and is not a directory")
        if any(o.iterdir()) and not (o / "MANIFEST.sha256").is_file():
            raise BundleError(f"--out {out} is not empty and has no MANIFEST.sha256; refusing to delete it")
        shutil.rmtree(o)
    for sub in ("overlay", "sw", "graphs", "shots"):
        (o / sub).mkdir(parents=True)
    for p in sorted(ov.iterdir()):
        if p.is_file():
            shutil.copy2(p, o / "overlay" / p.name)
    for n in SW_REQUIRED + SW_OPTIONAL:
        if (sw / n).is_file():
            shutil.copy2(sw / n, o / "sw" / n)
    shutil.copy2(graph, o / "graphs" / pathlib.Path(graph).name)
    lines = []
    for f in shots:
        shutil.copy2(f, o / "shots" / pathlib.Path(f).name)
        base = pathlib.Path(f).name.removesuffix(".dets.b8")
        lines.append(_line(base, d, r, False, rs(f) in nc))
    for f in iso:
        shutil.copy2(f, o / "shots" / pathlib.Path(f).name)
        base = pathlib.Path(f).name.removesuffix(".dets.b8")
        lines.append(_line(base, d, r, True, rs(f) in nc))
    run = o / "run_board.sh"
    run.write_text(HEAD + "\n".join(lines) + ("\n" if lines else "") + TAIL)
    run.chmod(0o755)
    entries = []
    for p in sorted(x for x in o.rglob("*") if x.is_file()):
        rel = p.relative_to(o).as_posix()
        entries.append((rel, hashlib.sha256(p.read_bytes()).hexdigest()))
    (o / "MANIFEST.sha256").write_text("".join(f"{h}  {rel}\n" for rel, h in sorted(entries)))


def main(argv):
    ap = argparse.ArgumentParser(prog="make_board_bundle")
    ap.add_argument("--overlay", required=True)
    ap.add_argument("--graph", required=True)
    ap.add_argument("--shots", nargs="+", required=True)
    ap.add_argument("--iso", nargs="*", default=[])
    ap.add_argument("--no-corr-for", nargs="*", default=[])
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv[1:])
    try:
        make_bundle(a.overlay, a.graph, a.shots, a.iso, a.out, a.no_corr_for)
    except (BundleError, OSError, KeyError, ValueError) as e:
        print(f"make_board_bundle: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
