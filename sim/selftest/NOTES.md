# Hand-worked self-tests

Seven one-shot files, each with an answer worked out by hand from SPEC sections 0, 3 and 4.
`make_selftests.py` writes the bytes. `check_selftests.py` runs each file through
`sim/run_shot.sh` and checks the answer. No decoder code is re-implemented anywhere here.
The model compare (model/compare.py) checks the exact bits of every other syndrome.

## Conventions used

- Data qubit q(r, c) = D*r + c. Code capacity: edge e = data qubit e (SPEC 3.3, 3.5).
- Detector zd = t*NZ + zi (SPEC 0.5). In a b8 shot, zd is byte zd // 8, bit zd % 8, LSB first.
- D = 3: NZ = 4. Z0 = left {3, 6}, Z1 = F(0,0) {0, 1, 3, 4}, Z2 = F(1,1) {4, 5, 7, 8},
  Z3 = right {2, 5}. Edges: q0, q1 = Z1 to B (obs 1); q2 = Z3 to B (obs 1); q3 = Z0-Z1;
  q4 = Z1-Z2; q5 = Z2-Z3; q6 = Z0 to B; q7, q8 = Z2 to B. Matches `sim/graphs/d3_r1.edges`.
- D = 5: Z0 = left {5, 10}, Z2 = {0, 1, 5, 6}. Edges 0 and 1 join Z2 to B (obs 1), edge 5 joins
  Z0 and Z2. Matches `sim/graphs/d5_r1.edges` lines 1, 2 and 6.
- D = 3, ROUNDS = 3: NZDET = 16 (t = 0 to 3), NEDGE = 48. Time edge 13t + 9 + zi joins
  zd = 4t + zi and 4(t+1) + zi (SPEC 4.10). The checker finds the time edge by its endpoints in
  `sim/graphs/d3_r3.edges`, so it does not depend on edge order (today: {3, 7} is edge 12,
  {4, 8} is edge 22).
- Growth (SPEC 4.4): synchronous, by half edges. An edge between two active clusters becomes
  full in one step. An edge from an active cluster to an inactive one, or to B, needs two steps.
  Peel (SPEC 4.6) uses full edges only, and the lowest edge index breaks every tie.

## Hand table

| test | D, R | injected fault | b8 bytes | expected |
|---|---|---|---|---|
| t00_empty | 3, 1 | none | `00` | corr {}, pred 0 |
| t01_bulk | 3, 1 | X on q4 | `06` (Z1, Z2) | corr {4}, pred 0 |
| t02_boundary | 3, 1 | X on q2 | `08` (Z3) | corr {2}, pred 1 |
| t03_chain | 5, 1 | X on q0 and q5 | `01 00` (Z0) | corr {0, 5}, pred 1 |
| t04_tie | 3, 1 | X on q0 | `02` (Z1) | corr {0}, pred 1 |
| t05_meas | 3, 3 | measurement error on Z0, round 1 | `10 01` (zd 4, 8) | corr {edge 4-8}, pred 0 |
| t06_meas_first | 3, 3 | measurement error on Z3, round 0 | `88 00` (zd 3, 7) | corr {edge 3-7}, pred 0 |

Every test also needs simulator exit 0 (the testbench invariant I1 and I6 check, LEN_ERR,
OVERFLOW and counter checks all passed) and the line `ID 0x51454344` ("QECD", SPEC 1.1;
`ID 0x51535442`, "QSTB", with `--stub`).

## Derivations

**Bytes.** t01: Z1 and Z2 are bits 1 and 2, 0b0110 = 0x06. t02: Z3 is bit 3, 0x08.
t03: D = 5 has NZDET = 12, two bytes; Z0 is byte 0 bit 0, `01 00`. t04: Z1 is bit 1, 0x02.
t05: a flip of the Z0 measurement in round 1 flips detectors t = 1 and t = 2 of zi = 0, so
zd = 4 (byte 0 bit 4, 0x10) and zd = 8 (byte 1 bit 0, 0x01). t06: a flip of the Z3 measurement
in round 0 flips zd = 3 and zd = 7, byte 0 bits 3 and 7 = 0x88, byte 1 = 0x00.

**t00_empty.** Invariant I4: no defect, NITER = 0, c = 0, pred 0. SPEC 4.10 row 0000.

