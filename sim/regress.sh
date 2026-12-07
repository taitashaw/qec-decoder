#!/usr/bin/env bash
# regress.sh [--quick]: one-command regression of the decoder.
# Stages, in order (each records its exit code; a failing stage does not stop the later ones):
#   pytest      python -m pytest -q model/tests sim/tests
#   selftests   sim/selftest/check_selftests.py --randreset (results in build/regress/)
#   exhaustive  sim/exhaustive/run_exhaustive.sh
#   gen_shots   tools/gen_shots.py, seed 1: (D, p) in {3, 5, 7} x {0.01, 0.03, 0.05} with
#               ROUNDS 1, plus (D, ROUNDS) (3, 3) and (5, 5) at p 0.01 and 0.03 (13 files of
#               10,000 shots), plus 1,000-shot files at d7_r7, d9_r9 and d11_r11 (p 0.01) and
#               d9_r1 and d11_r1 (p 0.03), the other bitstream points (18 files)
#   rtl         every shot file through sim/run_shot.sh into build/regress/rtl/<base>
#   model       every shot file through model/qec_model.py into build/regress/model/<base>
#   compare     model/compare.py --dir build/regress/rtl build/regress/model (pred and corr)
#   header      sim/hdr_check.py --dir: every result header beat (bits 31:0: PRED_OBS0,
#               LEN_ERR, OVERFLOW, NUM_EVENTS, SEQ, reserved) and the SPEC 0.8 counters, RTL
#               vs model (SPEC 6.4 bit-exact), appended to the compare evidence
#   batch       the first file of each (D, ROUNDS) again through tb_qec --batch 64 (board
#               streaming: overlapped decodes, random stalls, TLAST every 64 results) into
#               build/regress/rtl_batch, then compare and header compare against the model
# 10,000 shots per file (the five large points 1,000), 1,000 with --quick.
# Env: JOBS (default 1) shot files at a time in the rtl and model stages. Every simulator call goes
# through sim/run_shot.sh, so each runs in its own 4G scope. The first file of each (D, ROUNDS)
# runs alone, because it is the one that builds the Verilator model (8G scope).
# QEC_RTL_DIR and QEC_OBJ_ROOT pass through to sim/run_shot.sh.
# Evidence: build/evidence/compare_rtl_vs_model.txt (compare output, last line TOTAL ...) and
# build/evidence/compare_rtl_batch_vs_model.txt (batch stage),
# build/evidence/regress_summary.txt (one STAGE line per stage, last line REGRESS PASS or
# REGRESS FAIL <first failing stage>). Stage logs: build/regress/logs/<stage>.log.
# Exit code: 0 on REGRESS PASS, 1 on REGRESS FAIL, 2 on bad arguments.
set -uo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/.." && pwd)"
py="$root/.venv/bin/python"

quick=0
for a in "$@"; do
  case "$a" in
    --quick) quick=1 ;;
    *) echo "usage: regress.sh [--quick]" >&2; exit 2 ;;
  esac
done
JOBS="${JOBS:-1}"
case "$JOBS" in
  ''|*[!0-9]*|0) echo "regress.sh: JOBS must be a positive integer" >&2; exit 2 ;;
esac
nshots=10000
if [ "$quick" -eq 1 ]; then nshots=1000; fi
seed=1
# "<D> <ROUNDS> <p> [shots]": shots defaults to nshots and never exceeds it
configs=("3 1 0.01" "3 1 0.03" "3 1 0.05" "5 1 0.01" "5 1 0.03" "5 1 0.05"
         "7 1 0.01" "7 1 0.03" "7 1 0.05" "3 3 0.01" "3 3 0.03" "5 5 0.01" "5 5 0.03"
         "7 7 0.01 1000" "9 9 0.01 1000" "11 11 0.01 1000" "9 1 0.03 1000" "11 1 0.03 1000")
BATCH=64

