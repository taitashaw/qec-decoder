"""Timing gate: pass only when a routed timing report meets every constraint.

When the report sits in an OOC run directory (a summary.txt next to it, written by
boards/zcu104/run_ooc.sh), the run must also have ended with 'rc 0'; otherwise the gate
fails with the reason 'run failed', since a failed rerun can leave older reports behind.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vivado_reports


def gate(path: str) -> tuple[bool, str]:
    t = vivado_reports.parse_timing_summary(path)
    reasons = []
    if not t['met']:
        reasons.append('constraints not met')
    if t['wns'] < 0:
        reasons.append('WNS < 0')
    if t['tns'] != 0:
        reasons.append('TNS != 0')
    if t['tns_failing'] != 0:
        reasons.append('setup endpoints failing')
    if t['whs'] < 0:
        reasons.append('WHS < 0')
    if t['ths_failing'] != 0:
        reasons.append('hold endpoints failing')
    summ = os.path.join(os.path.dirname(os.path.abspath(path)), 'summary.txt')
    if os.path.exists(summ):
        import ooc_table
        if not ooc_table.run_ok(summ):
            reasons.append('run failed')
    ok = not reasons
    line = ('TIMING_GATE %s WNS %.3f ns TNS %.3f ns setup failing %d of %d '
            'WHS %.3f ns hold failing %d of %d'
            % ('PASS' if ok else 'FAIL', t['wns'], t['tns'], t['tns_failing'],
               t['tns_total'], t['whs'], t['ths_failing'], t['ths_total']))
    if not ok:
        line += ' ' + ', '.join(reasons)
    return ok, line


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print('usage: timing_gate.py <timing_report.rpt>', file=sys.stderr)
        sys.exit(2)
    ok, line = gate(sys.argv[1])
    print(line)
    sys.exit(0 if ok else 1)
