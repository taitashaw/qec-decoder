#!/bin/bash
# Out-of-context Vivado run per code distance, one at a time, each in a 10G scope.
# Usage: run_ooc.sh MODE "DLIST"   (MODE cc: ROUNDS 1, MODE phen: ROUNDS D; default DLIST "3 5 7 9 11")
# Env: VIVADO, OOC_ROOT, QEC_CLK_NS, MEMMAX.
# An existing OOC_ROOT/d<D>_r<R> is renamed to d<D>_r<R>.prev-<stamp> first, so a failed rerun
# never leaves an older run's reports behind. Vivado runs with that directory as its working
# directory (.Xil and scratch files land there), and 'rc <n>' (the Vivado exit code) is
# appended to its summary.txt. tools/ooc_table.py and tools/timing_gate.py show a run without
# 'rc 0' as failed.
set -uo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
VIVADO=${VIVADO:-/tools/Xilinx/2025.2/Vivado/bin/vivado}
OOC_ROOT=${OOC_ROOT:-$ROOT/build/ooc}
QEC_CLK_NS=${QEC_CLK_NS:-6.667}
MEMMAX=${MEMMAX:-10G}

MODE=${1:-}
DLIST=${2:-"3 5 7 9 11"}

if [ "$MODE" != cc ] && [ "$MODE" != phen ]; then
  echo "run_ooc.sh: MODE must be cc or phen" >&2
  exit 1
fi
for D in $DLIST; do
  if ! [[ "$D" =~ ^[0-9]+$ ]] || [ "$D" -lt 3 ] || [ $((D % 2)) -eq 0 ]; then
    echo "run_ooc.sh: D=$D is not an odd number >= 3" >&2
    exit 1
  fi
done

FAIL=0
for D in $DLIST; do
  if [ "$MODE" = cc ]; then ROUNDS=1; else ROUNDS=$D; fi
  OUT=$OOC_ROOT/d${D}_r${ROUNDS}
  if [ -e "$OUT" ]; then
    PREV="$OUT.prev-$(TZ=America/Los_Angeles date '+%Y%m%d-%H%M%S')"
    mv "$OUT" "$PREV" && echo "OOC d${D}_r${ROUNDS} earlier run moved to $PREV"
  fi
  mkdir -p "$OUT"
  (cd "$OUT" && systemd-run --user --scope --quiet -p MemoryMax="$MEMMAX" -p MemorySwapMax=0 \
    "$VIVADO" -mode batch -nojournal -log "$OUT/vivado.log" \
    -source "$HERE/run_ooc.tcl" -tclargs "$D" "$ROUNDS" "$QEC_CLK_NS" "$OUT" < /dev/null)
  rc=$?
  echo "rc $rc" >> "$OUT/summary.txt"
  echo "OOC d${D}_r${ROUNDS} rc=$rc"
  [ "$rc" -ne 0 ] && FAIL=1
done

if [ -f "$ROOT/tools/ooc_table.py" ]; then
  python3 "$ROOT/tools/ooc_table.py" "$OOC_ROOT" > "$OOC_ROOT/ooc_table.md"
fi
exit $FAIL
