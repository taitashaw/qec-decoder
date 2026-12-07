| D | rounds | clock (MHz) | WNS (ns) | TNS (ns) | setup failing | WHS (ns) | met | fmax (MHz) | LUT | FF | BRAM tiles | URAM | DSP |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 3 | 3 | 150.0 | 2.076 | 0.000 | 0 of 4307 | 0.042 | yes | 217.8 | 1917 | 1689 | 0 | 0 | 0 |
| 5 | 5 | 150.0 | 0.214 | 0.000 | 0 of 7635 | 0.042 | yes | 155.0 | 8675 | 3243 | 0 | 0 | 0 |
| 7 | 7 | 125.0 | 0.291 | 0.000 | 0 of 15730 | 0.042 | yes | 129.7 | 23922 | 6655 | 0 | 0 | 0 |
| 9 | 9 | 125.0 | 0.047 | 0.000 | 0 of 30132 | 0.042 | yes | 125.7 | 54781 | 12849 | 0 | 0 | 0 |
| 11 | 11 | 125.0 | 0.030 | 0.000 | 0 of 53673 | 0.040 | yes | 125.5 | 103233 | 22822 | 0 | 0 | 0 |

RTL: development commit 79f08d1 (the development history is not published; the rtl sha256 lines in docs/build_summary_*.txt are the check of the RTL files). MEMMAX per D: 10G at D 3 and 5, 16G at D 7, 24G at D 9, 32G at D 11. D 7 and D 9 passed at 8.000 ns after 6.667 ns failed; D 11 passed at 8.000 ns after 6.667 ns failed (WNS -1.374 ns).
