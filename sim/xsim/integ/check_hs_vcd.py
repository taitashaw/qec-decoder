#!/usr/bin/env python3
"""check_hs_vcd.py: check the handshake rows of tb_integ.sv in the VCD of a run.

Rows and the stream each one watches (scope tb_integ):
  mon_dma_tlast_hs   mm2s_tvalid, mm2s_tready, mm2s_tlast                 expected windows 1
  mon_qec_tlast_hs   qec.s_axis_tvalid, qec.s_axis_tready, qec.s_axis_tlast  expected windows K
  mon_s2mm_tlast_hs  qec.m_axis_tvalid, qec.m_axis_tready, qec.m_axis_tlast  expected windows 1

An accepting edge is a rising edge of aclk where TVALID, TREADY and TLAST are all 1 just before
the edge (their last values at an earlier time stamp). A window is a time span where the row is 1.
For each row the script checks:
  count    the number of windows equals the expected count
  contain  every window [start, end] holds at least one accepting edge
  cover    every accepting edge lies in a window
  rule     the row changes only at rising edges of aclk, and its value after each rising edge
           equals "that edge accepts a beat with TLAST" (1 for one clock cycle after the edge)
The last line is "HS_CHECK PASS <tag>: ..." or "HS_CHECK FAIL <tag>: ...". Exit status 0 on PASS.

Usage: check_hs_vcd.py <file.vcd> [--k 4] [--tag d5_r5]
"""
import argparse
import bisect
import sys

ROWS = [
    # row, tvalid, tready, tlast, expected windows (None = K)
    ("mon_dma_tlast_hs", "tb_integ.mm2s_tvalid", "tb_integ.mm2s_tready",
     "tb_integ.mm2s_tlast", 1),
    ("mon_qec_tlast_hs", "tb_integ.qec.s_axis_tvalid", "tb_integ.qec.s_axis_tready",
     "tb_integ.qec.s_axis_tlast", None),
    ("mon_s2mm_tlast_hs", "tb_integ.qec.m_axis_tvalid", "tb_integ.qec.m_axis_tready",
     "tb_integ.qec.m_axis_tlast", 1),
]


def read_vcd(path):
    """Return (names: full name -> code, changes: code -> [(time_ps, value)], end_time)."""
    names = {}
    changes = {}
    scope = []
    t = 0
    in_defs = True
    with open(path) as f:
        toks = f.read().split()
    i = 0
    n = len(toks)
    while i < n:
        tok = toks[i]
        if in_defs:
            if tok == "$scope":
                scope.append(toks[i + 2])
                i += 4
                continue
            if tok == "$upscope":
                scope.pop()
                i += 2
                continue
            if tok == "$var":
                code, name = toks[i + 3], toks[i + 4]
                names[".".join(scope + [name])] = code
                changes.setdefault(code, [])
                j = i
                while toks[j] != "$end":
                    j += 1
                i = j + 1
                continue
            if tok == "$enddefinitions":
                in_defs = False
                i += 2
                continue
            i += 1
            continue
        if tok in ("$dumpvars", "$end", "$dumpall", "$dumpon", "$dumpoff"):
            i += 1
            continue
        c0 = tok[0]
        if c0 == "#":
            t = int(tok[1:])
        elif c0 in "01xzXZ":
            code = tok[1:]
            if code in changes:
                lst = changes[code]
                if lst and lst[-1][0] == t:
                    lst[-1] = (t, c0.lower())
                else:
                    lst.append((t, c0.lower()))
        elif c0 in "bBrR":
            code = toks[i + 1]
            val = tok[1:].lower()
            if code in changes:
                lst = changes[code]
                if lst and lst[-1][0] == t:
                    lst[-1] = (t, val)
                else:
                    lst.append((t, val))
            i += 2
            continue
        i += 1
    return names, changes, t


class Sig:
    def __init__(self, name, lst):
        self.name = name
        self.times = [c[0] for c in lst]
        self.vals = [c[1] for c in lst]

    def before(self, t):
        """Value after every change at a time stamp earlier than t."""
        k = bisect.bisect_left(self.times, t) - 1
        return self.vals[k] if k >= 0 else "x"

    def at(self, t):
        """Value after every change at time stamps up to and including t."""
        k = bisect.bisect_right(self.times, t) - 1
        return self.vals[k] if k >= 0 else "x"

    def windows(self, end_time):
        """Spans [start, end] where the value is 1 (end None: still 1 at the end of the dump)."""
        out = []
        start = None
        for t, v in zip(self.times, self.vals):
            if v == "1" and start is None:
                start = t
            elif v != "1" and start is not None:
                out.append((start, t))
                start = None
        if start is not None:
            out.append((start, None))
        return out


