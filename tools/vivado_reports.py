"""Parsers for Vivado 2025.2 report text and the build_bd.tcl SUMMARY.txt."""
import re

_MET = 'All user specified timing constraints are met.'


def _read(path):
    with open(path, encoding='utf-8', errors='replace') as fh:
        return fh.read()


def _num(s):
    f = float(s)
    return int(f) if f == int(f) and '.' not in s else f


def parse_timing_summary(path: str) -> dict:
    """Read the Design Timing Summary row of a report_timing_summary file."""
    text = _read(path)
    i = text.find('Design Timing Summary')
    row = None
    if i >= 0:
        for line in text[i:].splitlines():
            f = line.split()
            if len(f) == 12:
                try:
                    float(f[0])
                except ValueError:
                    continue
                row = f
                break
    if row is None:
        raise ValueError(f'no Design Timing Summary row in {path}')
    return dict(met=_MET in text,
                wns=float(row[0]), tns=float(row[1]),
                tns_failing=int(row[2]), tns_total=int(row[3]),
                whs=float(row[4]), ths=float(row[5]),
                ths_failing=int(row[6]), ths_total=int(row[7]))


def parse_utilization(path: str) -> dict:
    """Read LUT, FF, BRAM tile, URAM and DSP counts of a report_utilization file."""
    text = _read(path)

    def grab(pat):
        m = re.search(pat, text, re.M)
        if m is None:
            raise ValueError(f'no match for {pat!r} in {path}')
        return m.group(1)

    return dict(lut=int(grab(r'^\| CLB LUTs\*?\s+\|\s+(\d+)')),
                ff=int(grab(r'^\| CLB Registers\s+\|\s+(\d+)')),
                bram=float(grab(r'^\| Block RAM Tile\s+\|\s+([\d.]+)')),
                uram=int(grab(r'^\| URAM\s+\|\s+(\d+)')),
                dsp=int(grab(r'^\| DSPs\s+\|\s+(\d+)')))


def fmax_mhz(period_ns: float, wns_ns: float) -> float:
    return 1000.0 / (period_ns - wns_ns)


def parse_summary(path: str) -> dict:
    """Read SUMMARY.txt as written by build_bd.tcl (label, then value)."""
    vals = {}
    for line in _read(path).splitlines():
        m = re.match(r'^(timing|WNS|TNS|WHS|setup failing|LUT|FF|BRAM tiles|URAM|DSP'
                     r'|clock|bitstream sha256)\s+(.*\S)\s*$', line)
        if m and m.group(1) not in vals:
            vals[m.group(1)] = m.group(2)
    need = ['timing', 'WNS', 'TNS', 'WHS', 'setup failing', 'LUT', 'FF',
            'BRAM tiles', 'URAM', 'DSP', 'clock', 'bitstream sha256']
    missing = [k for k in need if k not in vals]
    if missing:
        raise ValueError(f'SUMMARY label(s) missing in {path}: {", ".join(missing)}')
    ns = lambda s: float(s.replace(' ns', '').strip())
    mf = re.match(r'(\d+) of (\d+) endpoints', vals['setup failing'])
    if mf is None:
        raise ValueError(f'bad setup failing line in {path}')
    return dict(met=vals['timing'] == 'all user specified timing constraints are met',
                wns=ns(vals['WNS']), tns=ns(vals['TNS']), whs=ns(vals['WHS']),
                setup_failing=int(mf.group(1)), endpoints=int(mf.group(2)),
                lut=int(vals['LUT']), ff=int(vals['FF']),
                bram=_num(vals['BRAM tiles']), uram=int(vals['URAM']),
                dsp=int(vals['DSP']), clock=vals['clock'],
                sha256=vals['bitstream sha256'])
