# Estimates versus measured

Estimates: scaled from Helios (arXiv 2406.08491 Table 1). Measured: OOC sweep on the current RTL (development commit ced0791; the development history is not published; the rtl sha256 lines in docs/build_summary_*.txt are the check of the RTL files), ooc_root `build/ooc` of the build machine's run folder. Command: `python3 tools/est_table.py <ooc_root>`. Ratio is measured divided by estimate.

## D = 3 to 11

| D | rounds | LUT est | LUT meas | LUT ratio | FF est | FF meas | FF ratio | fmax Helios (MHz) | fmax meas (MHz) | DSP | flag |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 3 | 1 | 1836 | 1145 | 0.62 | 1089 | 1355 | 1.24 | 260.0 | 199.3 | 0 | ok |
| 5 | 1 | 2822 | 1539 | 0.55 | 1422 | 1529 | 1.08 | 220.0 | 222.6 | 0 | ok |
| 7 | 1 | 4595 | 2138 | 0.47 | 1916 | 1791 | 0.93 | 197.5 | 214.7 | 0 | ESTIMATE_MISS |
| 9 | 1 | 7411 | 3234 | 0.44 | 2549 | 2165 | 0.85 | 175.0 | 215.4 | 0 | ESTIMATE_MISS |
| 11 | 1 | 10576 | 4353 | 0.41 | 3524 | 2603 | 0.74 | 157.5 | 199.5 | 0 | ESTIMATE_MISS |
| 3 | 3 | 2857 | 1917 | 0.67 | 1668 | 1689 | 1.01 | 260.0 | 217.8 | 0 | ok |
| 5 | 5 | 9492 | 8675 | 0.91 | 4092 | 3243 | 0.79 | 220.0 | 155.0 | 0 | ok |
| 7 | 7 | 26428 | 23922 | 0.91 | 9200 | 6655 | 0.72 | 197.5 | 129.7 | 0 | ok |
| 9 | 9 | 60971 | 54781 | 0.90 | 17752 | 12849 | 0.72 | 175.0 | 125.7 | 0 | ok |
| 11 | 11 | 111075 | 103233 | 0.93 | 33050 | 22822 | 0.69 | 157.5 | 125.5 | 0 | ok |

## D13 gate

D13_GO no (D11 phen LUT 103233, limit 97043)

The measured D = 11 phenomenological run has 103,233 LUTs. Scaled by the estimated D13/D11 ratio (184,600 / 111,075) it gives about 171,567 LUTs, above the 161,280 LUT line (70% of 230,400). The gate is closed. Speculative D = 13 OOC runs were still made. The next section gives their results, including the three clock attempts of the phenomenological run.

A D = 13 phenomenological board build is not planned, because the measured D = 13 phenomenological run uses 188,828 CLB LUTs (81.96% of 230,400), above the 161,280 LUT line, so the measured run confirms D13_GO no.

## Measured D = 13 data

These come from separate speculative runs, ooc_root `<build>/vivado2/ooc13` on the build machine, not from the table above. They are measured D = 13 data, cited as such. Because d13_go is no, they are shown for information only. Both runs use the same RTL as the table above (last rtl/ change in development commit 79f08d1). Command: `python3 tools/est_table.py <build>/vivado2/ooc13` (it prints D13_GO n/a, because that root has no D = 11 row; output in build/evidence/d13doc/est_table_ooc13.txt). Paths below that start with ooc13/ or wd/ are relative to `<build>/vivado2` on the build machine, not in this repository. Paths that start with build/ or boards/ are in this repository.

| D | rounds | LUT est | LUT meas | LUT ratio | FF est | FF meas | FF ratio | fmax Helios (MHz) | fmax meas (MHz) | DSP | flag |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 13 | 1 | 14501 | 7747 | 0.53 | 4785 | 3244 | 0.68 | 140.0 | 175.4 | 0 | ok |
| 13 | 13 | 184600 | 188828 | 1.02 | 56377 | 37644 | 0.67 | 140.0 | 101.9 | 0 | ok |

Code capacity D = 13 (ooc13/d13_r1) met timing at 6.667 ns (150 MHz): WNS 0.966 ns, WHS 0.042 ns, 0 of 8052 setup endpoints failing (ooc13/d13_r1/timing_route.rpt line 142), "All user specified timing constraints are met." (line 145). Post-route (ooc13/d13_r1/util_route.rpt): CLB LUTs 7747 of 230400 (3.36%), CLB Registers 3244 of 460800 (0.70%), Block RAM Tile 0 of 312, DSPs 0 of 1728. Vivado exit code 0 (wd/ooc_cc_d13/run_6.667.log line 1507). The run used boards/zcu104/run_ooc.sh as of development commit ced0791, which printed the exit code only to the log (the `rc` line in summary.txt came with a later development commit, 4a81d02), so `rc 0` was backfilled into ooc13/d13_r1/summary.txt from that log line, the same way as the ten D 3 to 11 runs (build/evidence/d13doc/rc_backfill_sources.txt).

Phenomenological D = 13 (ooc13/d13_r13) failed timing at 6.667 ns (150 MHz): WNS -2.645 ns, TNS -2336.016 ns, 6614 of 89254 setup endpoints failing (ooc13/d13_r13.prev-20261205-094632/timing_route.rpt line 142). It failed again at 8.000 ns (125 MHz): WNS -1.246 ns, TNS -37.667 ns, 142 of 89079 setup endpoints failing (ooc13/d13_r13.prev-20261205-112537/timing_route.rpt line 142). It met timing at 10.000 ns (100 MHz): WNS 0.182 ns, WHS 0.040 ns, 0 of 89038 setup endpoints failing (ooc13/d13_r13/timing_route.rpt line 142), "All user specified timing constraints are met." (line 145). Post-route (ooc13/d13_r13/util_route.rpt): CLB LUTs 188828 of 230400 (81.96%), CLB Registers 37644 of 460800 (8.17%), Block RAM Tile 0 of 312, DSPs 0 of 1728. Vivado exit code 0 for all three attempts (wd/ooc_phen_d13/run_6.667.log, run_8.000.log and run_10.000.log), and `rc 0` is in ooc13/d13_r13/summary.txt. The line-by-line extract is in build/evidence/d13doc/d13_runs.txt.

## Estimate miss

ESTIMATE_MISS applies to code capacity at D = 7, 9 and 11 (LUT ratio 0.47, 0.44 and 0.41, below 0.50). The Helios per-PE scaling over-estimates code capacity LUTs by about 2 times. A code-capacity PE has at most 4 neighbours, not the 6 of a Helios PE, so the Helios per-PE scaling is an upper bound for code capacity and the direction is expected. No code-capacity LUT estimate is quoted after this; only the measured numbers are. Phenomenological ratios are 0.90 to 0.93 at D 5 to 11 and carry no flag. No run has a non-zero DSP count.

## Clock

Clocks that closed: 150 MHz for every code-capacity run and for phenomenological D 3 and 5; 125 MHz for phenomenological D 7, 9 and 11 (see docs/ooc_table_phen.md). The speculative phenomenological D = 13 run closed only at 100 MHz (see Measured D = 13 data). The Helios fmax column is the interpolated Helios figure on a much larger die and is not a ZU7EV prediction.
