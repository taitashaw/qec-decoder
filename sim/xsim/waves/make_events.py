#!/usr/bin/env python3
"""make_events.py <run_log>: the EVENT lines of one wave run as events_<view>.txt on stdout.

waves_mon.sv prints "EVENT <name> <time_ps>" while the shot runs (measured, not estimated).
This prints one "<name> <time_ps>" line per event, in the fixed order below, first occurrence
of each name. irq_rise is "none" when irq never rose in the run. Exit 1 if an event is missing.
"""
import re
import sys

NAMES = ["aresetn_rise", "first_in", "last_in", "first_out", "irq_rise"]


def parse(text):
    ev = {}
    for line in text.splitlines():
        m = re.match(r"EVENT (\S+) (\d+|none)\s*$", line)
        if m and m.group(1) in NAMES:
            ev.setdefault(m.group(1), m.group(2))
    return ev


def main(argv):
    if len(argv) != 2:
        sys.exit("usage: make_events.py <run_log>")
    with open(argv[1], encoding="utf-8", errors="replace") as f:
        ev = parse(f.read())
    missing = [n for n in NAMES if n not in ev]
    if missing:
        sys.exit(f"make_events.py: {argv[1]}: no EVENT line for {', '.join(missing)}")
    for n in NAMES:
        print(f"{n} {ev[n]}")


if __name__ == "__main__":
    main(sys.argv)
