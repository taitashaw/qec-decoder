#!/usr/bin/env bash
# run_integ.sh: integrated data-path simulation of the ZCU104 block design.
#   axi_dma_0 MM2S model -> mm2s_framer (boards/zcu104/hdl/qec_mm2s_framer.v, BEATS)
#   -> qec (rtl/qec_axi.v) -> S2MM sink, testbench tb_integ.sv (top tb_integ).
# Configuration: QEC_D and QEC_ROUNDS (default 3 and 1), TAG = d<D>_r<ROUNDS>. Supported here:
#   d3_r1  NZDET 4,  framer BEATS 1, RES_BEATS 2, shots p 0.15, work/ and out/
#   d5_r5  NZDET 72, framer BEATS 2, RES_BEATS 5, shots p 0.01, work_d5_r5/ and out_d5_r5/
# NZDET and BEATS follow SPEC 2.1; INTEG_P overrides p. Below, out/ means the out folder of TAG.
#
#   run_integ.sh compile  xvlog rtl/*.sv (qec_pkg.sv first, -d QEC_D=<D> -d QEC_ROUNDS=<ROUNDS>),
#                         rtl/qec_axi.v, the framer and tb_integ.sv (-d INTEG_FR_BEATS=<BEATS>);
#                         xelab -debug typical:
#                         snapshot integ_snap (USE_FRAMER=1) and integ_ctl_snap (USE_FRAMER=0)
#   run_integ.sh shots    tools/gen_shots.py --d <D> --rounds <ROUNDS> --p <p> --shots 4 --seed 1,
#                         and the expected outputs from model/qec_model.py (the sim/regress.sh
#                         command)
#   run_integ.sh run      board path with waves (INTEG_MODE=log): out/integ_TAG.wdb, the VCD,
#                         out/sim/integ_TAG.*, run_integ_TAG.log, events.txt; then the
#                         negative control without waves: out/ctl/integ_ctl.*, control_TAG.log
#   run_integ.sh check    tb lines, cmp of .corr.01 and .pred.01 with the model, control line;
#                         prints "INTEG PASS TAG ..." or "INTEG FAIL ...", log check_integ_TAG.log
#   run_integ.sh hs       check_hs_vcd.py on the VCD: each handshake row is 1 for the one clock
#                         cycle after each rising edge that accepts a TLAST beat (check_hs_TAG.log)
#   run_integ.sh probe    every wave row path exists in integ_snap (check_rows.log)
#   run_integ.sh wcfg     view_integ_{overview,framing,results}.wcfg from the wdb (wcfg.log)
#   run_integ.sh png      XSim GUI under Xvfb (2560x1440), one screen grab per view into PNG_DIR
#   run_integ.sh all      every step above, in order
#
# Every xvlog, xelab and xsim call runs in systemd-run --user --scope -p MemoryMax=8G
# -p MemorySwapMax=0, stdin from /dev/null, and starts only when MemAvailable is at least 12 GB.
# Work folders: work/ and out/ (d3_r1), or work_TAG/ and out_TAG/ (other TAGs), next to this
# script are symlinks to INTEG_DATA (default build/integ_TAG under the repository root).
# Env: QEC_D, QEC_ROUNDS, INTEG_P, VIVADO (Vivado path), PY (Python with stim and numpy),
# PNG_DIR (default out/png).
set -euo pipefail
W="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$W/../../.." && pwd)"
VIVADO="${VIVADO:-/tools/Xilinx/2025.2/Vivado/bin/vivado}"
BIN="$(dirname "$VIVADO")"
D="${QEC_D:-3}"; R="${QEC_ROUNDS:-1}"; K=4; SEED=1
TAG="d${D}_r${R}"
case "$TAG" in
  d3_r1) P_DEF=0.15 ;;
  d5_r5) P_DEF=0.01 ;;     # seed 1: 4, 4, 2 and 2 defects, beat 1 non-zero in shots 0 and 1
  *)     P_DEF=0.01 ;;
