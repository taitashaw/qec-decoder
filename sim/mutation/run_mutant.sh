#!/usr/bin/env bash
# run_mutant.sh <name> <rtl_file_rel> <line> <old_text> <new_text>
# Mutation test on a scratch copy. rtl/ in the tree is never edited.
#  1. Checks that line <line> of <rtl_file_rel> holds <old_text> exactly once (else exit 2).
#  2. Copies rtl/ to build/mutant/<name>/rtl, replaces <old_text> with <new_text> on that line
#     (Python, literal text), records the diff in build/evidence/mutant_<name>_diff.txt.
#  3. With QEC_RTL_DIR=build/mutant/<name>/rtl and QEC_OBJ_ROOT=build/mutant/<name>/obj/ runs:
#       compare_mutant_<name>.txt      regression shots shots/d{3,5,7}_r1_p0500_s1 and
#                                      shots/d3_r3_p0300_s1 RTL vs model
#                                      (model/compare.py --graph --dets, then
#                                      sim/hdr_check.py: header beats and counters)
#       exhaustive_on_mutant_<name>.txt  d3_r1 and d5_r1 'all' sweeps RTL vs model (same compare)
#       selftest_on_mutant_<name>.txt  sim/selftest/check_selftests.py --randreset
#       faults_on_mutant_<name>.txt    d3_r1 and d5_r1 fault sweeps (check_faults.py on the RTL)
#  4. Writes build/evidence/mutant_<name>_summary.txt with CAUGHT_BY compare|invariant|selftest|
#     faults: yes|no and a last line MUTANT CAUGHT (exit 0, compare caught it) or
#     MUTANT NOT CAUGHT (exit 1). A run that cannot be read ends with MUTANT RUN ERROR (exit 3):
#     an RTL run with no ID line (build failure), a self-test run with no TOTAL line (or a
#     nonzero exit with fail = 0), a fault check with neither a FAULTS line nor the short-pred
#     message. Bad arguments: exit 2.
#   CAUGHT_BY compare has four kinds, each named on a "compare catch" line: a bit-exact pred or
#     corr difference (MISMATCH with fail > 0), a hang (RTL answered fewer shots than the model),
#     a header difference (sim/hdr_check.py 'HDR <tag> MISMATCH' with fail > 0) or a counter
#     difference ('COUNTERS <tag> MISMATCH'). A compare that starts but prints neither a MATCH
#     nor a MISMATCH line is a run error; so is a header check with no result after a full RTL
#     run (rules: classify_header in classify.sh).
# Catch rules for the self-test and fault steps: sim/mutation/classify.sh.
# Env: QEC_MUT_SEEDS (default "1"): regression shot seeds; seeds 2 and 3 are kept for extra shots.
#   QEC_EVIDENCE_DIR (default build/evidence): folder for the evidence files of this run.
set -euo pipefail
if [ "$#" -ne 5 ]; then
  echo "usage: run_mutant.sh <name> <rtl_file_rel> <line> <old_text> <new_text>" >&2
  exit 2
fi
name="$1" file="$2" line="$3" old="$4" new="$5"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"
py="$root/.venv/bin/python"
# shellcheck source=classify.sh
. "$here/classify.sh"
if ! [[ "$name" =~ ^[A-Za-z0-9_]+$ ]]; then
  echo "run_mutant.sh: name '$name' must be letters, digits and _" >&2
  exit 2
