#!/usr/bin/env bash
# open_waves.sh <gate|rtl>
# Opens the XSim GUI on the saved waveform database of one view and sources view_<view>.tcl.
# About 6 s after the window opens, the Tcl builds the wave configurations (groups, colours,
# radix, markers), saves them as view_<view>_<part>.wcfg next to it, writes the zoom into each
# file and opens them as tabs: overview (reset to the first result beat), ingest (the syndrome
# beat on s_axis), result (from the last syndrome beat to the first result beat on m_axis).
#   gate : gate_d3_cc.wdb, post-route netlist build/ooc/d3_r1/qec_top_funcsim.v (no timing)
#   rtl  : rtl_d3_cc.wdb, RTL rtl/*.sv with -d QEC_D=3 -d QEC_ROUNDS=1
# Memory-capped (8 GB, no swap). Log: sim/xsim/waves/open_<view>.log. No auto-quit:
# close the window with File > Exit. Display: $DISPLAY (default :0). VIVADO overrides the path.
set -euo pipefail
W="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VIVADO="${VIVADO:-/tools/Xilinx/2025.2/Vivado/bin/vivado}"
v="${1:-}"
case "$v" in
  gate|rtl) ;;
  *) echo "usage: $0 <gate|rtl>" >&2; exit 2 ;;
esac
wdb="$W/${v}_d3_cc.wdb"
if [ ! -f "$wdb" ]; then
  echo "missing $wdb (build it with: $W/build_waves.sh compile $v; $W/build_waves.sh run $v)" >&2
  exit 1
fi
export DISPLAY="${DISPLAY:-:0}"
export LIBGL_ALWAYS_SOFTWARE="${LIBGL_ALWAYS_SOFTWARE:-1}"
unset WAVES_MODE
# xsim writes its journal and scratch files into the current folder: keep them in work_<view>
mkdir -p "$W/work_$v"
cd "$W/work_$v"
exec systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0 \
  "$(dirname "$VIVADO")/xsim" --gui "$wdb" -tclbatch "$W/view_$v.tcl" \
  -log "$W/open_$v.log" < /dev/null
