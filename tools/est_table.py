#!/usr/bin/env python3
"""Estimate versus measured table and the D = 13 gate.

All est() values are estimates scaled from Helios (arXiv 2406.08491 Table 1).

Usage: python3 tools/est_table.py OOC_ROOT
Prints the compare() table, then one line: D13_GO yes, D13_GO no (...) or D13_GO n/a.
"""
import math
import os
import sys
from fractions import Fraction

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ooc_table  # noqa: E402

# d: (LUT, regs, fmax MHz). Helios, phenomenological noise, XCVU29P.
# Source: Liyanage et al., arXiv 2406.08491 v2, Table 1, https://arxiv.org/abs/2406.08491
HELIOS = {3: (970, 528, 260), 5: (6425, 2425, 220), 9: (52111, 13754, 175),
          13: (165718, 47211, 140), 17: (448314, 122028, 125), 21: (898715, 238939, 100)}

LIMIT_LUT = 161280  # 70% of 230,400 CLB LUTs on the XCZU7EV
MODES = ('cc', 'phen')


def _nz(d):
    return (d * d - 1) // 2


def _round_half_up(x):
    return math.floor(Fraction(x) + Fraction(1, 2))


def _per_pe(d):
    """(LUT per PE, regs per PE, fmax) as Fractions, exact at a table d, linear in d between."""
    def at(k):
        lut, reg, fmax = HELIOS[k]
        return Fraction(lut, k * _nz(k)), Fraction(reg, k * _nz(k)), Fraction(fmax)
    if d in HELIOS:
        return at(d)
    keys = sorted(HELIOS)
    lo = max(k for k in keys if k < d)
    hi = min(k for k in keys if k > d)
    a, b = at(lo), at(hi)
    t = Fraction(d - lo, hi - lo)
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def est(mode: str, d: int) -> dict:
    if mode not in MODES:
        raise ValueError(f'mode must be cc or phen, got {mode!r}')
    if d < 3 or d % 2 == 0 or d > 21:
        raise ValueError(f'd must be odd, 3 to 21, got {d}')
    nz = _nz(d)
    if mode == 'cc':
        v, nedge = nz, d * d
    else:
        v, nedge = (d + 1) * nz, (d + 1) * d * d + d * nz
    lut_pe, reg_pe, fmax = _per_pe(d)
    return dict(v=v, nedge=nedge,
                lut=_round_half_up(v * lut_pe) + 1500 + v + nedge,
                ff=_round_half_up(v * reg_pe) + 900 + v + nedge,
                bram=0, dsp=0, cyc_bound=(d + 1) * (3 * v + 2),
                fmax_helios_mhz=float(fmax))


def _ratio(meas, estimate):
    return 'n/a' if meas == 'n/a' else f'{int(meas) / estimate:.2f}'


def compare(rows: list) -> list:
    out = ['| D | rounds | LUT est | LUT meas | LUT ratio | FF est | FF meas | FF ratio '
           '| fmax Helios (MHz) | fmax meas (MHz) | DSP | flag |',
           '|' + '---|' * 12]
    for r in rows:
        d, rounds = int(r[0]), int(r[1])
        e = est('cc' if rounds == 1 else 'phen', d)
        lut_m, ff_m, fmax_m, dsp = r[9], r[10], r[8], r[13]
        flags = []
        if d >= 7 and lut_m != 'n/a':
            ratio = int(lut_m) / e['lut']
            if ratio < 0.50 or ratio > 2.00:
                flags.append('ESTIMATE_MISS')
        if dsp not in ('0', 'n/a'):
            flags.append('DSP_NONZERO')
        out.append(f"| {d} | {rounds} | {e['lut']} | {lut_m} | {_ratio(lut_m, e['lut'])} "
                   f"| {e['ff']} | {ff_m} | {_ratio(ff_m, e['ff'])} "
                   f"| {e['fmax_helios_mhz']:.1f} | {fmax_m} | {dsp} "
                   f"| {', '.join(flags) if flags else 'ok'} |")
    return out


def d13_go(lut_d11_phen: int) -> bool:
    return lut_d11_phen * est('phen', 13)['lut'] <= LIMIT_LUT * est('phen', 11)['lut']


def main(argv):
    if len(argv) != 2:
        print('usage: est_table.py OOC_ROOT', file=sys.stderr)
        return 2
    rows = ooc_table.rows(argv[1])
    print('\n'.join(compare(rows)))
    d11 = [r for r in rows if r[0] == '11' and r[1] == '11' and r[9] != 'n/a']
    if not d11:
        print('D13_GO n/a')
    else:
        lut = int(d11[0][9])
        limit = LIMIT_LUT * est('phen', 11)['lut'] // est('phen', 13)['lut']
        print('D13_GO yes' if d13_go(lut) else f'D13_GO no (D11 phen LUT {lut}, limit {limit})')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
