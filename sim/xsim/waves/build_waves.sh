#!/usr/bin/env bash
# build_waves.sh: builds and runs the two XSim wave views of qec_top, d = 3, MODE cc (ROUNDS = 1).
# Batch only, no GUI window (the GUI is open_waves.sh).
#
#   build_waves.sh compile gate   post-route netlist build/ooc/d3_r1/qec_top_funcsim.v + glbl.v
#                                 + tb_funcsim.sv + waves_mon.sv, -debug typical,
#                                 snapshot gate_snap in work_gate/
#   build_waves.sh compile rtl    rtl/*.sv (qec_pkg.sv first) with -d QEC_D=3 -d QEC_ROUNDS=1
#                                 + tb_funcsim.sv + waves_mon.sv, -debug typical,
#                                 snapshot rtl_snap in work_rtl/
#   build_waves.sh run <gate|rtl> runs one shot (SHOT, NSHOTS=1) with the view's rows logged
#                                 (WAVES_MODE=log view_<v>.tcl), writes <v>_d3_cc.wdb,
#                                 out_<v>/shot.* and run_<v>_d3_cc.log, then
#                                 make_events.py run_<v>_d3_cc.log > events_<v>.txt
#   build_waves.sh probe <gate|rtl>
#                                 checks that every row path of view_<v>.tcl exists in the
#                                 snapshot (WAVES_MODE=check), writes check_<v>.log
#   build_waves.sh wcfg <gate|rtl>
#                                 opens <v>_d3_cc.wdb in batch (no GUI) and builds the
#                                 view_<v>_{overview,ingest,result}.wcfg files (WAVES_MODE=build),
#                                 log wcfg_<v>.log
#
# The shot: sim/selftest/t01_bulk.b8, one d = 3 code-capacity shot of the gate-level batch
# (self-tests t00_empty, t01_bulk, t02_boundary, t04_tie). SHOT overrides it.
# Every Vivado tool runs in a memory-capped scope (8 GB, no swap), one at a time.
# VIVADO overrides the Vivado path. testbench: sim/xsim/tb_funcsim.sv, unchanged.
# waves_mon.sv is a second top module that only reads signals and prints the EVENT lines.
set -euo pipefail
W="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$W/../../.." && pwd)"
VIVADO="${VIVADO:-/tools/Xilinx/2025.2/Vivado/bin/vivado}"
BIN="$(dirname "$VIVADO")"
GLBL="$(dirname "$BIN")/data/verilog/src/glbl.v"
TB="$ROOT/sim/xsim/tb_funcsim.sv"
NET="$ROOT/build/ooc/d3_r1/qec_top_funcsim.v"
SHOT="${SHOT:-$ROOT/sim/selftest/t01_bulk.b8}"
NDET=4   # NZDET for d = 3, ROUNDS = 1 (SPEC 0.2)
cap() { systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0 "$@" < /dev/null; }
usage() { sed -n '2,27p' "$0" >&2; exit 1; }

v="${2:-}"
case "$v" in gate|rtl) ;; *) usage ;; esac
work="$W/work_$v"

case "${1:-}" in
  compile)
    mkdir -p "$work"
    cd "$work"
    if [ "$v" = gate ]; then
      [ -f "$NET" ] || { echo "missing $NET" >&2; exit 1; }
      cap "$BIN/xvlog" --nolog --sv "$TB" "$W/waves_mon.sv" > xvlog_tb.log 2>&1
      cap "$BIN/xvlog" --nolog "$NET" "$GLBL" > xvlog_net.log 2>&1
      cap "$BIN/xelab" --nolog -debug typical -L unisims_ver -L unimacro_ver -L secureip \
          -timescale 1ns/1ps -s gate_snap tb_funcsim waves_mon glbl > xelab.log 2>&1
    else
      srcs=("$ROOT/rtl/qec_pkg.sv")
      for f in "$ROOT"/rtl/*.sv; do
        [ "$(basename "$f")" = qec_pkg.sv ] || srcs+=("$f")
      done
      cap "$BIN/xvlog" --nolog --sv "$TB" "$W/waves_mon.sv" > xvlog_tb.log 2>&1
      cap "$BIN/xvlog" --nolog --sv -d QEC_D=3 -d QEC_ROUNDS=1 "${srcs[@]}" > xvlog_rtl.log 2>&1
      cap "$BIN/xelab" --nolog -debug typical -timescale 1ns/1ps \
          -s rtl_snap tb_funcsim waves_mon > xelab.log 2>&1
    fi
    echo "compiled $v"
    ;;
  run)
    [ -d "$work" ] || { echo "missing $work: run compile $v first" >&2; exit 1; }
    mkdir -p "$W/out_$v"
    cd "$work"
    log="$W/run_${v}_d3_cc.log"
    rc=0
    WAVES_MODE=log cap "$BIN/xsim" "${v}_snap" --nolog -wdb "$W/${v}_d3_cc.wdb" \
        -tclbatch "$W/view_$v.tcl" \
        -testplusarg "SHOTS=$SHOT" -testplusarg "NDET=$NDET" \
        -testplusarg "PREFIX=$W/out_$v/shot" -testplusarg "NSHOTS=1" > "$log" 2>&1 || rc=$?
    # xsim can exit 0 after $fatal, so the log decides
    if [ "$rc" -ne 0 ] || grep -q '^Fatal:\|FATAL_ERROR\|^ERROR:' "$log" || ! grep -q '^SHOTS 1 done' "$log"; then
      echo "run $v failed (rc=$rc), see $log" >&2; exit 1
    fi
    python3 "$W/make_events.py" "$log" > "$W/events_$v.txt"
    echo "ran $v rc=$rc"
    ;;
  probe)
    [ -d "$work" ] || { echo "missing $work: run compile $v first" >&2; exit 1; }
    mkdir -p "$W/out_$v"
    cd "$work"
    rc=0
    WAVES_MODE=check cap "$BIN/xsim" "${v}_snap" --nolog -tclbatch "$W/view_$v.tcl" \
        -testplusarg "SHOTS=$SHOT" -testplusarg "NDET=$NDET" \
        -testplusarg "PREFIX=$W/out_$v/probe_unused" -testplusarg "NSHOTS=1" > probe_xsim.log 2>&1 || rc=$?
    # check_<v>.log ends with the WAVES_CHECK line: drop the xsim exit banner printed after it
    grep -v '^INFO: xsimkernel Simulation Memory Usage\|^INFO: \[Common 17-206\] Exiting xsim' \
        probe_xsim.log > "$W/check_$v.log" || true
    echo "probed $v rc=$rc"
    ;;
  wcfg)
    [ -f "$W/${v}_d3_cc.wdb" ] || { echo "missing $W/${v}_d3_cc.wdb: run run $v first" >&2; exit 1; }
    cd "$work"
    rc=0
    WAVES_MODE=build cap "$BIN/xsim" "$W/${v}_d3_cc.wdb" -tclbatch "$W/view_$v.tcl" \
        -log "$W/wcfg_$v.log" > /dev/null 2>&1 || rc=$?
    echo "wcfg build $v rc=$rc"
    ;;
  *)
    usage
    ;;
esac