**t01_bulk (Z1, Z2).** Grow 1: edge 4 joins two active clusters and becomes full. The other
edges of Z1 and Z2 reach s = 1. Step 1: cluster {Z1, Z2}, parity 0, growth stops (NITER = 1).
Peel: root Z1 (lower key), pe(Z2) = 4, st(Z2) = 1, so c = {4}. obs(4) = 0, pred 0. The only
weight-1 answer; every other answer weighs 2 or more. SPEC 4.10 row 0110: c = 16 = {4}.

**t02_boundary (Z3).** Grow 1: edges 2 (to B) and 5 (to the inactive Z2) reach s = 1. Grow 2:
both are full. Step 1: cluster {B, Z3, Z2}, contains B, stops (NITER = 2). Peel: root B,
dist(Z3) = 1 by edge 2, dist(Z2) = 2 by edge 5. st(Z2) = 0, st(Z3) = 1, so c = {2}. obs(2) = 1,
pred 1. The q5 route (edges 5 and then 7 or 8) weighs 2 and is never full in time.
SPEC 4.10 row 1000: c = 4 = {2}.

**t03_chain (D = 5, lone Z0).** Z0 has no boundary edge. Its edges are 5 (to Z2) and 10 (to Z3).
Grows 1 and 2: edges 5 and 10 become full; cluster {Z0, Z2, Z3}, still odd, no B. Grows 3 and 4:
the edges from Z2 and Z3 outward reach full, among them edges 0 and 1 (Z2 to B). The cluster now
contains B and stops (NITER = 4). Peel: root B. dist(Z2) = 1 by edge 0 or 1 (both full, both to
B), lowest index wins, pe(Z2) = 0. dist(Z0) = 2 by edge 5 (Z0's other full edge, 10, goes to Z3,
which has no boundary edge and has dist 3, through Z0 or Z4). Z3, Z4 and the other vertices
carry st = 0. Only Z0 has syn 1, so st(Z0) = 1 sets edge 5 and st(Z2) = 1 sets edge 0. c = {0, 5}, weight 2, pred obs(0) XOR obs(5) = 1 XOR 0 = 1.
SPEC 4.10 D = 5 row "0": c = {0, 5}, pred 1, NITER 4. The minimum weight is 2 with exactly two
answers, {0, 5} and {1, 5}; the q10 route weighs 3. The checker asks for weight 2, edge 5 set,
exactly one of edges 0 and 1, and then the exact SPEC answer {0, 5}.

**t04_tie (lone Z1).** SPEC 4.10 walk-through of 0010: grows 1 and 2 make edges 0, 1, 3, 4 full;
cluster {B, Z1, Z0, Z2} stops. Peel: root B, Z1 has two full edges to B, 0 and 1, the lowest
index wins, pe(Z1) = 0. pe(Z0) = 3, pe(Z2) = 4 carry st = 0. c = {0}, pred obs(0) = 1.
Both {0} and {1} have weight 1 and pred 1; only the tie rule picks {0}. A highest-index mutant
gives {1}, and this test catches it.

**t05_meas (zd 4, 8).** Both defects are active, and the time edge 13*1 + 9 + 0 = 22 joins them.
Grow 1: edge 22 joins two active clusters and becomes full; every other edge of zd 4 and zd 8
reaches only s = 1. Step 1: cluster {4, 8}, parity 0, stops (NITER = 1). Peel: root 4,
pe(8) = 22, st(8) = 1, c = {22}. Time edges have obs 0, pred 0. Same shape as the SPEC 4.10 mode
B row "1, 5" (edge 10, NITER 1).

**t06_meas_first (zd 3, 7).** Same argument with time edge 13*0 + 9 + 3 = 12 between zd 3 (Z3,
t = 0) and zd 7 (Z3, t = 1). Grow 1 makes edge 12 full; edge 2 (Z3 to B, t = 0) reaches only
s = 1, so the boundary is not in the cluster. c = {12}, pred 0.

## Variants

`check_selftests.py` runs every test once (variant `default`). With `--randreset` it also runs
variant `randreset` (`+verilator+rand+reset+2 +verilator+seed+7`: random power-up values in every
flop) and variant `axi-stagger` (testbench `--axi-stagger` host timing), 21 tests in all.
Outputs go to `build/selftest/<variant>/<test>.*`. The summary goes to `sim/selftest/results.txt`,
or to the path given with `--results PATH`. When `QEC_RTL_DIR` is set (mutant runs) and
`--results` is not given, no summary file is written.
