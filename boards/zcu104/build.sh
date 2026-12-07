#!/usr/bin/env bash
# Build the qec ZCU104 bitstream: build_bd.tcl in Vivado batch mode, in a memory-capped scope.
#
#   build.sh [RTL_DIR] [OUT_DIR]
#     RTL_DIR  default <repo>/rtl          (holds qec_axi.v and its inner modules)
#     OUT_DIR  default <repo>/build/zcu104 (project, reports, .bit, .xsa, SUMMARY.txt, build.log)
#   Environment: JOBS (default 4), MEMMAX (default 12G),
#     VIVADO (default /tools/Xilinx/2025.2/Vivado/bin/vivado),
#     QEC_D (default 3), QEC_ROUNDS (default 1), QEC_PL0_MHZ (default 150),
#     QEC_SYNTH_STRATEGY, QEC_IMPL_STRATEGY. build_bd.tcl reads the QEC_* variables.
#
# Example (the stub that proves the flow):
#   build.sh boards/zcu104/stub build/zcu104_stub
# Exit code: 0 pass, 2 bitstream written but timing not met, anything else a flow failure.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
RTL=$(realpath -m "${1:-$ROOT/rtl}")
OUT=$(realpath -m "${2:-$ROOT/build/zcu104}")
JOBS=${JOBS:-4}
MEMMAX=${MEMMAX:-12G}
VIVADO=${VIVADO:-/tools/Xilinx/2025.2/Vivado/bin/vivado}
export QEC_D=${QEC_D:-3}
export QEC_ROUNDS=${QEC_ROUNDS:-1}
export QEC_PL0_MHZ=${QEC_PL0_MHZ:-150}

if [ ! -x "$VIVADO" ]; then
  echo "build.sh: Vivado not found at $VIVADO (set VIVADO=/path/to/Vivado/2025.2/bin/vivado)" >&2
  exit 1
fi
if [ ! -f "$RTL/qec_axi.v" ]; then
  echo "build.sh: $RTL/qec_axi.v not found (the block-design top is rtl/qec_axi.v)" >&2
  exit 1
fi
mkdir -p "$OUT"
LOG="$OUT/build.log"

{
  echo "build.sh start $(TZ=America/Los_Angeles date '+%Y-%m-%d %H:%M:%S %Z')"
  echo "rtl_dir   $RTL"
  echo "out_dir   $OUT"
  echo "jobs      $JOBS"
  echo "memory    MemoryMax=$MEMMAX MemorySwapMax=0"
  echo "vivado    $VIVADO"
  echo "QEC_D     $QEC_D"
  echo "QEC_ROUNDS $QEC_ROUNDS"
  echo "QEC_PL0_MHZ $QEC_PL0_MHZ"
  echo "free -g:"
  free -g
} | tee "$LOG"

# Vivado writes .Xil and other scratch files into the working directory
cd "$OUT"
set +e
systemd-run --user --scope --quiet -p MemoryMax="$MEMMAX" -p MemorySwapMax=0 \
  "$VIVADO" -mode batch -nojournal -nolog \
  -source "$HERE/build_bd.tcl" -tclargs "$RTL" "$OUT" "$JOBS" < /dev/null 2>&1 | tee -a "$LOG"
rc=${PIPESTATUS[0]}
set -e

{
  echo "build.sh end $(TZ=America/Los_Angeles date '+%Y-%m-%d %H:%M:%S %Z') rc=$rc"
  case $rc in
    0) echo "build.sh: PASS. Bitstream $OUT/qec_zcu104.bit, summary $OUT/SUMMARY.txt" ;;
    2) echo "build.sh: bitstream written but TIMING NOT MET. See $OUT/reports/timing_summary.rpt" ;;
    *) echo "build.sh: FAILED (rc $rc). See $LOG and $OUT/vivado/qec_zcu104.runs/*/runme.log" ;;
  esac
} | tee -a "$LOG"
exit "$rc"
