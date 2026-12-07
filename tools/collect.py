"""The plain loop over all decoders on the same shots (SPEC 6.4).

For every point of shots/points.json: make the shot file if it is missing (else check its
sha256 against shots/manifest.json), run PyMatching, the Python model and the Verilator testbench
on it, read the board result files when they exist, and write one build/results/ler.csv row per
(point, decoder). The RTL and board rows also count the shots whose 32-bit result header differs
from the model's (the bit-exact gate, SPEC 0.8).

Outputs per decoder go to <results_dir>/<decoder>/<base>.*. A finished output carries
<prefix>.stamp.json (dets sha256, shot count, sha256 of the decoder's code); a later run with the
same stamp and the same file sizes reuses it instead of decoding again. Delete the prefix files to
force a new decode.

--jobs N runs the decodes in N parallel processes. A point above CHUNK_ABOVE shots splits into
model runs of CHUNK shots each, concatenated back in shot order (CHUNK is a multiple of 256, so the
header SEQ field continues across chunks). Results do not depend on N.

CLI: .venv/bin/python tools/collect.py --points shots/points.json
         --decoders pymatching,model,verilator,board [--modes cc,phen] [--jobs N]
         [--shots-dir shots] [--results-dir build/results]
Prints one ROW line per row, then PAIRED model-vs-verilator and PAIRED model-vs-board totals.
Exit 1 when either total is above 0. Never starts a board run: board rows need
<results_dir>/board/<base>.hdr.u64 (or .res.bin) from the board host.
"""
import argparse
import concurrent.futures
import csv
import hashlib
import importlib.metadata
import json
import os
import pathlib
import subprocess
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "model"))
import gen_shots as g  # noqa: E402
import graph_edges  # noqa: E402
import ler  # noqa: E402

DECODERS = ["pymatching", "model", "verilator", "board"]
MODES = ["cc", "phen"]  # mode values
GATE_DECODERS = ["verilator", "board"]  # rows that carry paired_mismatch_vs_model
RTL_SHOTS = 10_000      # the Verilator run decodes the first 10,000 shots of every point
CHUNK = g.CHUNK         # 65,536 shots per model chunk
CHUNK_ABOVE = 200_000   # points above this many shots are split into chunks
SHOTS_DIR = "shots"
COUNTER_MAX = 0xFFFF_FFFF  # SPEC 0.1: model counters are 32 bits and saturate
CSV_HEADER = ("mode,d,rounds,p,seed,decoder,shots,errors,len_errs,overflows,ler,wilson_lo,"
              "wilson_hi,eps_round,paired_mismatch_vs_model,stim,pymatching,sinter,git_rev,source")
HDR_MASK = np.uint64(0xFFFF_FFFF)  # compares use header bits 31:0 (SPEC 0.8)

CODE_FILES = {
    "pymatching": ["tools/baseline.py", "tools/gen_shots.py"],
    "model": ["model/qec_model.py", "model/graph_edges.py", "tools/gen_shots.py"],
    "verilator": ["sim/tb_qec.cpp", "sim/run_shot.sh", "sim/Makefile", "rtl"],
}


def _code_id(decoder: str) -> str:
    """sha256 over the source files a decoder's output depends on."""
    h = hashlib.sha256()
    for name in CODE_FILES[decoder]:
        p = ROOT / name
        files = sorted(x for x in p.rglob("*") if x.is_file()) if p.is_dir() else [p]
        for f in files:
            h.update(str(f.relative_to(ROOT)).encode() + b"\0" + f.read_bytes())
    if decoder == "pymatching":
        h.update(importlib.metadata.version("pymatching").encode())
    return h.hexdigest()


def _versions() -> dict[str, str]:
    return {k: importlib.metadata.version(k) for k in ("stim", "pymatching", "sinter")}


def _git_rev() -> str:
    r = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short=12", "HEAD"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return r.stdout.strip() if r.returncode == 0 else ""


def _res_beats(d: int, rounds: int) -> int:
    """RES_BEATS = 1 + ceil_div(NEDGE, 64) (SPEC 2.1)."""
    return 1 + (len(graph_edges.edges(d, rounds)) + 63) // 64


