#!/usr/bin/env bash
# run_exhaustive.sh: exhaustive syndrome sweeps and the distance fault check.
#   all:    d3_r1 d5_r1 d3_r3, every detection-event vector (2^NZDET shots)
#   faults: d3_r1 d5_r1 d3_r3 d5_r5, every set of 1 to W = (D-1)/2 edges with its true observable
# Per config: make_exhaustive.py, sim/run_shot.sh (RTL), model/qec_model.py,
# model/compare.py --graph --dets, and check_faults.py on both sides for faults.
# Shot files and results go to build/exhaustive/ (names d{D}_r{R}_x{NAME}, SPEC 6.3).
# Evidence: build/evidence/exhaustive_d{D}_r{R}.txt, faults_d{D}_r{R}.txt and
# exhaustive_d3_r1_minweight.txt, each starting with a PST timestamp line.
# Hard rules (exit 1 if any fails): testbench exit 0 (no LEN_ERR, OVERFLOW, invariant, header or
# counter failure), compare MATCH with INVARIANT A fail=0 B fail=0, HDR MATCH and COUNTERS MATCH,
# fault sweep logical_fail=0.
# The minimum-weight count is recorded only.
# Env: QEC_RTL_DIR, QEC_OBJ_ROOT pass through to sim/run_shot.sh.
set -uo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"
py="$root/.venv/bin/python"
work="$root/build/exhaustive"
ev="$root/build/evidence"
mkdir -p "$work" "$ev"
bad=0

stamp() { TZ=Etc/GMT+8 date '+%Y-%m-%d %H:%M PST'; }

# step <evidence file> <label> <command...>: run, tee output into the evidence file, record a
# hard-rule failure on a non-zero exit.
step() {
  local f="$1" label="$2"
  shift 2
  echo "\$ $label" | tee -a "$f"
  "$@" 2>&1 | tee -a "$f"
  local rc="${PIPESTATUS[0]}"
  if [ "$rc" -ne 0 ]; then
    echo "HARD FAIL: $label exit $rc" | tee -a "$f"
    bad=1
  fi
}

# decode <evidence file> <d> <r> <dets> <base>: RTL run, model run, bit-exact compare of pred
# and corr, then of every header beat and the counters (sim/hdr_check.py, SPEC 6.4). Earlier
# outputs of both sides are deleted first, so a failed run never compares stale files.
decode() {
  local f="$1" d="$2" r="$3" dets="$4" base="$5"
  local g="$root/sim/graphs/d${d}_r${r}.edges"
  rm -f "$base".rtl.* "$base".model.*
  step "$f" "sim/run_shot.sh (QEC_D=$d QEC_ROUNDS=$r) $(basename "$dets")" \
    env QEC_D="$d" QEC_ROUNDS="$r" "$root/sim/run_shot.sh" "$dets" "$base.rtl"
  step "$f" "model/qec_model.py --graph $(basename "$g") --dets $(basename "$dets")" \
    "$py" "$root/model/qec_model.py" --graph "$g" --dets "$dets" --out "$base.model"
  step "$f" "model/compare.py rtl model --graph $(basename "$g") --dets $(basename "$dets")" \
    "$py" "$root/model/compare.py" "$base.rtl" "$base.model" --graph "$g" --dets "$dets"
  step "$f" "sim/hdr_check.py rtl model" "$py" "$root/sim/hdr_check.py" "$base.rtl" "$base.model"
}

for cfg in "3 1" "5 1" "3 3"; do
  set -- $cfg
  d="$1" r="$2"
  g="$root/sim/graphs/d${d}_r${r}.edges"
  base="$work/d${d}_r${r}_xall"
  f="$ev/exhaustive_d${d}_r${r}.txt"
  echo "# Exhaustive syndrome sweep d=$d rounds=$r (every detection-event vector), RTL vs model, run $(stamp)" > "$f"
  step "$f" "make_exhaustive.py --graph $(basename "$g") --mode all" \
    "$py" "$here/make_exhaustive.py" --graph "$g" --mode all --out "$base.dets.b8"
  decode "$f" "$d" "$r" "$base.dets.b8" "$base"
  if [ "$d$r" = "31" ]; then
    m="$ev/exhaustive_d3_r1_minweight.txt"
    echo "# d=3 rounds=1 correction weight vs brute-force minimum weight (recorded only, no pass rule), RTL corrections, run $(stamp)" > "$m"
    step "$m" "minweight_d3.py --graph $(basename "$g") --corr $(basename "$base").rtl.corr.01" \
      "$py" "$here/minweight_d3.py" --graph "$g" --corr "$base.rtl.corr.01"
  fi
done

for cfg in "3 1" "5 1" "3 3" "5 5"; do
  set -- $cfg
  d="$1" r="$2"
  w=$(( (d - 1) / 2 ))
  g="$root/sim/graphs/d${d}_r${r}.edges"
  base="$work/d${d}_r${r}_xfaults${w}"
  f="$ev/faults_d${d}_r${r}.txt"
  echo "# Distance fault check d=$d rounds=$r: every set of 1 to W=$w edges, RTL vs model and vs true observable, run $(stamp)" > "$f"
  step "$f" "make_exhaustive.py --graph $(basename "$g") --mode faults --max-weight $w" \
    "$py" "$here/make_exhaustive.py" --graph "$g" --mode faults --max-weight "$w" \
    --out "$base.dets.b8" --obs-out "$base.obs.01"
  decode "$f" "$d" "$r" "$base.dets.b8" "$base"
  for side in rtl model; do
    step "$f" "check_faults.py --pred $(basename "$base").$side.pred.01 --obs $(basename "$base").obs.01" \
      "$py" "$here/check_faults.py" --pred "$base.$side.pred.01" --obs "$base.obs.01"
  done
done

if [ "$bad" -ne 0 ]; then
  echo "run_exhaustive.sh: at least one hard rule failed (see HARD FAIL lines in $ev)" >&2
  exit 1
fi
echo "run_exhaustive.sh: all hard rules pass"
