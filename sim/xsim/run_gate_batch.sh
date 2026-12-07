#!/usr/bin/env bash
# run_gate_batch.sh <D> <MODE> <NDET> <shots.b8>...
#   Runs every shot file on the routed-netlist snapshot sim/xsim/work_d<D>_<MODE>/xsim.dir
#   (made by run_funcsim.sh compile <D> <MODE>), at most JOBS xsim jobs at once, one snapshot
#   copy per job in jobs_d<D>_<MODE>/<name>. Then makes the Verilator RTL reference of the same
#   shots with sim/run_shot.sh into ref_d<D>_<MODE>/<name>, and compares predictions,
#   corrections and header cycle counts with tools/compare_gate.py. Exits with its exit code.
# MODE cc means ROUNDS = 1, MODE phen means ROUNDS = D. NDET is NZDET (4 for d = 3, MODE cc).
# name = basename without .dets.b8 or .b8.
# Env: JOBS (default 4), NSHOTS (default 1000; a file with fewer shots runs all of its shots,
#      the same count on both sides), VIVADO (default the 2025.2 path).
# Each xsim job runs in a 4G memory-capped scope and starts only when MemAvailable is at least
# 8 GB (its cap plus 4 GB); otherwise it waits in 60 s steps.
set -uo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"
VIVADO="${VIVADO:-/tools/Xilinx/2025.2/Vivado/bin/vivado}"
xsim="$(dirname "$VIVADO")/xsim"
JOBS="${JOBS:-4}"
NSHOTS="${NSHOTS:-1000}"

usage() { echo "usage: $0 <D> <MODE> <NDET> <shots.b8>..." >&2; exit 2; }
[ $# -ge 4 ] || usage
D="$1"; MODE="$2"; NDET="$3"; shift 3
[[ "$D" =~ ^[0-9]+$ ]] && [ "$D" -ge 3 ] && [ $((D % 2)) -eq 1 ] || { echo "D must be odd and >= 3" >&2; exit 2; }
case "$MODE" in
  cc)   ROUNDS=1 ;;
  phen) ROUNDS="$D" ;;
  *)    echo "MODE must be cc or phen" >&2; exit 2 ;;
esac
[[ "$NDET" =~ ^[1-9][0-9]*$ ]] || { echo "NDET must be a positive integer" >&2; exit 2; }
[[ "$JOBS" =~ ^[1-9][0-9]*$ ]] || { echo "JOBS must be a positive integer" >&2; exit 2; }
[[ "$NSHOTS" =~ ^[0-9]+$ ]] || { echo "NSHOTS must be a non-negative integer" >&2; exit 2; }

tag="d${D}_${MODE}"
work="$here/work_$tag"
jobs_dir="$here/jobs_$tag"
out="$here/out_$tag"
ref="$here/ref_$tag"
[ -d "$work/xsim.dir" ] || { echo "missing $work/xsim.dir: run run_funcsim.sh compile $D $MODE first" >&2; exit 2; }
nbytes=$(( (NDET + 7) / 8 ))

names=(); files=(); counts=()
for f in "$@"; do
  [ -f "$f" ] || { echo "missing $f" >&2; exit 2; }
  b="$(basename "$f")"; b="${b%.dets.b8}"; b="${b%.b8}"
  for n in "${names[@]}"; do
    [ "$n" != "$b" ] || { echo "duplicate name $b" >&2; exit 2; }
  done
  avail=$(( $(stat -c %s "$f") / nbytes ))
  names+=("$b"); files+=("$(realpath "$f")"); counts+=($(( avail < NSHOTS ? avail : NSHOTS )))
done
mkdir -p "$jobs_dir" "$out" "$ref"

mem_ok() { [ "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -ge $(( 8 * 1024 * 1024 )) ]; }

for i in "${!names[@]}"; do
  while [ "$(jobs -rp | wc -l)" -ge "$JOBS" ]; do wait -n; done
  until mem_ok; do echo "waiting for memory before ${names[$i]}"; sleep 60; done
  (
    s="${names[$i]}"; jd="$jobs_dir/$s"
    rm -rf "$jd"; mkdir -p "$jd"
    rm -f "$out/$s".*
    cp -r "$work/xsim.dir" "$jd/"
    cd "$jd" || exit 1
    systemd-run --user --scope --quiet -p MemoryMax=4G -p MemorySwapMax=0 \
      "$xsim" tb_funcsim_snap --nolog -R \
      -testplusarg "SHOTS=${files[$i]}" -testplusarg "NDET=$NDET" \
      -testplusarg "PREFIX=$out/$s" -testplusarg "NSHOTS=${counts[$i]}" \
      < /dev/null > "$out/$s.log" 2>&1
    echo "finished $s rc=$?"
  ) &
done
wait

for i in "${!names[@]}"; do
  s="${names[$i]}"
  rm -f "$ref/$s".*
  QEC_D="$D" QEC_ROUNDS="$ROUNDS" "$root/sim/run_shot.sh" "${files[$i]}" "$ref/$s" \
    --max-shots "${counts[$i]}" > "$ref/$s.log" 2>&1
  echo "reference $s rc=$?"
done

python3 "$root/tools/compare_gate.py" "$out" "$ref" "${names[@]}"
exit $?
