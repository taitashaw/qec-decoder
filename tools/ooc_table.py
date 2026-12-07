#!/usr/bin/env python3
"""Markdown table of OOC resources and fmax across code distance.

Usage: python3 tools/ooc_table.py OOC_ROOT
Reads OOC_ROOT/d<D>_r<R>/{summary.txt,timing_route.rpt,util_route.rpt}.
A run whose summary.txt has no 'rc 0' line (run_ooc.sh appends the Vivado exit code) shows
'run failed' in the met column, whatever its reports say.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vivado_reports as vr  # noqa: E402

HEADER = ['D', 'rounds', 'clock (MHz)', 'WNS (ns)', 'TNS (ns)', 'setup failing',
          'WHS (ns)', 'met', 'fmax (MHz)', 'LUT', 'FF', 'BRAM tiles', 'URAM', 'DSP']


def _summary(path):
    vals = {}
    if os.path.exists(path):
        with open(path, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                f = line.split()
                if len(f) >= 2 and (f[0] not in vals or f[0] == 'rc'):
                    vals[f[0]] = f[1]
    return vals


def run_ok(summary_path: str) -> bool:
    """True when the last 'rc <n>' line of an OOC summary.txt says 0."""
    return _summary(summary_path).get('rc') == '0'


def _row(path, name):
    m = re.match(r'^d(\d+)_r(\d+)$', name)
    s = _summary(os.path.join(path, 'summary.txt'))
    d = int(s.get('D', m.group(1) if m else 0))
    r = int(s.get('ROUNDS', m.group(2) if m else 0))
    timing = os.path.join(path, 'timing_route.rpt')
    util = os.path.join(path, 'util_route.rpt')
    if not (os.path.exists(timing) and os.path.exists(util) and 'CLK_NS' in s):
        status = 'run failed' if s.get('rc', '0') != '0' else 'run missing'
        return d, r, [str(d), str(r), 'n/a', 'n/a', 'n/a', 'n/a', 'n/a',
                      status, 'n/a', 'n/a', 'n/a', 'n/a', 'n/a', 'n/a']
    clk_ns = float(s['CLK_NS'])
    t = vr.parse_timing_summary(timing)
    u = vr.parse_utilization(util)
    return d, r, [str(d), str(r), f'{1000.0 / clk_ns:.1f}', f"{t['wns']:.3f}",
                  f"{t['tns']:.3f}", f"{t['tns_failing']} of {t['tns_total']}",
                  f"{t['whs']:.3f}",
                  ('yes' if t['met'] else 'NO') if s.get('rc') == '0' else 'run failed',
                  f"{vr.fmax_mhz(clk_ns, t['wns']):.1f}", str(u['lut']), str(u['ff']),
                  f"{u['bram']:g}", str(u['uram']), str(u['dsp'])]


def rows(ooc_root: str) -> list:
    found = []
    for name in os.listdir(ooc_root):
        p = os.path.join(ooc_root, name)
        if os.path.isdir(p) and re.match(r'^d\d+_r\d+$', name):
            found.append(_row(p, name))
    found.sort(key=lambda x: (x[1] != 1, x[0], x[1]))
    return [x[2] for x in found]


def main(argv):
    if len(argv) != 2:
        print('usage: ooc_table.py OOC_ROOT', file=sys.stderr)
        return 2
    print('| ' + ' | '.join(HEADER) + ' |')
    print('|' + '---|' * len(HEADER))
    for r in rows(argv[1]):
        print('| ' + ' | '.join(r) + ' |')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