def _run(cmd: list[str], env: dict | None = None) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                       env=None if env is None else {**os.environ, **env}, cwd=str(ROOT))
    if r.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)}: exit {r.returncode}\n{r.stdout[-2000:]}{r.stderr[-2000:]}")


def _stamp_ok(prefix: str, stamp: dict, sizes: dict[str, int]) -> bool:
    try:
        if json.loads(pathlib.Path(prefix + ".stamp.json").read_text()) != stamp:
            return False
        return all(os.path.getsize(prefix + ext) == n for ext, n in sizes.items())
    except (OSError, ValueError):
        return False


def _write_stamp(prefix: str, stamp: dict) -> None:
    pathlib.Path(prefix + ".stamp.json").write_text(json.dumps(stamp, sort_keys=True) + "\n")


def _ensure_shots(pt: dict, shots_dir: str) -> str:
    """Make the point's shot files if missing, else check them. Returns the dets sha256."""
    d, rounds, p, seed, shots = pt["d"], pt["rounds"], pt["p"], pt["seed"], pt["shots"]
    base = g.shot_base(d, rounds, p, seed)
    if base != pt["base"]:
        raise ValueError(f"point base {pt['base']} does not match {base}")
    dets = pathlib.Path(shots_dir) / f"{base}.dets.b8"
    obs = pathlib.Path(shots_dir) / f"{base}.obs.01"
    if not (dets.exists() and obs.exists()):
        g.write_shots(d, rounds, p, shots, seed, outdir=shots_dir)
    try:
        rec = g.manifest_record(base, shots_dir)
    except (KeyError, OSError):
        rec = None
    nbytes = (g.num_zdet(d, rounds) + 7) // 8
    if dets.stat().st_size != shots * nbytes or obs.stat().st_size != 2 * shots:
        raise ValueError(f"{dets}: size does not match {shots} shots of NBYTES {nbytes}")
    if rec is None:
        return g._sha256(dets)
    if rec["shots"] != shots:
        raise ValueError(f"{base}: manifest has {rec['shots']} shots, the point has {shots}")
    for path, key in ((dets, "dets_sha256"), (obs, "obs_sha256")):
        if g._sha256(path) != rec[key]:
            raise ValueError(f"{path}: sha256 does not match shots/manifest.json")
    return rec["dets_sha256"]


def _graph(d: int, rounds: int, results_dir: str) -> str:
    path = pathlib.Path(results_dir) / "graphs" / f"d{d}_r{rounds}.edges"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        graph_edges.write_edges_file(str(path), d, rounds)
    return str(path)


def _headers_from_res(res: str, d: int, rounds: int, hdr: str) -> int:
    """Write <prefix>.hdr.u64 from <prefix>.res.bin (header beat of every shot). Returns shots."""
    bpr = _res_beats(d, rounds)
    size = os.path.getsize(res)
    if size % (8 * bpr):
        raise ValueError(f"{res}: raw length {size} is not a multiple of {8 * bpr}")
    n = size // (8 * bpr)
    beats = np.memmap(res, dtype="<u8", mode="r", shape=(n, bpr)) if n else np.zeros((0, bpr), "<u8")
    beats[:, 0].astype("<u8").tofile(hdr)
    return n


# Work units. Each runs in a pool thread; the decode itself is a child process.

def _unit_pymatching(base: str, prefix: str, shots_dir: str, stamp: dict, n: int) -> None:
    if _stamp_ok(prefix, stamp, {".pred.01": 2 * n}):
        return
    _run([sys.executable, str(ROOT / "tools" / "baseline.py"), "--base", base, "--out", prefix,
          "--outdir", shots_dir])
    _write_stamp(prefix, stamp)


def _model_sizes(n: int, bpr: int) -> dict[str, int]:
    return {".res.bin": 8 * bpr * n, ".hdr.u64": 8 * n, ".pred.01": 2 * n}


