#!/usr/bin/env bash
# run_funcsim.sh compile <D> <MODE>
#     compile build/ooc/d<D>_r<R>/qec_top_funcsim.v (R = 1 for MODE cc, R = D for MODE phen),
#     glbl.v and tb_funcsim.sv into snapshot tb_funcsim_snap in sim/xsim/work_d<D>_<MODE>/
# run_funcsim.sh run <D> <MODE> <shots.b8> <ndet> <out_prefix> [nshots]
#     run the shots on that snapshot; ndet is NZDET (4 for d = 3, MODE cc).
#     Writes <out_prefix>.res.bin, .pred.01, .corr.01, .json (SPEC 6.4) and .xsim.log.
#     After xsim, finalize_json adds invariant_fail (model/invariant.py over the d<D>_r<R>
#     graph), dets_file, dets_sha256, res_sha256 and time_pst to the testbench's JSON.
# Every Vivado tool runs in an 8G memory-capped scope. VIVADO overrides the Vivado path.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"
VIVADO="${VIVADO:-/tools/Xilinx/2025.2/Vivado/bin/vivado}"
bin="$(dirname "$VIVADO")"
glbl="$(dirname "$bin")/data/verilog/src/glbl.v"
cap() { systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0 "$@" < /dev/null; }
# finalize_json <D> <R> <shots.b8> <prefix>: complete <prefix>.json in SPEC 6.4 key order.
# Prints INVARIANT shots=<n> fail=<k> and up to 20 fail lines; exit 1 when k > 0.
finalize_json() {
  python3 - "$root" "$@" <<'PY'
import datetime, hashlib, json, os, sys
root, d, rounds, shots, prefix = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5]
sys.path.insert(0, os.path.join(root, "model"))
from graph_edges import edges, num_zdet
from invariant import check_shot, read_01, read_b8
ndet, e = num_zdet(d, rounds), edges(d, rounds)
with open(prefix + ".json", encoding="ascii") as f:
    j = json.load(f)
if (j["d"], j["rounds"], j["num_det"], j["num_edges"]) != (d, rounds, ndet, len(e)):
    sys.exit(f"finalize_json: {prefix}.json build does not match graph d{d}_r{rounds}")
dets = read_b8(shots, ndet)[: j["shots"]]
corrs, preds = read_01(prefix + ".corr.01", len(e)), read_01(prefix + ".pred.01", 1)
if not len(dets) == len(corrs) == len(preds) == j["shots"]:
    sys.exit(f"finalize_json: shot counts differ: dets {len(dets)} corr {len(corrs)} pred {len(preds)}")
fails = []
for i, (dv, c, p) in enumerate(zip(dets, corrs, preds)):
    why = check_shot(dv, c, p[0], e, ndet)
    if why is not None:
        fails.append(f"shot {i}: {why}")
def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()
now = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=8)
j.update(invariant_fail=len(fails), dets_file=shots, dets_sha256=sha(shots),
         res_sha256=sha(prefix + ".res.bin"), time_pst=now.strftime("%Y-%m-%d %H:%M PST"))
order = ["tool", "source", "d", "rounds", "num_det", "num_edges", "shots", "id", "clk_mhz",
         "cycles", "cycles_max", "cycles_mean", "invariant_fail", "len_err", "overflow",
         "dets_file", "dets_sha256", "res_sha256", "time_pst"]
with open(prefix + ".json", "w", encoding="ascii") as f:
    f.write(json.dumps({k: j[k] for k in order}) + "\n")
print(f"INVARIANT shots={len(dets)} fail={len(fails)}")
for ln in fails[:20]:
    print(ln)
sys.exit(1 if fails else 0)
PY
}
usage() {
  echo "usage: $0 compile <D> <MODE> | run <D> <MODE> <shots.b8> <ndet> <out_prefix> [nshots]" >&2
  exit 1
}

cmd="${1:-}"
[ $# -ge 3 ] || usage
D="$2"; MODE="$3"
[[ "$D" =~ ^[0-9]+$ ]] && [ "$D" -ge 3 ] && [ $((D % 2)) -eq 1 ] || { echo "D must be odd and >= 3" >&2; exit 1; }
case "$MODE" in
  cc)   R=1 ;;
  phen) R="$D" ;;
  *)    echo "MODE must be cc or phen" >&2; exit 1 ;;
esac
work="$here/work_d${D}_${MODE}"

case "$cmd" in
  compile)
    [ $# -eq 3 ] || usage
    net="$root/build/ooc/d${D}_r${R}/qec_top_funcsim.v"
    [ -f "$net" ] || { echo "missing $net" >&2; exit 1; }
    mkdir -p "$work"
    cd "$work"
    cap "$bin/xvlog" --nolog --sv "$here/tb_funcsim.sv" > xvlog_tb.log 2>&1
    cap "$bin/xvlog" --nolog "$net" "$glbl" > xvlog_net.log 2>&1
    cap "$bin/xelab" --nolog -L unisims_ver -L unimacro_ver -L secureip -timescale 1ns/1ps \
        -s tb_funcsim_snap tb_funcsim glbl > xelab.log 2>&1
    echo "compiled"
    ;;
  run)
    [ $# -eq 6 ] || [ $# -eq 7 ] || usage
    shots="$(realpath -m "$4")"; ndet="$5"; prefix="$(realpath -m "$6")"
    [ -f "$shots" ] || { echo "missing $shots" >&2; exit 1; }
    [ -d "$work" ] || { echo "missing $work: run compile $D $MODE first" >&2; exit 1; }
    mkdir -p "$(dirname "$prefix")"
    args=(-testplusarg "SHOTS=$shots" -testplusarg "NDET=$ndet" -testplusarg "PREFIX=$prefix")
    [ $# -eq 7 ] && args+=(-testplusarg "NSHOTS=$7")
    cd "$work"
    log="$prefix.xsim.log"
    rm -f "$prefix.res.bin" "$prefix.pred.01" "$prefix.corr.01" "$prefix.json"
    cap "$bin/xsim" tb_funcsim_snap --nolog -R "${args[@]}" 2>&1 | tee "$log"
    # The testbench writes the JSON before its LEN_ERR / OVERFLOW $fatal, so finish it first.
    inv_ok=1
    if [ -f "$prefix.json" ]; then
      finalize_json "$D" "$R" "$shots" "$prefix" | tee -a "$log" || inv_ok=0
    fi
    # xsim can exit 0 after $fatal, so the log decides.
    if grep -q '^Fatal:\|FATAL_ERROR\|^ERROR:' "$log" || ! grep -q '^SHOTS .* done' "$log"; then
      echo "run_funcsim: simulation failed, see $log" >&2
      exit 1
    fi
    [ "$inv_ok" -eq 1 ] || { echo "run_funcsim: invariant or JSON check failed, see $log" >&2; exit 1; }
    ;;
  *)
    usage
    ;;
esac
