#!/usr/bin/env bash
# run_shot.sh <dets.b8> <out_prefix> [tb args]
# QEC_D=<D> QEC_ROUNDS=<R> sim/run_shot.sh <dets.b8> <out_prefix> [tb args]
# Builds the Verilator model if needed (8G scope), runs one shot file (4G scope),
# writes <out_prefix>.pred.01, .corr.01 and .json, exits with the testbench exit code.
# Env: QEC_D, QEC_ROUNDS (required), QEC_STUB (0|1), QEC_TRACE (FST path),
#      QEC_RTL_DIR, QEC_OBJ_ROOT (passed to make as RTL_DIR, OBJ_ROOT).
set -euo pipefail
if [ "$#" -lt 2 ]; then
  echo "usage: run_shot.sh <dets.b8> <out_prefix> [tb args]" >&2
  exit 1
fi
if [ -z "${QEC_D:-}" ] || [ -z "${QEC_ROUNDS:-}" ]; then
  echo "run_shot.sh: set QEC_D and QEC_ROUNDS" >&2
  exit 1
fi
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/.." && pwd)"
dets="$1"
prefix="$2"
shift 2
mkdir -p "$(dirname "$prefix")"
graph="$here/graphs/d${QEC_D}_r${QEC_ROUNDS}.edges"
if [ ! -s "$graph" ]; then
  mkdir -p "$here/graphs"
  "$root/.venv/bin/python" "$root/model/graph_edges.py" --d "$QEC_D" --rounds "$QEC_ROUNDS" --out "$graph"
fi
t=0
if [ -n "${QEC_TRACE:-}" ]; then t=1; fi
mk=(make -s -C "$here" D="$QEC_D" ROUNDS="$QEC_ROUNDS" STUB="${QEC_STUB:-0}" TRACE="$t"
    ${QEC_RTL_DIR:+RTL_DIR="$QEC_RTL_DIR"} ${QEC_OBJ_ROOT:+OBJ_ROOT="$QEC_OBJ_ROOT"})
systemd-run --user --scope --quiet -p MemoryMax=8G -p MemorySwapMax=0 "${mk[@]}" < /dev/null >&2
bin="$("${mk[@]}" print-bin < /dev/null)"
systemd-run --user --scope --quiet -p MemoryMax=4G -p MemorySwapMax=0 "$bin" \
  --dets "$dets" --graph "$graph" --out "$prefix" ${QEC_TRACE:+--trace "$QEC_TRACE"} "$@" < /dev/null