def ns(t):
    return "end" if t is None else f"{t / 1000.0:.3f}"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("vcd")
    ap.add_argument("--k", type=int, default=4, help="shots in the transfer (default 4)")
    ap.add_argument("--tag", default="", help="label for the result line, for example d5_r5")
    a = ap.parse_args()

    names, changes, end_time = read_vcd(a.vcd)

    def sig(name):
        if name not in names:
            print(f"ERROR: {name} not in {a.vcd}")
            sys.exit(2)
        return Sig(name, changes[names[name]])

    clk = sig("tb_integ.aclk")
    rises = [t for k, t in enumerate(clk.times)
             if clk.vals[k] == "1" and k > 0 and clk.vals[k - 1] == "0"]
    rise_set = set(rises)
    period = rises[1] - rises[0] if len(rises) > 1 else 0
    print(f"# check_hs_vcd.py {a.vcd}")
    print(f"CLK  aclk: {len(rises)} rising edges, first {ns(rises[0])} ns, period {period} ps, "
          f"dump ends {ns(end_time)} ns")

    bad_rows = []
    summary = []
    all_widths = set()
    for row, tv, tr, tl, exp in ROWS:
        exp = a.k if exp is None else exp
        r = sig("tb_integ." + row)
        v, rd, la = sig(tv), sig(tr), sig(tl)
        acc = [e for e in rises if v.before(e) == "1" and rd.before(e) == "1" and la.before(e) == "1"]
        acc_set = set(acc)
        wins = r.windows(end_time)
        print(f"ROW  {row}: {len(wins)} window(s), {len(acc)} accepting edge(s) "
              f"({tv.split('.')[-1]}, {tr.split('.')[-1]}, {tl.split('.')[-1]} all 1 just "
              f"before a rising edge), expected {exp}")
        print(f"     accepting edges (ns): {', '.join(ns(e) for e in acc) or 'none'}")
        fails = []
        for s, e in wins:
            hi = end_time if e is None else e
            inside = [x for x in acc if s <= x <= hi]
            rises_in = [x for x in rises if s <= x <= hi]
            desc = ", ".join(
                f"{ns(x)} ({v.before(x)}{rd.before(x)}{la.before(x)})" for x in rises_in) or "none"
            tag = "OK  " if inside else "BAD "
            width = "" if e is None else f", {e - s} ps"
            print(f"     {tag}window {ns(s)} to {ns(e)} ns{width}; rising edges inside, "
                  f"with TVALID TREADY TLAST just before: {desc}")
            if not inside:
                fails.append(f"window {ns(s)} to {ns(e)} ns holds no accepting edge")
        if len(wins) != exp:
            fails.append(f"{len(wins)} windows, expected {exp}")
        for x in acc:
            if not any(s <= x <= (end_time if e is None else e) for s, e in wins):
                fails.append(f"accepting edge {ns(x)} ns lies in no window")
        # rule: changes only at rising edges; value after edge e = accept(e)
        off_edge = [t for t in r.times if t > 0 and t not in rise_set]
        if off_edge:
            fails.append(f"rule: {len(off_edge)} change(s) between rising edges, first at "
                         f"{ns(off_edge[0])} ns")
        wrong = [e for e in rises if r.at(e) != ("1" if e in acc_set else "0")]
        if wrong:
            fails.append(f"rule: value after {len(wrong)} rising edge(s) differs from the "
                         f"accept of that edge, first at {ns(wrong[0])} ns")
        for msg in fails:
            print(f"FAIL {row}: {msg}")
        if fails:
            bad_rows.append(row)
        else:
            widths = sorted({e - s for s, e in wins if e is not None})
            print(f"OK   {row}: {len(wins)} window(s); each starts at an accepting edge and ends "
                  f"at the first rising edge after its last accepting edge; widths (ps): "
                  f"{', '.join(str(w) for w in widths)}")
            all_widths.update(widths)
        summary.append(f"{row} {len(wins)}")

    label = f" {a.tag}" if a.tag else ""
    if bad_rows:
        print(f"HS_CHECK FAIL{label}: windows {', '.join(summary)}; failing rows: "
              f"{', '.join(bad_rows)}")
        return 1
    span = (f"lasts one clock cycle ({period} ps)" if all_widths == {period}
            else f"lasts to the rising edge after its last accepting edge (widths "
                 f"{', '.join(str(w) for w in sorted(all_widths))} ps)")
    print(f"HS_CHECK PASS{label}: windows {', '.join(summary)}; every window starts at a rising "
          f"edge where TVALID, TREADY and TLAST are all 1 and {span}; every accepting edge has "
          f"its window")
    return 0


if __name__ == "__main__":
    sys.exit(main())
