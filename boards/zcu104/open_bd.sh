#!/usr/bin/env bash
# Vivado window with the qec block design (qec_bd), on $DISPLAY (default :0), for a screenshot.
#   open_bd.sh [OUT_DIR]   default <repo>/build/zcu104 (the real build);
#                          open_bd.sh build/zcu104_stub opens the stub build
# Needs a finished build (build.sh). The layout is regenerated on open; nothing is saved.
# The window runs in its own memory-capped scope (MEMMAX, default 8G).
set -euo pipefail
export PATH=/tools/Xilinx/2025.2/Vivado/bin:$PATH
export DISPLAY=${DISPLAY:-:0}
export QEC_GUI=1
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
OUT=$(realpath -m "${1:-$ROOT/build/zcu104}")
MEMMAX=${MEMMAX:-8G}
if [ ! -f "$OUT/vivado/qec_zcu104.xpr" ]; then
  echo "open_bd.sh: no project at $OUT/vivado/qec_zcu104.xpr (run build.sh first)" >&2
  exit 1
fi
mkdir -p "$OUT/logs_gui"
cd "$OUT/logs_gui"
exec systemd-run --user --scope --quiet -p MemoryMax="$MEMMAX" -p MemorySwapMax=0 \
  vivado -mode gui -nojournal -log open_bd.log -source "$HERE/open_bd.tcl" -tclargs "$OUT"