esac
P="${INTEG_P:-$P_DEF}"
INTEG_DATA="${INTEG_DATA:-$ROOT/build/integ_$TAG}"
PY="${PY:-$ROOT/.venv/bin/python}"
[ -x "$PY" ] || PY=python3
NZ=$(( (D * D - 1) / 2 ))
if [ "$R" -eq 1 ]; then NZT=1; else NZT=$(( R + 1 )); fi
NDET=$(( NZT * NZ ))        # NZDET, SPEC 2.1
FR_BEATS=$(( (NDET + 63) / 64 ))   # framer BEATS as build_bd.tcl computes it (SPEC 1.5, 2.1)
BASE="$(printf 'd%s_r%s_p%04d_s%s' "$D" "$R" "$(awk -v p="$P" 'BEGIN{printf "%d", p*10000 + 0.5}')" "$SEED")"
export TMPDIR="${TMPDIR_INTEG:-$INTEG_DATA/tmp}"
export INTEG_TAG="$TAG" INTEG_BEATS="$FR_BEATS"   # read by view_integ.tcl

# d3_r1 keeps the folder names of the first run; other TAGs get their own symlinks
LS=""
[ "$TAG" = d3_r1 ] || LS="_$TAG"
mkdir -p "$INTEG_DATA/work" "$INTEG_DATA/out" "$TMPDIR"
for d in work out; do
  [ -L "$W/$d$LS" ] || [ -e "$W/$d$LS" ] || ln -s "$INTEG_DATA/$d" "$W/$d$LS"
done
WORK="$W/work$LS"
OUT="$W/out$LS"
PNG_DIR="${PNG_DIR:-$OUT/png}"
SHOTS="$OUT/shots/$BASE.dets.b8"
MODEL="$OUT/model/$BASE"

# wait_mem <GB>: wait in 60 s steps until MemAvailable >= GB + 4
wait_mem() {
  local need=$(( ($1 + 4) * 1024 * 1024 )) avail
  while :; do
    avail=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
    [ "$avail" -ge "$need" ] && return 0
    echo "run_integ: MemAvailable ${avail} kB below $(( $1 + 4 )) GB, waiting 60 s" >&2
    sleep 60
  done
}
cap() { wait_mem 8; systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0 "$@" < /dev/null; }
stamp() { TZ=America/Los_Angeles date '+%Y-%m-%d %H:%M:%S %Z'; }

