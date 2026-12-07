# classify.sh: catch rules for run_mutant.sh. Sourced, not run.
# Each function reads the step output and exit code and updates the caller's variables:
#   summary (array), c_sel, c_flt, err.
# sim/tests/test_mutation.py sources this file to test every branch without an RTL build.

# classify_selftest <out> <rc>: only a TOTAL line with fail > 0 is a catch. A nonzero exit
# without it (script crash, missing venv, build error), or no TOTAL line at all, is a run
# error, never a catch.
classify_selftest() {
  local out="$1" rc="$2" tot
  tot="$(printf '%s\n' "$out" | grep -E '^TOTAL [0-9]+: [0-9]+ pass, [0-9]+ fail$' | tail -1 || true)"
  summary+=("selftest: ${tot:-no TOTAL line} (exit $rc)")
  if [[ "$tot" =~ ,\ ([0-9]+)\ fail$ ]] && [ "${BASH_REMATCH[1]}" -gt 0 ]; then
    c_sel=yes
  elif [ "$rc" -ne 0 ] || [ -z "$tot" ]; then
    summary+=("ERROR selftest: no TOTAL line with fail > 0 to explain exit $rc")
    err=1
  fi
}

# classify_faults <out> <rc> <tag>: a catch is FAULTS logical_fail > 0, or the short-pred
# message with at least one RTL shot (the mutant answered fewer shots than the sweep holds).
# A 0-shot pred file, any other nonzero exit or a missing line is a run error.
classify_faults() {
  local out="$1" rc="$2" tag="$3" fl
  fl="$(printf '%s\n' "$out" | grep -E '^(FAULTS |check_faults.py: )' | tail -1 || true)"
  summary+=("faults $tag: ${fl:-no FAULTS line} (exit $rc)")
  if [[ "$fl" =~ ^FAULTS\ shots=[0-9]+\ logical_fail=([0-9]+)$ ]]; then
    if [ "${BASH_REMATCH[1]}" -gt 0 ]; then
      c_flt=yes
    elif [ "$rc" -ne 0 ]; then
      summary+=("ERROR faults $tag: logical_fail=0 but exit $rc"); err=1
    fi
  elif [[ "$fl" =~ ^check_faults\.py:\ .*\.rtl\.pred\.01\ has\ ([0-9]+)\ shots,\ .*\.obs\.01\ has\ ([0-9]+)$ ]] \
       && [ "${BASH_REMATCH[1]}" -lt "${BASH_REMATCH[2]}" ]; then
    if [ "${BASH_REMATCH[1]}" -eq 0 ]; then
      # no shot at all: a tool error (or a hang before the first result), never a catch
      summary+=("ERROR faults $tag: RTL gave 0 shots, a tool error, not a catch"); err=1
    else
      c_flt=yes
    fi
  else
    summary+=("ERROR faults $tag: no FAULTS line or short-pred message to explain exit $rc"); err=1
  fi
}

# classify_header <out> <rc> <tag> <hang>: rules for the sim/hdr_check.py step after each compare
# (SPEC 6.4 header beats and SPEC 0.8 counters). Updates c_cmp and cmp_kind as well.
#   'HDR <tag> MISMATCH: <n> shots, <k> fail' with k > 0 is a compare catch (a header difference:
#   SEQ, NUM_EVENTS, LEN_ERR, OVERFLOW, PRED_OBS0 or the reserved bits).
#   Each 'COUNTERS <tag> MISMATCH <reg> rtl=<a> model=<b>' line is a compare catch (a counter
#   difference).
#   No HDR summary line or no COUNTERS line is a run error, unless <hang> is 1: then the pred and
#   corr compare already found that the RTL answered fewer shots (the testbench stopped before
#   it wrote .res.bin and .json), and the missing header result is expected. All MATCH with a
#   nonzero exit is a run error too, and so is a MISMATCH with 0 failing
#   shots and no counter difference when the RTL run was not short.
classify_header() {
  local out="$1" rc="$2" tag="$3" hang="$4" hl cl ln bad=0 hit=0
  hl="$(printf '%s\n' "$out" | grep -E '^HDR [^ ]+ (MATCH|MISMATCH): [0-9]+ shots, [0-9]+ fail$' | tail -1 || true)"
  cl="$(printf '%s\n' "$out" | grep -E '^COUNTERS [^ ]+ (MATCH$|MISMATCH )' || true)"
  summary+=("header $tag: ${hl:-no HDR line}; $(printf '%s' "${cl:-no COUNTERS line}" | paste -sd ';' | sed 's/;/; /g') (exit $rc)")
  if [[ "$hl" =~ ^HDR\ [^\ ]+\ MISMATCH:\ [0-9]+\ shots,\ ([0-9]+)\ fail$ ]]; then
    bad=1
    if [ "${BASH_REMATCH[1]}" -gt 0 ]; then
      c_cmp=yes hit=1
      cmp_kind+=("$tag: header difference in ${BASH_REMATCH[1]} shot(s)")
    fi
  fi
  while IFS= read -r ln; do
    if [[ "$ln" =~ ^COUNTERS\ [^\ ]+\ MISMATCH\ (.+)$ ]]; then
      bad=1 hit=1
      c_cmp=yes
      cmp_kind+=("$tag: counter difference ${BASH_REMATCH[1]}")
    fi
  done <<< "$cl"
  if [ -z "$hl" ] || [ -z "$cl" ]; then
    if [ "$hang" = 1 ]; then
      summary+=("header $tag: no header result, expected after the short RTL run")
    else
      summary+=("ERROR header $tag: no HDR summary or COUNTERS line (exit $rc)")
      err=1
    fi
  elif [ "$bad" -eq 0 ] && [ "$rc" -ne 0 ]; then
    summary+=("ERROR header $tag: all MATCH but exit $rc")
    err=1
  elif [ "$bad" -eq 1 ] && [ "$hit" -eq 0 ] && [ "$hang" != 1 ]; then
    summary+=("ERROR header $tag: MISMATCH with 0 failing shots and no short RTL run")
    err=1
  fi
}
