#!/usr/bin/env python3
"""cmp_vcd_rows.py: compare every signal of two integ VCD files and list the ones that moved.

Usage: cmp_vcd_rows.py OLD.vcd NEW.vcd
Both files come from view_integ.tcl (INTEG_MODE=log), so they hold the same wave rows. For each
signal (full scope path) the script compares the lists of (time in ps, value) changes. It prints
one line per signal, SAME or DIFF, and for a DIFF the windows where the signal is 1 in each file.
The last line is "SUMMARY <n> signals, <s> same, <d> differ". Python standard library only.
"""
import sys


def parse(path):
    ids = {}          # code -> list of full names
    scope = []
    changes = {}      # full name -> list of (t, v)
    t = 0
    tscale_ps = 1
    in_defs = True
    with open(path) as f:
        toks = f.read().split()
    i = 0
    n = len(toks)
    while i < n:
        tok = toks[i]
        if in_defs:
            if tok == '$timescale':
                j = i + 1
                ts = ''
                while toks[j] != '$end':
                    ts += toks[j]
                    j += 1
                unit = {'fs': 1e-3, 'ps': 1, 'ns': 1e3, 'us': 1e6}
                num = ''.join(c for c in ts if c.isdigit()) or '1'
                u = ts[len(num):]
                tscale_ps = int(num) * unit[u]
                i = j + 1
                continue
            if tok == '$scope':
                scope.append(toks[i + 2])
                i += 4
                continue
            if tok == '$upscope':
                scope.pop()
                i += 2
                continue
            if tok == '$var':
                code = toks[i + 3]
                name = toks[i + 4]
                j = i + 5
                while toks[j] != '$end':
                    name += toks[j] if toks[j].startswith('[') else ''
                    j += 1
                full = '/' + '/'.join(scope + [name])
                ids.setdefault(code, []).append(full)
                changes[full] = []
                i = j + 1
                continue
            if tok == '$enddefinitions':
                in_defs = False
                i += 2
                continue
            i += 1
            continue
        if tok.startswith('#'):
            t = int(tok[1:]) * tscale_ps
            i += 1
            continue
        if tok in ('$dumpvars', '$end', '$dumpall', '$dumpon', '$dumpoff'):
            i += 1
            continue
        if tok[0] in 'bBrR':
            val = tok[1:]
            code = toks[i + 1]
            i += 2
        else:
            val = tok[0]
            code = tok[1:]
            i += 1
        for full in ids.get(code, []):
            ch = changes[full]
            if ch and ch[-1][1] == val:
                continue
            if ch and ch[-1][0] == t:
                ch[-1] = (t, val)
            else:
                ch.append((t, val))
    return changes


def windows(ch):
    out = []
    start = None
    for t, v in ch:
        if v == '1' and start is None:
            start = t
        elif v != '1' and start is not None:
            out.append((start, t))
            start = None
    if start is not None:
        out.append((start, None))
    return out


def fmt(w):
    return ', '.join('%.3f to %s ns' % (a / 1000.0, '%.3f' % (b / 1000.0) if b is not None else 'end')
                     for a, b in w)


def main():
    old = parse(sys.argv[1])
    new = parse(sys.argv[2])
    print('# cmp_vcd_rows.py')
    print('# old %s' % sys.argv[1])
    print('# new %s' % sys.argv[2])
    names = sorted(set(old) | set(new))
    ndiff = 0
    for nm in names:
        a = old.get(nm)
        b = new.get(nm)
        if a is None or b is None:
            print('ONLY %s in %s' % (nm, 'new' if a is None else 'old'))
            ndiff += 1
            continue
        if a == b:
            print('SAME %s (%d changes)' % (nm, len(a)))
        else:
            ndiff += 1
            print('DIFF %s (%d changes old, %d new)' % (nm, len(a), len(b)))
            print('     old high windows: %s' % fmt(windows(a)))
            print('     new high windows: %s' % fmt(windows(b)))
    print('SUMMARY %d signals, %d same, %d differ' % (len(names), len(names) - ndiff, ndiff))


if __name__ == '__main__':
    main()