do_compile() {
  mkdir -p "$WORK"
  cd "$WORK"
  local srcs=("$ROOT/rtl/qec_pkg.sv") f
  for f in "$ROOT"/rtl/*.sv; do
    [ "$(basename "$f")" = qec_pkg.sv ] || srcs+=("$f")
  done
  cap "$BIN/xvlog" --nolog --sv -d QEC_D=$D -d QEC_ROUNDS=$R "${srcs[@]}" > xvlog_rtl.log 2>&1
  cap "$BIN/xvlog" --nolog "$ROOT/rtl/qec_axi.v" "$ROOT/boards/zcu104/hdl/qec_mm2s_framer.v" > xvlog_v.log 2>&1
  # FR_BEATS as a define: a generic_top value other than the default renames the top scope
  cap "$BIN/xvlog" --nolog --sv -d INTEG_FR_BEATS=$FR_BEATS "$W/tb_integ.sv" > xvlog_tb.log 2>&1
  cap "$BIN/xelab" --nolog -debug typical -timescale 1ns/1ps \
      -generic_top "USE_FRAMER=1" -generic_top "K=$K" \
      -s integ_snap tb_integ > xelab_integ.log 2>&1
  cap "$BIN/xelab" --nolog -debug typical -timescale 1ns/1ps \
      -generic_top "USE_FRAMER=0" -generic_top "K=$K" \
      -s integ_ctl_snap tb_integ > xelab_ctl.log 2>&1
  echo "compiled integ_snap and integ_ctl_snap ($(stamp))"
}

do_shots() {
  mkdir -p "$OUT/shots" "$OUT/model"
  "$PY" "$ROOT/tools/gen_shots.py" --d "$D" --rounds "$R" --p "$P" --shots $K --seed $SEED \
      --outdir "$OUT/shots" < /dev/null
  # expected outputs: the sim/regress.sh one_model command
  "$PY" "$ROOT/model/qec_model.py" --graph "$ROOT/sim/graphs/d${D}_r${R}.edges" \
      --dets "$SHOTS" --out "$MODEL" < /dev/null
  echo "shots: $SHOTS bytes $(od -An -tx1 "$SHOTS" | tr -s ' ')"
}

do_run() {
  [ -f "$WORK/xsim.dir/integ_snap/xsimk" ] || { echo "missing integ_snap: run compile first" >&2; exit 1; }
  [ -f "$SHOTS" ] || { echo "missing $SHOTS: run shots first" >&2; exit 1; }
  mkdir -p "$OUT/sim" "$OUT/ctl"
  cd "$WORK"
  local log="$OUT/run_integ_$TAG.log" rc=0
  rm -f "$OUT/sim/integ_$TAG".* "$OUT/integ_$TAG.wdb" "$OUT/integ_$TAG.vcd"
  { echo "# run_integ.sh run, board path (USE_FRAMER=1, FR_BEATS=$FR_BEATS, K=$K), $(stamp)"
    echo "# shots $SHOTS"; } > "$log"
  INTEG_MODE=log INTEG_OUT="$OUT" cap "$BIN/xsim" integ_snap --nolog -wdb "$OUT/integ_$TAG.wdb" \
      -tclbatch "$W/view_integ.tcl" \
      -testplusarg "SHOTS=$SHOTS" -testplusarg "NDET=$NDET" \
      -testplusarg "PREFIX=$OUT/sim/integ_$TAG" >> "$log" 2>&1 || rc=$?
  echo "# xsim rc=$rc" >> "$log"
  grep '^EVENT ' "$log" | awk '{print $2, $3}' > "$OUT/events.txt"
  local clog="$OUT/control_$TAG.log" crc=0
  { echo "# run_integ.sh run, negative control (USE_FRAMER=0: MM2S straight into qec s_axis), $(stamp)"
    echo "# shots $SHOTS"; } > "$clog"
  cap "$BIN/xsim" integ_ctl_snap --nolog -R \
      -testplusarg "SHOTS=$SHOTS" -testplusarg "NDET=$NDET" \
      -testplusarg "PREFIX=$OUT/ctl/integ_ctl" >> "$clog" 2>&1 || crc=$?
  echo "# xsim rc=$crc" >> "$clog"
  echo "ran board path rc=$rc, control rc=$crc ($(stamp))"
}

do_check() {
  local log="$OUT/run_integ_$TAG.log" clog="$OUT/control_$TAG.log"
  local chk="$OUT/check_integ_$TAG.log" bad=0 ln rb
  {
    echo "# run_integ.sh check, $(stamp)"
    # xsim can exit 0 after \$fatal, so the log decides
    if grep -q '^Fatal:\|FATAL_ERROR\|^ERROR:\|^INTEG FAIL' "$log"; then
      echo "FAIL board path log has error lines:"; grep '^Fatal:\|FATAL_ERROR\|^ERROR:\|^INTEG FAIL' "$log"; bad=1
    fi
    if ln=$(grep "^INTEG TB OK $TAG" "$log"); then echo "TB   $ln"; else echo "FAIL no INTEG TB OK line in $log"; bad=1; fi
    rb=$(grep -m1 '^IDENTITY ' "$log" | sed -n 's/.* RES_BEATS \([0-9]*\) .*/\1/p')
    [ -n "$rb" ] || { echo "FAIL no RES_BEATS in the IDENTITY line of $log"; bad=1; rb=0; }
    for ext in corr.01 pred.01; do
      if cmp "$OUT/sim/integ_$TAG.$ext" "$MODEL.$ext"; then
        echo "CMP  $ext byte-identical: sim $(sha256sum < "$OUT/sim/integ_$TAG.$ext" | cut -c1-16) model $(sha256sum < "$MODEL.$ext" | cut -c1-16) ($(wc -l < "$MODEL.$ext") lines)"
      else
        echo "FAIL $ext differs from the model"; bad=1
      fi
    done
    echo "SIM  corr.01: $(tr '\n' ' ' < "$OUT/sim/integ_$TAG.corr.01")pred.01: $(tr '\n' ' ' < "$OUT/sim/integ_$TAG.pred.01")"
    echo "SIM  res.bin $(stat -c %s "$OUT/sim/integ_$TAG.res.bin") bytes"
    grep '^RESULT \|^COUNTERS \|^IDENTITY ' "$log" | sed 's/^/LOG  /'
    if ln=$(grep '^INTEG CONTROL no framer:' "$clog"); then
      echo "CTL  $ln"
      if ! grep -q 'defect shown 1' <<< "$ln"; then echo "FAIL control did not show the defect"; bad=1; fi
    else
      echo "FAIL no INTEG CONTROL line in $clog"; bad=1
    fi
    grep '^RESULT \|^COUNTERS ' "$clog" | sed 's/^/CTL  /'
    if [ "$bad" -eq 0 ]; then
      echo "INTEG PASS $TAG: one MM2S transfer of $K shots ($((K * FR_BEATS)) beats, DMA TLAST on the last beat only) through mm2s_framer (BEATS $FR_BEATS) into qec_axi gave $K results of $rb beats, SEQ 0 to $((K - 1)), LEN_ERR 0, OVERFLOW 0, TLAST on the last result beat (BATCH_LEN $K), corr.01 and pred.01 byte-identical to model/qec_model.py"
    else
      echo "INTEG FAIL $TAG: see the FAIL lines above"
    fi
  } > "$chk" 2>&1
  cat "$chk"
  [ "$bad" -eq 0 ]
}