work="$root/build/regress"
ev="$root/build/evidence"
logs="$work/logs"
rm -rf "$work/shots" "$work/rtl" "$work/model" "$work/rtl_batch" "$logs"
mkdir -p "$work/shots" "$work/rtl" "$work/model" "$work/rtl_batch" "$logs" "$ev"
summary="$ev/regress_summary.txt"
cmpfile="$ev/compare_rtl_vs_model.txt"
batchfile="$ev/compare_rtl_batch_vs_model.txt"
first_fail=""

stamp() { TZ=Etc/GMT+8 date '+%Y-%m-%d %H:%M:%S PST'; }

echo "# qec regression ($([ "$quick" -eq 1 ] && echo quick || echo full): ${#configs[@]} shot files," \
     "$nshots shots each, seed $seed, JOBS=$JOBS), start $(stamp)" > "$summary"

# stage <name> <function or command...>: run with output to the terminal and logs/<name>.log,
# append 'STAGE <name> rc=<rc> <seconds>s' to the summary, remember the first failing stage.
stage() {
  local name="$1" t0 rc
  shift
  t0=$(date +%s)
  echo "=== stage $name: $(stamp)"
  "$@" 2>&1 | tee "$logs/$name.log"
  rc="${PIPESTATUS[0]}"
  echo "STAGE $name rc=$rc $(( $(date +%s) - t0 ))s" | tee -a "$summary"
  if [ "$rc" -ne 0 ] && [ -z "$first_fail" ]; then first_fail="$name"; fi
}

# base <d> <r> <p>: shot base name d{D}_r{R}_p{PPPP}_s{SEED} (SPEC 6.3).
base() { printf 'd%s_r%s_p%04d_s%s' "$1" "$2" "$(awk -v p="$3" 'BEGIN{printf "%d", p*10000 + 0.5}')" "$seed"; }

gen_all() {
  local rc=0 d r p n
  for cfg in "${configs[@]}"; do
    read -r d r p n <<< "$cfg"
    n="${n:-$nshots}"
    if [ "$n" -gt "$nshots" ]; then n="$nshots"; fi
    "$py" "$root/tools/gen_shots.py" --d "$d" --rounds "$r" --p "$p" --shots "$n" \
      --seed "$seed" --outdir "$work/shots" < /dev/null || rc=1
  done
  return "$rc"
}

# one_rtl / one_model <d> <r> <base>: decode one shot file, output to its own log, exit code kept.
one_rtl() {
  env QEC_D="$1" QEC_ROUNDS="$2" "$here/run_shot.sh" "$work/shots/$3.dets.b8" "$work/rtl/$3"
}
one_rtl_batch() {
  env QEC_D="$1" QEC_ROUNDS="$2" "$here/run_shot.sh" "$work/shots/$3.dets.b8" "$work/rtl_batch/$3" \
    --batch "$BATCH"
}
one_model() {
  "$py" "$root/model/qec_model.py" --graph "$here/graphs/d${1}_r${2}.edges" \
    --dets "$work/shots/$3.dets.b8" --out "$work/model/$3" < /dev/null
}

# run_all <one_rtl|one_model> <side>: every shot file, up to JOBS at a time. The first file of each
# (D, ROUNDS) runs alone (it builds the model and the graph file). Per-file result line
# 'RUN <side> <base> rc=<rc>'; returns 1 if any file failed.
run_all() {
  local fn="$1" side="$2" seen=" " d r p b rc=0 f
  local rcdir="$work/rc_$side"
  rm -rf "$rcdir"
  mkdir -p "$rcdir"
  for cfg in "${configs[@]}"; do
    read -r d r p _ <<< "$cfg"
    b="$(base "$d" "$r" "$p")"
    if [[ "$seen" != *" d${d}r${r} "* ]]; then
      wait
      seen="$seen d${d}r${r} "
      ( "$fn" "$d" "$r" "$b" > "$logs/$side.$b.log" 2>&1; echo $? > "$rcdir/$b" )
    else
      while [ "$(jobs -rp | wc -l)" -ge "$JOBS" ]; do wait -n; done
      ( "$fn" "$d" "$r" "$b" > "$logs/$side.$b.log" 2>&1; echo $? > "$rcdir/$b" ) &
    fi
  done
  wait
  for cfg in "${configs[@]}"; do
    read -r d r p _ <<< "$cfg"
    b="$(base "$d" "$r" "$p")"
    f="$(cat "$rcdir/$b" 2>/dev/null || echo missing)"
    echo "RUN $side $b rc=$f"
    if [ "$f" != 0 ]; then
      rc=1
      tail -n 5 "$logs/$side.$b.log"
    fi
  done
  rm -rf "$rcdir"
  return "$rc"
}