def _unit_model(graph: str, dets: str, prefix: str, stamp: dict, n: int, bpr: int,
                start: int | None = None, nbytes: int = 0) -> None:
    """Model CLI on dets (whole file), or on shots start..start+n of it when start is given."""
    if _stamp_ok(prefix, stamp, _model_sizes(n, bpr)):
        return
    src = dets
    if start is not None:
        src = prefix + ".dets.b8"
        with open(dets, "rb") as f:
            f.seek(start * nbytes)
            pathlib.Path(src).write_bytes(f.read(n * nbytes))
    try:
        _run([sys.executable, str(ROOT / "model" / "qec_model.py"), "--graph", graph, "--dets", src,
              "--out", prefix, "--no-corr"])
    finally:
        if start is not None:
            os.unlink(src)
    _write_stamp(prefix, stamp)


def _unit_verilator(d: int, rounds: int, dets: str, prefix: str, stamp: dict, n: int, bpr: int) -> None:
    if _stamp_ok(prefix, stamp, {".res.bin": 8 * bpr * n, ".hdr.u64": 8 * n}):
        return
    _run([str(ROOT / "sim" / "run_shot.sh"), dets, prefix, "--max-shots", str(n)],
         env={"QEC_D": str(d), "QEC_ROUNDS": str(rounds)})
    got = _headers_from_res(prefix + ".res.bin", d, rounds, prefix + ".hdr.u64")
    if got != n:
        raise RuntimeError(f"{prefix}.res.bin: {got} results, expected {n}")
    _write_stamp(prefix, stamp)


def _prebuild_verilator(d: int, rounds: int, results_dir: str) -> None:
    """Build the (d, rounds) testbench once, through run_shot.sh on one empty shot."""
    tmp = pathlib.Path(results_dir) / "verilator" / f"prebuild_d{d}_r{rounds}"
    nbytes = (g.num_zdet(d, rounds) + 7) // 8
    tmp.with_suffix(".dets.b8").write_bytes(bytes(nbytes))
    try:
        _run([str(ROOT / "sim" / "run_shot.sh"), str(tmp.with_suffix(".dets.b8")), str(tmp),
              "--max-shots", "1"], env={"QEC_D": str(d), "QEC_ROUNDS": str(rounds)})
    finally:
        for f in tmp.parent.glob(tmp.name + ".*"):
            f.unlink()


def _merge_model(prefix: str, chunks: list[str], stamp: dict) -> None:
    """Concatenate chunk outputs in shot order, sum the counters, delete the chunk files."""
    for ext in (".res.bin", ".hdr.u64", ".pred.01"):
        with open(prefix + ext, "wb") as out:
            for ch in chunks:
                with open(ch + ext, "rb") as f:
                    while block := f.read(1 << 24):
                        out.write(block)
    total: dict[str, int] = {}
    for ch in chunks:
        for k, v in json.loads(pathlib.Path(ch + ".counters.json").read_text()).items():
            total[k] = min(COUNTER_MAX, total.get(k, 0) + v)
    pathlib.Path(prefix + ".counters.json").write_text(json.dumps(total, indent=2) + "\n")
    _write_stamp(prefix, stamp)
    for ch in chunks:
        for f in pathlib.Path(ch).parent.glob(pathlib.Path(ch).name + ".*"):
            f.unlink()


def _read_hdr(path: str) -> np.ndarray:
    return np.fromfile(path, dtype="<u8")


def _row(pt: dict, decoder: str, prefix: str, bad: np.ndarray, len_errs, overflows, paired,
         versions: dict, rev: str) -> dict:
    n, k = int(bad.size), int(bad.sum())
    rate = k / n
    lo, hi = ler.wilson(k, n)
    vals = [pt["mode"], pt["d"], pt["rounds"], repr(float(pt["p"])), pt["seed"], decoder, n, k,
            len_errs, overflows, repr(rate), repr(lo), repr(hi), repr(ler.per_round(rate, pt["rounds"])),
            paired, versions["stim"], versions["pymatching"], versions["sinter"], rev, prefix]
    return dict(zip(CSV_HEADER.split(","), ("" if v is None else str(v) for v in vals)))