fi
case "$file" in
  rtl/*) ;;
  *) echo "run_mutant.sh: '$file' is not under rtl/" >&2; exit 2 ;;
esac
if [ ! -f "$root/$file" ]; then
  echo "run_mutant.sh: no file $file" >&2
  exit 2
fi

# mutate <src> <line> <old> <new> [dst]: exit 2 unless the line holds old exactly once; with dst,
# write src to dst with that one replacement (text kept literal, line endings kept).
mutate() {
  "$py" -I - "$@" <<'PY'
import sys
src, n, old, new = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
dst = sys.argv[5] if len(sys.argv) > 5 else None
with open(src, encoding="utf-8", newline="") as f:
    lines = f.read().splitlines(keepends=True)
i = int(n) - 1 if n.isdigit() else -1
if not (0 <= i < len(lines)) or lines[i].count(old) != 1 or old == "":
    sys.exit(2)
if dst:
    lines[i] = lines[i].replace(old, new)
    with open(dst, "w", encoding="utf-8", newline="") as f:
        f.write("".join(lines))
PY
}

if ! mutate "$root/$file" "$line" "$old" "$new"; then
  echo "run_mutant.sh: line $line of $file does not contain '$old' exactly once" >&2
  exit 2
fi

stamp() { TZ=Etc/GMT+8 date '+%Y-%m-%d %H:%M PST'; }
work="$root/build/mutant/$name"
ev="${QEC_EVIDENCE_DIR:-$root/build/evidence}"
rm -rf "$work"
mkdir -p "$work/obj" "$work/run" "$ev"
cp -r "$root/rtl" "$work/rtl"
mutate "$root/$file" "$line" "$old" "$new" "$work/$file"

head_line="'$old' to '$new'. Scratch copy, $(stamp)"
{
  echo "# Mutation: $file line $line, $head_line"
  diff -u --label "$file" --label "build/mutant/$name/$file" "$root/$file" "$work/$file" || true
} > "$ev/mutant_${name}_diff.txt"

export QEC_RTL_DIR="$work/rtl"
export QEC_OBJ_ROOT="$work/obj/"
export QEC_SELFTEST_OUT="$work/selftest"

f_cmp="$ev/compare_mutant_${name}.txt"
f_exh="$ev/exhaustive_on_mutant_${name}.txt"
f_sel="$ev/selftest_on_mutant_${name}.txt"
f_flt="$ev/faults_on_mutant_${name}.txt"
summary=()
cmp_kind=()
c_cmp=no c_inv=no c_sel=no c_flt=no err=0

# step <evidence file> <label> <command...>: run, append the output to the evidence file and
# stdout. Sets out (the output) and rc (the exit code).
step() {
  local f="$1" label="$2"
  shift 2
  echo "\$ $label" | tee -a "$f"
  rc=0
  out="$("$@" 2>&1 < /dev/null)" || rc=$?
  out="${out//"$root/"/}"   # paths in evidence relative to the project root
  printf '%s\n' "$out" | tee -a "$f"
  echo "(exit $rc)" | tee -a "$f"
}

# decode <evidence file> <d> <r> <dets> <base> <tag>: RTL run, model run, compare with invariant.
decode() {
  local f="$1" d="$2" r="$3" dets="$4" base="$5" tag="$6"
  local g="$root/sim/graphs/d${d}_r${r}.edges"
  rtl_run "$f" "$d" "$r" "$dets" "$base" "$tag" || return 0
  step "$f" "model/qec_model.py --graph $(basename "$g") --dets $(basename "$dets")" \
    "$py" "$root/model/qec_model.py" --graph "$g" --dets "$dets" --out "$base.model"
  step "$f" "model/compare.py rtl model --graph $(basename "$g") --dets $(basename "$dets")" \
    "$py" "$root/model/compare.py" "$base.rtl" "$base.model" --graph "$g" --dets "$dets"
  local last inv
  last="$(printf '%s\n' "$out" | grep -E '^(MATCH|MISMATCH): ' | tail -1 || true)"
  inv="$(printf '%s\n' "$out" | grep -E '^INVARIANT ' | tail -1 || true)"
  summary+=("compare $tag: ${last:-no result line}; ${inv:-no invariant line}")
  if [ -z "$last" ]; then
    summary+=("ERROR compare $tag: no MATCH or MISMATCH line (exit $rc)")
    err=1
  fi
  if [[ "$last" =~ ^MISMATCH:\ [0-9]+\ shots,\ ([0-9]+)\ fail$ ]] && [ "${BASH_REMATCH[1]}" -gt 0 ]; then
    c_cmp=yes
    cmp_kind+=("$tag: bit-exact difference in ${BASH_REMATCH[1]} shot(s)")
  fi
  # A mutant that stops answering gives fewer RTL shots than the model decoded: also a catch.
  local short hang=0
  short="$(printf '%s\n' "$out" | grep -E '^ERROR shot counts differ: A [0-9]+, B [0-9]+$' | head -1 || true)"
  if [[ "$short" =~ A\ ([0-9]+),\ B\ ([0-9]+)$ ]] && [ "${BASH_REMATCH[1]}" -lt "${BASH_REMATCH[2]}" ]; then
    c_cmp=yes hang=1
    cmp_kind+=("$tag: RTL gave no result for shot ${BASH_REMATCH[1]} (model decoded ${BASH_REMATCH[2]})")
  fi
  # Only a counted failure is an invariant catch ('?' means the counts could not be checked).
  if [[ "$inv" =~ ^INVARIANT\ A\ fail=([0-9]+)\  ]] && [ "${BASH_REMATCH[1]}" -gt 0 ]; then
    c_inv=yes
  fi
  # Header beats and counters (SPEC 6.4, 0.8), as in sim/regress.sh and run_exhaustive.sh: a
  # header-only mutant (SEQ, NUM_EVENTS, reserved bits) shows up here and nowhere else.
  step "$f" "sim/hdr_check.py rtl model --name $tag" \
    "$py" "$root/sim/hdr_check.py" "$base.rtl" "$base.model" --name "$tag"
  classify_header "$out" "$rc" "$tag" "$hang"
}

# rtl_run <evidence file> <d> <r> <dets> <base> <tag>: mutant RTL run. The testbench's always-on
# invariant counts toward CAUGHT_BY invariant. A testbench that stops early (for example
# 'result timeout': the mutant core never answers a shot) leaves the shots it got; missing
# .pred.01 and .corr.01 become empty files so the compare reports the short count. Returns 1
# (and flags a run error) only when the simulator never started (no ID line: build failure).
rtl_run() {
  local f="$1" d="$2" r="$3" dets="$4" base="$5" tag="$6"
  step "$f" "sim/run_shot.sh (QEC_D=$d QEC_ROUNDS=$r, mutant RTL) $(basename "$dets")" \
    env QEC_D="$d" QEC_ROUNDS="$r" "$root/sim/run_shot.sh" "$dets" "$base.rtl"
  # here-string, not a pipe: grep -q stops at the first match, and under pipefail the printf of
  # a long output (one tb_qec HEADER line per shot) then dies of SIGPIPE and fails the test.
  if ! grep -qE '^ID 0x' <<< "$out"; then
    summary+=("ERROR $tag: simulator did not start (exit $rc)")
    err=1
    return 1
  fi
  touch "$base.rtl.pred.01" "$base.rtl.corr.01"
  local tb
  tb="$(printf '%s\n' "$out" | grep -E '^(done |tb_qec: FATAL: )' | tail -1 || true)"
  summary+=("testbench $tag: ${tb:-no done line}, $(wc -l < "$base.rtl.pred.01") shot(s) out (exit $rc)")
  if [[ "$tb" =~ ,\ ([0-9]+)\ invariant\ failure ]] && [ "${BASH_REMATCH[1]}" -gt 0 ]; then
    c_inv=yes
  fi
  return 0
}

# Regression shots vs model.
echo "# Mutant $name regression shots, RTL vs model: $file line $line, $head_line" > "$f_cmp"
for seed in ${QEC_MUT_SEEDS:-1}; do
  # d = 7 tells apart grow_internal (SPEC 4.12 item 2), which no d3 or d5_r1 input does
  for d in 3 5 7; do
    b="d${d}_r1_p0500_s${seed}"
    if [ ! -s "$root/shots/$b.dets.b8" ]; then
      step "$f_cmp" "tools/gen_shots.py --d $d --rounds 1 --p 0.05 --shots 10000 --seed $seed" \
        "$py" "$root/tools/gen_shots.py" --d "$d" --rounds 1 --p 0.05 --shots 10000 \
        --seed "$seed" --outdir "$root/shots"
    fi
    decode "$f_cmp" "$d" 1 "$root/shots/$b.dets.b8" "$work/run/$b" "$b"
  done
  # ROUNDS > 1: the time edges (phenomenological graph)
  b="d3_r3_p0300_s${seed}"
  if [ ! -s "$root/shots/$b.dets.b8" ]; then
    step "$f_cmp" "tools/gen_shots.py --d 3 --rounds 3 --p 0.03 --shots 10000 --seed $seed" \
      "$py" "$root/tools/gen_shots.py" --d 3 --rounds 3 --p 0.03 --shots 10000 \
      --seed "$seed" --outdir "$root/shots"
  fi
  decode "$f_cmp" 3 3 "$root/shots/$b.dets.b8" "$work/run/$b" "$b"
done

# d3_r1 and d5_r1 exhaustive 'all' sweeps vs model (d5_r1 tells apart what d3 cannot, for
# example the leftover merge parents of SPEC 4.12).
echo "# Mutant $name d3_r1 and d5_r1 exhaustive sweeps, RTL vs model: $file line $line, $head_line" > "$f_exh"
for d in 3 5; do
  step "$f_exh" "make_exhaustive.py --graph d${d}_r1.edges --mode all" \
    "$py" "$root/sim/exhaustive/make_exhaustive.py" --graph "$root/sim/graphs/d${d}_r1.edges" \
    --mode all --out "$work/run/d${d}_r1_xall.dets.b8"
  decode "$f_exh" "$d" 1 "$work/run/d${d}_r1_xall.dets.b8" "$work/run/d${d}_r1_xall" "d${d}_r1_xall"
done

# Hand self-tests.
echo "# Mutant $name hand self-tests: $file line $line, $head_line" > "$f_sel"
step "$f_sel" "sim/selftest/check_selftests.py --randreset (mutant RTL)" \
  "$py" "$root/sim/selftest/check_selftests.py" --randreset
classify_selftest "$out" "$rc"

# Distance fault sweeps, RTL prediction vs true observable.
echo "# Mutant $name distance fault sweeps: $file line $line, $head_line" > "$f_flt"
for d in 3 5; do
  w=$(( (d - 1) / 2 ))
  g="$root/sim/graphs/d${d}_r1.edges"
  base="$work/run/d${d}_r1_xfaults${w}"
  step "$f_flt" "make_exhaustive.py --graph d${d}_r1.edges --mode faults --max-weight $w" \
    "$py" "$root/sim/exhaustive/make_exhaustive.py" --graph "$g" --mode faults --max-weight "$w" \
    --out "$base.dets.b8" --obs-out "$base.obs.01"
  rtl_run "$f_flt" "$d" 1 "$base.dets.b8" "$base" "d${d}_r1_xfaults${w}" || continue
  step "$f_flt" "check_faults.py --pred $(basename "$base").rtl.pred.01 --obs $(basename "$base").obs.01" \
    "$py" "$root/sim/exhaustive/check_faults.py" --pred "$base.rtl.pred.01" --obs "$base.obs.01"
  classify_faults "$out" "$rc" "d${d}_r1"
done

s="$ev/mutant_${name}_summary.txt"
{
  echo "# Mutant $name: $file line $line, $head_line"
  printf '%s\n' "${summary[@]}"
  for k in "${cmp_kind[@]}"; do echo "compare catch $k"; done
  echo "CAUGHT_BY compare: $c_cmp"
  echo "CAUGHT_BY invariant: $c_inv"
  echo "CAUGHT_BY selftest: $c_sel"
  echo "CAUGHT_BY faults: $c_flt"
  if [ "$err" -ne 0 ]; then
    echo "MUTANT RUN ERROR"
  elif [ "$c_cmp" = yes ]; then
    echo "MUTANT CAUGHT"
  else
    echo "MUTANT NOT CAUGHT"
  fi
} > "$s"
cat "$s"
if [ "$err" -ne 0 ]; then exit 3; fi
if [ "$c_cmp" = yes ]; then exit 0; fi
exit 1