compare_all() {
  echo "# RTL (Verilator, sim/run_shot.sh) vs model (model/qec_model.py), bit-exact pred and corr," \
       "${#configs[@]} files of $nshots shots, seed $seed, run $(stamp)" > "$cmpfile"
  "$py" "$root/model/compare.py" --dir "$work/rtl" "$work/model" < /dev/null >> "$cmpfile" 2>&1
  local rc=$?
  cat "$cmpfile"
  return "$rc"
}

header_all() {
  "$py" "$here/hdr_check.py" --dir "$work/rtl" "$work/model" < /dev/null > "$work/header.txt" 2>&1
  local rc=$?
  cat "$work/header.txt" >> "$cmpfile"
  cat "$work/header.txt"
  return "$rc"
}

# batch_all: the first file of each (D, ROUNDS), streamed with BATCH_LEN = BATCH
batch_all() {
  local seen=" " d r p b rc=0
  echo "# RTL in tb_qec --batch $BATCH mode vs model: pred, corr, header and counters, run $(stamp)" > "$batchfile"
  for cfg in "${configs[@]}"; do
    read -r d r p _ <<< "$cfg"
    [[ "$seen" == *" d${d}r${r} "* ]] && continue
    seen="$seen d${d}r${r} "
    b="$(base "$d" "$r" "$p")"
    one_rtl_batch "$d" "$r" "$b" > "$logs/rtl_batch.$b.log" 2>&1
    local brc=$?
    if [ "$brc" -ne 0 ]; then
      echo "FAIL $b tb_qec --batch $BATCH exit $brc" | tee -a "$batchfile"
      tail -n 5 "$logs/rtl_batch.$b.log" | tee -a "$batchfile"
      rc=1
      continue
    fi
    "$py" "$root/model/compare.py" "$work/rtl_batch/$b" "$work/model/$b" < /dev/null 2>&1 \
      | sed "s/^/$b /" | tee -a "$batchfile"
    [ "${PIPESTATUS[0]}" -eq 0 ] || rc=1
    "$py" "$here/hdr_check.py" "$work/rtl_batch/$b" "$work/model/$b" < /dev/null 2>&1 | tee -a "$batchfile"
    [ "${PIPESTATUS[0]}" -eq 0 ] || rc=1
  done
  echo "BATCH TOTAL rc=$rc" | tee -a "$batchfile"
  return "$rc"
}

stage pytest "$py" -m pytest -q "$root/model/tests" "$root/sim/tests"
stage selftests "$py" "$here/selftest/check_selftests.py" --randreset --results "$work/selftests.txt"
stage exhaustive "$here/exhaustive/run_exhaustive.sh"
stage gen_shots gen_all
stage rtl run_all one_rtl rtl
stage model run_all one_model model
stage compare compare_all
stage header header_all
stage batch batch_all

echo "# end $(stamp)" >> "$summary"
if [ -z "$first_fail" ]; then
  echo "REGRESS PASS" | tee -a "$summary"
  exit 0
fi
echo "REGRESS FAIL $first_fail" | tee -a "$summary"
exit 1
