#!/usr/bin/env python3
"""Write the seven hand-worked self-test shot files (Stim b8, one shot per file).

The bytes are the hand table of sim/selftest/NOTES.md, typed in byte for byte.
Detector zd = t*NZ + zi is byte zd // 8, bit zd % 8, LSB first (SPEC 0.6, 6.2).
This file computes nothing: the expected answers live in check_selftests.py.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))

# name: (D, ROUNDS, b8 bytes, injected fault)
TESTS = {
    "t00_empty":      (3, 1, b"\x00",     "none"),
    "t01_bulk":       (3, 1, b"\x06",     "X on q4: Z1, Z2"),
    "t02_boundary":   (3, 1, b"\x08",     "X on q2: Z3"),
    "t03_chain":      (5, 1, b"\x01\x00", "X on q0 and q5: Z0"),
    "t04_tie":        (3, 1, b"\x02",     "X on q0: Z1"),
    "t05_meas":       (3, 3, b"\x10\x01", "measurement error on Z0, round 1: zd 4, 8"),
    "t06_meas_first": (3, 3, b"\x88\x00", "measurement error on Z3, round 0: zd 3, 7"),
}


def main():
    for name, (_d, _r, data, _note) in TESTS.items():
        with open(os.path.join(HERE, name + ".b8"), "wb") as f:
            f.write(data)
        print(f"wrote {name}.b8: {data.hex(' ')}")


if __name__ == "__main__":
    main()