do_hs() {
  [ -f "$OUT/integ_$TAG.vcd" ] || { echo "missing $OUT/integ_$TAG.vcd: run run first" >&2; exit 1; }
  local chk="$OUT/check_hs_$TAG.log" rc=0
  { echo "# run_integ.sh hs, $(stamp)"
    python3 "$W/check_hs_vcd.py" "$OUT/integ_$TAG.vcd" --k $K --tag "$TAG"; } > "$chk" 2>&1 || rc=$?
  tail -n 1 "$chk"
  return $rc
}

do_probe() {
  cd "$WORK"
  local rc=0
  INTEG_MODE=check INTEG_OUT="$OUT" cap "$BIN/xsim" integ_snap --nolog -tclbatch "$W/view_integ.tcl" \
      -testplusarg "SHOTS=$SHOTS" -testplusarg "NDET=$NDET" \
      -testplusarg "PREFIX=$OUT/sim/probe_unused" > "$OUT/check_rows.log" 2>&1 || rc=$?
  grep 'WAVES_CHECK\|^ERROR' "$OUT/check_rows.log" || true
  echo "probed rc=$rc"
}

do_wcfg() {
  [ -f "$OUT/integ_$TAG.wdb" ] || { echo "missing $OUT/integ_$TAG.wdb: run run first" >&2; exit 1; }
  cd "$WORK"
  local rc=0
  INTEG_MODE=build INTEG_OUT="$OUT" cap "$BIN/xsim" "$OUT/integ_$TAG.wdb" -tclbatch "$W/view_integ.tcl" \
      -log "$OUT/wcfg.log" > /dev/null 2>&1 || rc=$?
  grep 'WCFG_BUILT\|^ERROR' "$OUT/wcfg.log" || true
  echo "wcfg rc=$rc"
}

do_png() {
  [ -f "$OUT/view_integ_overview.wcfg" ] || { echo "missing wcfg files: run wcfg first" >&2; exit 1; }
  # fresh HOME for the GUI: default panel layout (INTEG_TAB depends on it), and the user's
  # Vivado settings are neither read nor written
  rm -rf "$WORK/gui"
  mkdir -p "$PNG_DIR" "$WORK/gui/home"
  cd "$WORK/gui"
  local rc=0
  wait_mem 8
  HOME="$WORK/gui/home" INTEG_MODE=shot INTEG_OUT="$OUT" INTEG_PNG="$PNG_DIR" LIBGL_ALWAYS_SOFTWARE=1 \
    timeout -k 20 "${PNG_TIMEOUT:-300}" systemd-run --user --scope -q --unit="integ-png-$TAG-$$" \
      -p MemoryMax=8G -p MemorySwapMax=0 xvfb-run -a -s "-screen 0 2560x1440x24" \
      "$BIN/xsim" "$OUT/integ_$TAG.wdb" -gui -tclbatch "$W/view_integ.tcl" \
      -log "$OUT/png_gui.log" < /dev/null > "$OUT/png_gui.out" 2>&1 || rc=$?
  grep 'XWIN\|SHOT_\|^ERROR' "$OUT/png_gui.log" || true
  echo "png rc=$rc"
}

case "${1:-}" in
  compile) do_compile ;;
  shots)   do_shots ;;
  run)     do_run ;;
  check)   do_check ;;
  hs)      do_hs ;;
  probe)   do_probe ;;
  wcfg)    do_wcfg ;;
  png)     do_png ;;
  all)     do_compile; do_shots; do_run; do_check; do_hs; do_probe; do_wcfg; do_png ;;
  *)       sed -n '2,35p' "$0" >&2; exit 1 ;;
esac