def collect(points: list[dict], decoders: list[str], results_dir: str = "build/results",
            jobs: int = 1) -> list[dict]:
    """Decode every point with every requested decoder; one row per (point, decoder) that has
    results, in points order, then DECODERS order."""
    for dec in decoders:
        if dec not in DECODERS:
            raise ValueError(f"unknown decoder {dec}; known: {','.join(DECODERS)}")
    if CHUNK % 256:
        raise ValueError("CHUNK must be a multiple of 256 so SEQ continues across chunks")
    shots_dir = SHOTS_DIR
    want = [dec for dec in DECODERS if dec in decoders]
    for dec in want:
        pathlib.Path(results_dir, dec).mkdir(parents=True, exist_ok=True)
    code = {dec: _code_id(dec) for dec in want if dec != "board"}

    units, merges, builds = [], [], set()
    for pt in points:
        sha = _ensure_shots(pt, shots_dir)
        d, rounds, n, base = pt["d"], pt["rounds"], pt["shots"], pt["base"]
        dets = str(pathlib.Path(shots_dir) / f"{base}.dets.b8")
        bpr = _res_beats(d, rounds)
        if "pymatching" in want:
            pre = f"{results_dir}/pymatching/{base}"
            st = {"dets_sha256": sha, "shots": n, "code": code["pymatching"]}
            units.append((_unit_pymatching, (base, pre, shots_dir, st, n)))
        if "model" in want:
            pre = f"{results_dir}/model/{base}"
            graph = _graph(d, rounds, results_dir)
            st = {"dets_sha256": sha, "shots": n, "code": code["model"]}
            if _stamp_ok(pre, st, _model_sizes(n, bpr)):
                pass
            elif n > CHUNK_ABOVE:
                nbytes = (g.num_zdet(d, rounds) + 7) // 8
                chunks = []
                for i, start in enumerate(range(0, n, CHUNK)):
                    m = min(CHUNK, n - start)
                    ch = f"{pre}.c{i:04d}"
                    cst = {**st, "shots": m, "start": start}
                    units.append((_unit_model, (graph, dets, ch, cst, m, bpr, start, nbytes)))
                    chunks.append(ch)
                merges.append((pre, chunks, st))
            else:
                units.append((_unit_model, (graph, dets, pre, st, n, bpr)))
        if "verilator" in want:
            pre = f"{results_dir}/verilator/{base}"
            m = min(RTL_SHOTS, n)
            st = {"dets_sha256": sha, "shots": m, "code": code["verilator"]}
            if not _stamp_ok(pre, st, {".res.bin": 8 * bpr * m, ".hdr.u64": 8 * m}):
                builds.add((d, rounds))
            units.append((_unit_verilator, (d, rounds, dets, pre, st, m, bpr)))

    # One Verilator build per (d, rounds) before the pool starts.
    for d, rounds in sorted(builds):
        _prebuild_verilator(d, rounds, results_dir)
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        futs = [pool.submit(fn, *args) for fn, args in units]
        for f in futs:
            f.result()
    for pre, chunks, st in merges:
        _merge_model(pre, chunks, st)

    versions, rev = _versions(), _git_rev()
    rows = []
    for pt in points:
        base, rounds = pt["base"], pt["rounds"]
        obs = g.read_obs01(str(pathlib.Path(shots_dir) / f"{base}.obs.01"))
        model_hdr = None
        for dec in want:
            pre = f"{results_dir}/{dec}/{base}"
            if dec == "pymatching":
                pred = g.read_obs01(pre + ".pred.01")
                rows.append(_row(pt, dec, pre, ler.logical_errors(pred, obs), None, None, None,
                                 versions, rev))
                continue
            if dec == "board" and not os.path.exists(pre + ".hdr.u64"):
                if not os.path.exists(pre + ".res.bin"):
                    print(f"SKIP board {base}: no {pre}.hdr.u64")
                    continue
                _headers_from_res(pre + ".res.bin", pt["d"], rounds, pre + ".hdr.u64")
            h = _read_hdr(pre + ".hdr.u64")
            if h.size == 0 or h.size > obs.size:
                raise ValueError(f"{pre}.hdr.u64: {h.size} results for {obs.size} shots")
            f = ler.header_fields(h)
            bad = ler.logical_errors(f["pred_obs0"], obs[:h.size], f["len_err"], f["overflow"])
            paired = None
            if dec == "model":
                model_hdr = h
            else:
                if model_hdr is None:
                    mpath = f"{results_dir}/model/{base}.hdr.u64"
                    if not os.path.exists(mpath):
                        raise ValueError(f"{dec} {base}: paired compare needs {mpath}")
                    model_hdr = _read_hdr(mpath)
                k = min(h.size, model_hdr.size)
                paired = int(np.count_nonzero((h[:k] ^ model_hdr[:k]) & HDR_MASK))
            rows.append(_row(pt, dec, pre, bad, int(f["len_err"].sum()), int(f["overflow"].sum()),
                             paired, versions, rev))
    return rows


def write_csv(rows: list[dict], path: str) -> None:
    """Full rewrite of the results table, rows in the order given (collect's order)."""
    pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_HEADER.split(","), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="All decoders on the same shots, one ler.csv.")
    ap.add_argument("--points", required=True)
    ap.add_argument("--decoders", required=True, help="comma list of " + ",".join(DECODERS))
    ap.add_argument("--modes", default="cc,phen")
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--shots-dir", default="shots")
    ap.add_argument("--results-dir", default="build/results")
    a = ap.parse_args(argv)
    global SHOTS_DIR
    SHOTS_DIR = a.shots_dir
    modes = a.modes.split(",")
    bad_modes = [m for m in modes if m not in MODES]
    if bad_modes:
        ap.error(f"--modes: unknown {','.join(bad_modes)}; known: {','.join(MODES)}")
    decoders = a.decoders.split(",")
    bad_decs = [d for d in decoders if d not in DECODERS]
    if bad_decs:
        ap.error(f"--decoders: unknown {','.join(bad_decs)}; known: {','.join(DECODERS)}")
    points = [p for p in json.loads(pathlib.Path(a.points).read_text()) if p["mode"] in modes]
    if not points:
        print(f"ERROR: no points in {a.points} for modes {','.join(modes)}; ler.csv not written",
              file=sys.stderr)
        return 2
    # The bit-exact gate must check something. Board rows come only from files, so check them
    # before any decode: a board request with no board file fails now, not after the full run.
    if "board" in decoders:
        bdir = pathlib.Path(a.results_dir) / "board"
        have = [p["base"] for p in points
                if any((bdir / f"{p['base']}{ext}").exists() for ext in (".hdr.u64", ".res.bin"))]
        if not have:
            print(f"ERROR: gate decoder board has no result files in {bdir} for the "
                  f"{len(points)} selected points; nothing decoded, ler.csv not written",
                  file=sys.stderr)
            return 2
    rows = collect(points, decoders, results_dir=a.results_dir, jobs=a.jobs)
    # A requested gate decoder with no row fails.
    empty = [d for d in GATE_DECODERS if d in decoders and not any(r["decoder"] == d for r in rows)]
    if empty:
        print(f"ERROR: gate decoder {','.join(empty)} produced no rows; ler.csv not written",
              file=sys.stderr)
        return 2
    write_csv(rows, str(pathlib.Path(a.results_dir) / "ler.csv"))
    paired = {"verilator": 0, "board": 0}
    for r in rows:
        print(f"ROW {r['mode']} d={r['d']} p={r['p']} {r['decoder']} shots={r['shots']} "
              f"errors={r['errors']} ler={float(r['ler']):.4e} paired={r['paired_mismatch_vs_model']}")
        if r["decoder"] in paired:
            paired[r["decoder"]] += int(r["paired_mismatch_vs_model"])
    print(f"PAIRED model-vs-verilator mismatches={paired['verilator']}")
    print(f"PAIRED model-vs-board mismatches={paired['board']}")
    return 1 if any(paired.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
