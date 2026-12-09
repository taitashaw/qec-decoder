# qec: a hardware circuit that works out how to fix errors in a quantum computer

**qec is short for quantum error correction (QEC).** This repository is a QEC decoder: a digital
circuit design for an FPGA (a chip whose circuits can be configured after it is made), written in
SystemVerilog (a language that describes hardware circuits). It works out how to correct the errors
in a group of qubits that together store one piece of quantum information (a surface-code quantum
memory). Its results match a separately written Python model of the same algorithm, used as the
answer key, on every simulated shot.

**New to quantum error correction?** Qubits, the parts of a quantum computer that hold
information, make errors all the time. Quantum error correction makes one "logical" qubit out of
many physical qubits and measures checks on them again and again. If the physical qubits make few
enough errors, the logical qubit makes far fewer errors than any one physical qubit. A check is a
small test on a few neighbouring qubits that reports whether an odd number of them have an error (a
parity check). The checks do not show the errors directly. They show only which checks flag a
problem, a pattern called the syndrome. A decoder reads the syndrome and works out a likely set of
errors that explains it, so that the errors can be undone, or recorded and allowed for in later
steps. Many error patterns give the same syndrome, so the decoder cannot know the exact errors.
It does not need to: it succeeds when its correction, applied on top of the real errors, leaves the
logical qubit unchanged. It fails, and a logical error happens, when its correction and the real
errors together change the logical qubit. The surface code is a leading way to arrange the qubits and the checks on a square
grid. An FPGA lets a custom decoder run as hardware next to the electronics that control and read
the qubits.

<details>
<summary><b>Terms used in this README</b> (click to open)</summary>

- **Shot:** one run of the experiment. The qubits are prepared, checked for some rounds and read
  out. The decoder gets the check results of one shot at a time.
- **Rounds:** how many times the checks are measured in one shot.
- **Detector:** one check result, or the change of a check result from one round to the next. It
  fires (a detection event) when it shows a problem. The decoder input is the set of detectors
  that fired.
- **Code distance d:** the smallest number of qubit errors that can change the logical qubit
  without any check noticing. A distance-d rotated surface code (the layout used here) stores one
  logical qubit in d x d data qubits, plus extra qubits that measure the checks, and can correct
  any set of up to (d - 1)/2 errors. Here d is odd: 3, 5, 7, 9 or 11. A larger d uses more qubits
  and corrects more errors.
- **Physical error rate p:** the chance that each qubit flips (its value changes by mistake, as when
  a bit goes from 0 to 1), or that each check result is wrong, in each round.
- **Logical error rate:** the fraction of shots in which the decoder's correction leaves the
  logical qubit wrong. Lower is better.
- **Code capacity noise:** errors on data qubits only, perfect checks, 1 round. A simple test model.
- **Phenomenological noise:** errors on data qubits and wrong check results, d rounds. Closer to a
  real device, but simpler than circuit-level noise, which also models errors in each operation
  (gate) done on the qubits.
- **Decoding graph:** one vertex per detector, one edge per possible single error. Unweighted
  means that every error counts the same.
- **Full correction:** one bit per graph edge: the errors the decoder decided on.
- **Prediction:** one bit per shot: whether the logical qubit flipped. A wrong prediction is a
  logical error.
- **Union-Find:** a fast decoding algorithm (Delfosse and Nickerson). It grows clusters around the
  detection events until each cluster holds a set of errors that would cause exactly its detection
  events, then picks such a set inside each cluster. It is simpler and faster than minimum-weight
  matching, and less accurate.
- **MWPM, PyMatching:** minimum-weight perfect matching, a more accurate decoding method, and
  PyMatching, a widely used software implementation of it. It is the reference in the plots.
- **RTL:** register-transfer level: the circuit design written as code that says how data moves
  between storage cells (registers) on each clock tick. Vivado then turns it into a real circuit.
- **Verilator, XSim:** simulators that run the RTL on a computer, clock cycle by clock cycle.
- **Vivado, bitstream:** AMD's FPGA tool turns the RTL into a bitstream, the file that configures
  the FPGA.
- **Routed netlist:** the final circuit that Vivado builds from the RTL, placed and wired on the
  chip.
- **LUT:** lookup table, the basic logic cell of an FPGA. The LUT count shows how much of the chip
  a design uses.
- **DSP, URAM:** special blocks on the chip for arithmetic (DSP) and for large memories (URAM).
- **DDR, DMA:** the board's main memory (DDR) and a circuit that moves data between that memory
  and the decoder without the processor (direct memory access, DMA).
- **MHz, ns:** megahertz, a million clock ticks per second; nanosecond, one billionth of a second.
  At 100 MHz one clock tick takes 10 ns.
- **fmax:** the highest clock frequency at which every signal still arrives in time for the next
  clock tick. A design that does this at its target clock meets timing.
- **ZCU104:** an AMD development board. Its XCZU7EV chip (AMD Zynq UltraScale+ family) has FPGA
  logic and Arm processors (the processor system, PS).

</details>

qec turns the syndrome of one surface-code shot into a full correction. A quantum computer needs a
decoder that keeps pace with its measurements: if the decoder falls behind, unread results pile
up and the computation must wait. qec decodes in FPGA logic, so the decode time is short and has
no software delays, and an FPGA can sit next to the control electronics. In this design the shots
come from memory (DDR, through a DMA), not from a quantum computer. The decode time still changes
from shot to shot with the number of errors. At a 1% physical error rate, the mean decode time
rises from 70 ns at d = 3 to 147 ns at d = 11 with code capacity noise (errors on qubits only), and
from 105 ns to 480 ns with phenomenological noise (errors on qubits and on check results). The
decode time runs from the last input word of a shot to its result header, at the clock of the
bitstream built for each size (100 to 150 MHz); it does not include moving the shot in or the
correction out. These times come from cycle-accurate RTL simulation; no chip was used. The design targets the AMD XCZU7EV chip on the
ZCU104 board. The RTL gives the same full correction as the Python reference model on 227,185
simulated shots. On 750,000 more shots, only the prediction (whether the logical qubit flipped)
was compared. No shot differs.

**Status:** tested in RTL simulation. Ten bitstreams are generated and meet timing in Vivado. No
bitstream has run on a board yet.

<p align="center">
  <img src="build/plots/threshold_codecap_model.png" width="49%" alt="Logical error rate against physical error rate, code capacity, d = 3 to 11">
  <img src="build/plots/threshold_phenom_model.png" width="49%" alt="Logical error rate against physical error rate, phenomenological noise, d = 3 to 11">
</p>

<p align="center"><sub>Logical error rate per shot (lower is better) of the qec algorithm (solid) and of
PyMatching minimum-weight perfect matching (dashed), rotated surface code, distance 3 to 11. Left:
code capacity. Right: phenomenological noise, d rounds. Where the qubits make few errors (to the
left of the points where the curves cross), each larger code makes fewer logical errors. The
curves of neighbouring sizes cross at different points; for much larger codes these points are
expected to approach one value, the threshold. The solid curves come from the Python reference model; the RTL gives the same prediction on every one
of the 750,000 shots it decoded at these points. Click a plot to enlarge it.</sub></p>

- **Code:** rotated surface code (the common layout with d x d data qubits), Z-basis memory
  experiment (store one logical qubit and check it for bit flips only), code distance d = 3, 5, 7,
  9 and 11.
- **Noise:** code capacity (bit flips on data qubits, perfect checks, 1 round) and
  phenomenological (bit flips plus wrong check results, d rounds), unweighted graph.
- **Algorithm:** Union-Find (Delfosse and Nickerson), in the distributed form of Helios, an earlier
  published FPGA decoder (Liyanage et al.): one small circuit (processing element) per detector
  and one unit per graph edge, all working in parallel.
- **Latency:** 99 of every 100 shots finish within 180 ns (d = 3) to 287 ns (d = 11) with code
  capacity noise and 220 ns to 830 ns with phenomenological noise, at p = 1%, in RTL simulation
  at the clock of the bitstream built for each size.
- **Accuracy:** on average (least-squares fit over d = 3 to 11), each step of the distance by 2
  divides the logical error rate by 2.87 (code capacity, fitted at p = 2%) and by 2.57
  (phenomenological, fitted at p = 1%). For code capacity the curves of d = 3 and 5 cross at
  p = 10.6% and those of d = 5 and 7 at p = 7.5%; for phenomenological noise these crossings are
  at p = 2.6% and 2.3%.
- **Correctness:** the same full correction as the reference model on 227,185 shots, including
  every possible syndrome of three small cases (d = 3 with 1 round, d = 5 with 1 round, d = 3 with
  3 rounds); the same prediction on 750,000 more; 8 of 8 bugs planted on purpose in the RTL caught
  by the tests (mutation testing, which shows that the tests work); the routed netlist of the decoder on
  its own (without the rest of the chip design), simulated without the chip's signal delays, equals
  the RTL on 4,004 code-capacity shots at d = 3 and d = 11.
- **FPGA:** ten bitstreams (five sizes, each with 1 round and with d rounds) meet timing at 100 to
  150 MHz. The largest, d = 11 with 11 rounds, uses 46.5% of the LUTs. No build uses a DSP or a
  URAM block.

## Contents

[Why](#why-a-hardware-decoder) ·
[Results](#results) ·
[Compared with](#compared-with-other-hardware-decoders) ·
[How it works](#how-it-works) ·
[Verification](#verification) ·
[Quick start](#quick-start) ·
[Waveforms](#waveforms) ·
[Interface](#interface) ·
[Layout](#repository-layout) ·
[Tool versions](#tool-versions) ·
[Limitations](#status-and-limitations) ·
[References](#references) ·
[Cite](#cite)

## Why a hardware decoder

A quantum computer with error correction measures its stabilizers again and again. A decoder
must read each round of results and work out a likely set of errors before the next rounds pile
up. If the decoder falls behind, the backlog grows and the computation stalls. Software decoders on
a CPU are accurate. An FPGA decoder can sit next to the control electronics and decode in dedicated
parallel hardware. In qec the decode time still varies from shot to shot: a mean of 70 to 480 ns
per shot at p = 1% in RTL simulation, with no worst-case bound claimed (see [Latency](#latency)).

qec is a complete, small, checked example of that idea: the RTL, a bit-exact reference model, the
test benches, the Vivado block design with DMA and its build flow, the build summaries of ten
bitstreams, and the evidence files behind every number in this README.

## Results

### Accuracy

The plots above use the noise model of Stim's `surface_code:rotated_memory_z` circuit, with the
depolarizing noise changed to bit flips of rate p so that every graph edge has the same weight
(`tools/gen_shots.py`). The decoder sees only the Z-type detectors. PyMatching 2.4.0 decodes the
same shot files as a reference.

| Noise | Curve crossings (d3 and d5, d5 and d7) | Lambda (fit over d = 3 to 11) | qec errors / MWPM errors |
|---|---|---|---|
| Code capacity | p = 10.6%, 7.5% | 2.87 at p = 2% | 1.25 to 2.35 at p = 2% |
| Phenomenological | p = 2.6%, 2.3% | 2.57 at p = 1% | 1.18 to 1.97 at p = 1% |

Lambda is the average factor by which the logical error rate falls each time d grows by 2. Below the
crossings a larger code is better; above them, a larger code is worse.

Union-Find is faster and simpler than minimum-weight matching and makes more logical errors at
low p. At these two points the ratio grows with d from d = 5 upward. This is the expected cost of the algorithm (Delfosse and
Nickerson), not a defect of the RTL.

Sources: `build/results/ler.csv` (75 points, all three decoders),
`build/plots/threshold_report_cc_model.txt`, `build/plots/threshold_report_phen_model.txt`.
`tools/threshold.py` draws the plots from `ler.csv`.

### Latency

![Decode latency against code distance in RTL simulation, p = 0.01](build/plots/latency_sim_rtl.png)

Verilator simulation of the RTL, 10,000 shots per point, the same shots as the accuracy run. The
latency is the header CYCLES field: clock cycles from the edge that accepts the last input beat
of a shot to the edge where its result header is valid (SPEC 2.4). It does not include the input
transfer or the correction beats after the header. Nanoseconds use the clock of the delivered
bitstream for each size.

| d | CC mean | CC p99 | CC largest | Phen. mean | Phen. p99 | Phen. largest |
|---|---|---|---|---|---|---|
| 3 | 70 | 180 | 220 | 105 | 220 | 293 |
| 5 | 85 | 213 | 340 | 182 | 320 | 507 |
| 7 | 107 | 247 | 373 | 281 | 488 | 744 |
| 9 | 127 | 267 | 467 | 333 | 584 | 1,008 |
| 11 | 147 | 287 | 547 | 480 | 830 | 1,770 |

All values in ns, p = 0.01. CC: code capacity, 1 round. Phen.: phenomenological, d rounds. p99:
99 of every 100 shots finish within this time. "Largest" is the largest value in 10,000 shots,
not a worst-case bound. The
specification bounds the number of grow steps (2 x NEDGE, twice the number of graph edges), not the cycles per step, so no
worst-case cycle count is claimed. The largest value over all 750,000 shots is 280 cycles (2,800
ns), phenomenological d = 11 at p = 0.04. The decoder core works on one shot at a time; input and
output holding registers let up to three shots be in flight. Source:
[build/results/latency_sim.csv](build/results/latency_sim.csv), made by `tools/latency_sim.py`.

### FPGA resources and timing

Ten bitstreams from `boards/zcu104/build.sh`, Vivado 2025.2, routed reports. The figures cover the
whole block design: decoder, framer, AXI DMA, SmartConnects and reset block.

| Bitstream | Clock (MHz) | LUTs | % of XCZU7EV | FFs | Setup slack (ns) |
|---|---|---|---|---|---|
| d3_r1 | 150 | 4,172 | 1.8 | 5,402 | 1.952 |
| d5_r1 | 150 | 4,576 | 2.0 | 5,612 | 1.843 |
| d7_r1 | 150 | 5,218 | 2.3 | 5,874 | 1.244 |
| d9_r1 | 150 | 6,429 | 2.8 | 6,279 | 1.445 |
| d11_r1 | 150 | 7,620 | 3.3 | 6,717 | 1.066 |
| d3_r3 | 150 | 4,971 | 2.2 | 5,770 | 1.372 |
| d5_r5 | 150 | 11,961 | 5.2 | 7,368 | 0.003 |
| d7_r7 | 125 | 27,345 | 11.9 | 10,776 | 0.334 |
| d9_r9 | 125 | 58,464 | 25.4 | 16,980 | 0.004 |
| d11_r11 | 100 | 107,172 | 46.5 | 26,950 | 0.660 |

`dD_rR` is code distance D with R rounds. Every build summary records the line "all user specified
timing constraints are met" from its routed timing report, with no failing setup, hold or
pulse-width endpoint. Each build also
uses 3 block RAM tiles, no DSP and no URAM; the decoder alone uses no block RAM (out-of-context
tables below). Hold slack is 0.005 to 0.014 ns
in every build, and setup slack is thin at d5_r5 and d9_r9, so a rebuild with changed inputs can
fail timing. Full figures: [docs/build_summary_d3_r1.txt](docs/build_summary_d3_r1.txt) and the
other `docs/build_summary_*.txt` files.

The decoder alone (`qec_top`, out of context, that is, synthesized and routed without the rest
of the block design) grows with the decoding graph, at about 36 to 49 LUTs per graph edge for
d = 7 to 11: 4,353 LUTs at d = 11 code capacity and 103,233 at d = 11 with 11 rounds. Its fmax
(the highest clock that meets timing) is 199 to 223 MHz for code capacity at d = 3 to 11 (175 MHz
at d = 13) and falls to 125.5 MHz at d = 11 with 11 rounds. d = 13 with 13 rounds fits out of context (188,828 LUTs, 82% of the device) at
100 MHz, but no bitstream is built for it. Sources: [docs/ooc_table_cc.md](docs/ooc_table_cc.md),
[docs/ooc_table_phen.md](docs/ooc_table_phen.md),
[docs/estimates_vs_measured.md](docs/estimates_vs_measured.md).

## Compared with other hardware decoders

| | qec (this repository) | Helios (Liyanage et al.) |
|---|---|---|
| Algorithm | Distributed Union-Find, unweighted | Distributed Union-Find, unweighted in the headline results |
| Device | XCZU7EV on the ZCU104, beside the Zynq processor system (PS), AXI DMA and SmartConnects | Xilinx VCU129 |
| Largest distance | d = 11 as bitstreams, d = 13 out of context | d = 21, and d = 51 with context switching |
| Noise for the latency figure | Code capacity and phenomenological, p = 1% | Phenomenological, p = 0.1% |
| Latency figure | Mean 70 to 480 ns per shot, RTL simulation | Average 11.5 ns per measurement round, measured on hardware |
| What is checked | The full correction, shot by shot, against a separately written model | Clusters, against the original Union-Find decoder |
| Run on hardware | Not yet | Yes |

The two latency figures use different units (per shot against per measurement round) and
different noise rates, so they do not compare directly. Helios reaches larger codes on a larger
device: its d = 21 design uses 898,715 LUTs, about four times the 230,400 of the XCZU7EV. qec
puts the decoder inside a complete DMA system on a mid-range Zynq board and checks every output
bit against a reference model. Helios numbers:
[arXiv:2406.08491](https://arxiv.org/abs/2406.08491) (abstract and Table 1).

Other designs:

- **Collision Clustering** (Riverlane, Barber et al.): MHz decoding speed for surface codes of up
  to 881 qubits on an FPGA and 1,057 qubits on an ASIC.
- **Das et al.:** a pipelined Union-Find micro-architecture.
- **Micro Blossom** (Wu, Liyanage and Zhong): minimum-weight perfect matching, split between
  software and an accelerator with one processing unit per graph vertex and edge, as qec does for
  Union-Find.
- **PyMatching** (software): more accurate than any Union-Find decoder. The accuracy table above
  gives the gap.

## How it works

```mermaid
flowchart LR
    ddr_in[("DDR<br/>shots")] --> mm2s["AXI DMA<br/>MM2S"]
    mm2s --> framer["mm2s_framer<br/>TLAST per shot"]
    framer --> qec["qec decoder<br/>1 processing element<br/>per detector<br/>1 unit per edge"]
    qec --> s2mm["AXI DMA<br/>S2MM"]
    s2mm --> ddr_out[("DDR<br/>results")]
    host["Host CPU<br/>Zynq PS"] -->|"AXI-Lite"| qec
```

**Data path.** The host writes the Z-type detection events of a batch of shots to DDR. The AXI DMA
reads them (MM2S, memory to stream) and sends them as 64-bit beats. TLAST is the AXI-Stream flag
that marks the last beat of a packet. The DMA sets it only once per transfer, so a small framer
(`boards/zcu104/hdl/qec_mm2s_framer.v`) sets TLAST at the end of every shot. It adds no buffer and
no cycle. The decoder returns one result per shot: a header beat (predicted logical flip, flags,
event count, sequence number, cycle count) and the full correction, one bit per graph edge. The
DMA writes the results back to DDR (S2MM, stream to memory). The host CPU sets up the decoder and
the DMA over AXI-Lite.

**Algorithm.** The decoding graph has one vertex per Z detector, one boundary vertex and one edge
per independent error. For each shot:

1. **Grow.** Each cluster with odd parity that does not touch the boundary grows by half an edge
   on all its outer edges at the same time. A full edge joins two clusters. The loop stops when
   no cluster is active.
2. **Peel.** The decoder rebuilds a tree of each final cluster from its root. A tree edge is in
   the correction when the subtree below it holds an odd number of detection events.
3. **Output.** The predicted logical flip is the parity of the corrected edges on logical
   observable 0. The syndrome of the correction equals the input syndrome; simulation checks this
   on every shot.

**Hardware.** `qec_core` holds one processing element (`qec_pe`) per detector and one `qec_edge`
per graph edge. A merge floods the lowest cluster ID over full edges until a global busy OR
(`qec_reduce`) shows that the array has settled. The controller `qec_ctrl` steps through load,
merge, grow, tree rebuild and peel. A watchdog stops a decode only after 2 x NEDGE grow steps, a
limit a correct core never reaches. The RTL is written from [SPEC.md](SPEC.md); no Helios RTL is
copied.

![Vivado IP Integrator block design qec_bd](docs/images/block_design_qec_bd.png)

<sub>The Vivado block design `qec_bd`. Nine cells: Zynq UltraScale+ MPSoC `ps`, AXI DMA
`axi_dma_0`, the framer `mm2s_framer`, the decoder `qec`, three AXI SmartConnects, the reset block
and the interrupt concat. Every configuration builds the same design; only the framer BEATS, the
decoder build defines and the clock change.</sub>

## Verification

The RTL and the Python model (`model/qec_model.py`) are written separately from [SPEC.md](SPEC.md),
then compared shot by shot: prediction, full correction and header.

| Check | What it covers | Result | Evidence |
|---|---|---|---|
| Sampled shots | 18 Stim shot files, d = 3 to 11, both noise models. Prediction and full correction, Verilator RTL against the model. | 135,000 of 135,000 match | [compare_rtl_vs_model.txt](build/evidence/compare_rtl_vs_model.txt) |
| Exhaustive syndromes | Every possible syndrome of d3_r1 (16), d5_r1 (4,096) and d3_r3 (65,536). | 69,648 of 69,648 match | [exhaustive_d3_r3.txt](build/evidence/exhaustive_d3_r3.txt) and 2 more |
| Correctable errors | Every set of 1 to (d - 1)/2 errors at d3_r1, d3_r3, d5_r1 and d5_r5, against the model and the true logical flip. | 22,537 sets match, 0 logical failures | [faults_d5_r5.txt](build/evidence/faults_d5_r5.txt) and 3 more |
| Mutation testing | 8 one-line RTL bugs (growth, merge, rebuild, tie-break, observable, header). Seven ran against 40,000 sampled shots, 2 exhaustive sweeps, the self-tests and 2 fault sweeps; the eighth is in the note below. | 8 of 8 caught; a comment-only control is not flagged | [mutant_*_summary.txt](build/evidence/mutant_b_grows_summary.txt) |
| Accuracy run | 75 (d, p) points, 10,000 shots each. Header bits 31:0: prediction, flags, event count, sequence. | 750,000 of 750,000 equal | [paired_cpu.txt](build/evidence/paired_cpu.txt) |
| Streaming | BATCH_LEN 64, overlapped decodes, random stalls, 10 files. Prediction, correction, header and counters. | 55,000 shots match | [compare_rtl_batch_vs_model.txt](build/evidence/compare_rtl_batch_vs_model.txt) |
| Self-tests | 7 hand-worked shots, each run 3 ways: plain, with random power-up values in every flip-flop, and with staggered AXI-Lite timing. | 21 of 21 pass | [regress_v1_2c537d2.txt](build/evidence/regress_v1_2c537d2.txt) |
| Routed netlist | The out-of-context `qec_top` netlist (Xilinx primitive models, no gate delays) in XSim against the RTL, d = 3 and d = 11 code capacity. | 4,004 shots: predictions, corrections and cycle counts equal | [gate_batch_d3_cc.txt](docs/gate_batch_d3_cc.txt), [gate_batch_d11_cc.txt](docs/gate_batch_d11_cc.txt) |
| Integrated testbench | DMA stream models, the framer and `qec_axi`, one transfer of 4 shots; a negative control without the framer. | Pass at d3_r1 and d5_r5; the control shows the length error (LEN_ERR) the framer prevents | [integ_check_d5_r5.txt](build/evidence/integ_check_d5_r5.txt) |
| Python tests | The full pytest suite of this repository, run from the root. | 476 passed | [pytest_v1_publish.txt](build/evidence/pytest_v1_publish.txt) |

`sim/regress.sh` runs the sampled-shot, exhaustive, correctable-error, streaming and self-test
rows, a header and counter check on all 18 shot files and 156 of the Python tests. It ends with `REGRESS PASS` on development commit 2c537d2, whose RTL source files equal the current
ones. The accuracy run used development commit 660fdad; the one RTL change since then (79f08d1, a
one-pass port table that speeds up elaboration) gives byte-identical outputs on 60 result files
([elab_time_port_tables.txt](build/evidence/elab_time_port_tables.txt)). The development history is
not published, so these commits are not in this repository. Each `docs/build_summary_*.txt` records
the sha256 of the 12 RTL files it built, and all ten match `rtl/` here. Mutation details are in
`sim/mutation/run_mutant.sh` and the `mutant_*` files. The tie-break mutant (`tie_lt_le`) is an
earlier, shorter run: it hung the decoder on both sampled files it ran, on the d3_r1 exhaustive
sweep and on both fault sweeps, and failed 9 of 21 self-tests. Union-Find is not always minimum weight:
over the 16 syndromes of d3_r1, 2 corrections have weight 3 where 2 is possible
([exhaustive_d3_r1_minweight.txt](build/evidence/exhaustive_d3_r1_minweight.txt)).

What is not covered yet: any run on the ZCU104 board; simulation of the AXI DMA IP, the
SmartConnects and the PS (the integrated testbench models the DMA stream ports only); and netlist
simulation of a full bitstream, or beyond code capacity at d = 3 and d = 11.

## Quick start

Requirements: Linux, Python 3.12, Verilator 5.020. Vivado 2025.2 only for bitstreams and XSim.
Run every command from the repository root.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python tools/check_env.py      # prints each tool version, exits 1 if a pin differs
```

Decode 1,000 shots in the RTL and in the model, then compare them:

```sh
.venv/bin/python tools/gen_shots.py --d 3 --rounds 1 --p 0.01 --shots 1000 --seed 1
QEC_D=3 QEC_ROUNDS=1 sim/run_shot.sh shots/d3_r1_p0100_s1.dets.b8 build/rtl/d3_r1_p0100_s1
mkdir -p build/model
.venv/bin/python model/qec_model.py --graph sim/graphs/d3_r1.edges \
    --dets shots/d3_r1_p0100_s1.dets.b8 --out build/model/d3_r1_p0100_s1
.venv/bin/python model/compare.py build/rtl/d3_r1_p0100_s1 build/model/d3_r1_p0100_s1
```

The last line printed is `MATCH: 1000 shots, 0 fail`. Most of the run time is the one-time
Verilator build. No Vivado is needed.

Run the regression (Verilator; each simulator call runs in its own memory-capped scope):

```sh
sim/regress.sh --quick       # 1,000 shots per file
sim/regress.sh               # full: 18 shot files, 10,000 shots each (1,000 for the 5 large points)
```

The last line of `build/evidence/regress_summary.txt` is `REGRESS PASS` or `REGRESS FAIL <stage>`.

Build a bitstream (Vivado 2025.2, batch mode, memory-capped):

```sh
boards/zcu104/build.sh                                            # d3_r1 at 150 MHz
QEC_D=5 QEC_ROUNDS=5 boards/zcu104/build.sh rtl build/zcu104/d5_r5
QEC_D=11 QEC_ROUNDS=11 QEC_PL0_MHZ=100 MEMMAX=28G boards/zcu104/build.sh rtl build/zcu104/d11_r11
```

<details>
<summary>More: build options, out-of-context runs, integrated testbench, wave views</summary>

`boards/zcu104/build.sh [RTL_DIR] [OUT_DIR]` runs `build_bd.tcl` in Vivado batch mode inside a
memory-capped `systemd-run --user --scope`. RTL_DIR defaults to `rtl`, OUT_DIR to `build/zcu104`.
The environment sets QEC_D (default 3), QEC_ROUNDS (default 1), QEC_PL0_MHZ (default 150), MEMMAX
(default 12G), JOBS (default 4) and VIVADO (default `/tools/Xilinx/2025.2/Vivado/bin/vivado`).
d7_r7 and d9_r9 used `QEC_PL0_MHZ=125` with MEMMAX 20G and 28G. OUT_DIR receives
`qec_zcu104.bit`, `qec_zcu104.xsa` (with `qec_bd.hwh` inside), `SUMMARY.txt`, `build.log` and
`reports/`. Exit code 0 means pass, 2 means the bitstream was written but timing is not met, and
any other code is a flow failure.

Out-of-context runs of `qec_top` alone:

```sh
boards/zcu104/run_ooc.sh cc "3 5 7 9 11"     # ROUNDS = 1, 6.667 ns
boards/zcu104/run_ooc.sh phen "3 5"          # ROUNDS = D
python3 tools/ooc_table.py build/ooc
```

Integrated testbench (XSim 2025.2), framer plus decoder:

```sh
INTEG_DATA=$PWD/build/integ_d3_r1 sim/xsim/integ/run_integ.sh all
INTEG_DATA=$PWD/build/integ_d5_r5 QEC_D=5 QEC_ROUNDS=5 sim/xsim/integ/run_integ.sh all
```

`qec_top` wave views, d = 3 (RTL or the out-of-context netlist):

```sh
sim/xsim/waves/build_waves.sh compile rtl
sim/xsim/waves/build_waves.sh run rtl
sim/xsim/waves/build_waves.sh wcfg rtl
sim/xsim/waves/open_waves.sh rtl
```

</details>

## Waveforms

XSim 2025.2. The integrated testbench (`sim/xsim/integ`) drives the real framer and the real
decoder shell `qec_axi` from models of the AXI DMA stream ports and an AXI-Lite host. It does not
simulate the AXI DMA IP, the SmartConnects or the PS.

**End to end, d5_r5 (one transfer of 4 shots).** The host writes the setup registers and
enables the decoder (marker E). One DMA transfer carries 4 shots in 8 beats, with one DMA TLAST
(marker L). The framer cuts it into 4 packets, the decoder returns 4 results, and BATCH_DONE and
irq rise with the last result beat (marker Q).

![End to end d5_r5 overview](docs/images/wave_01_end_to_end_d5_r5_overview.png)

**Result stream of the same run.** Each result is 5 beats: a header and 4 correction beats.
Markers R0 to R3 sit on the headers: SEQ 0 to 3, NUM_EVENTS 4, 4, 2, 2 and CYCLES 32, 50, 46, 46.
The corrections and predictions are byte-identical to the reference model.

![End to end d5_r5 results](docs/images/wave_02_end_to_end_d5_r5_results.png)

**The decoder alone, one d = 3 shot.** `qec_top` RTL. One syndrome beat (TDATA 0x6) arrives at
marker I. The controller state machine (`qec_ctrl`) passes S_SETTLE, S_MERGE and S_REFLOOD and
returns to S_IDLE after one grow step. The header (CYCLES 25) leaves at marker O, then the correction beat 0x10: edge 4.

![qec_top RTL, one d = 3 code-capacity shot](docs/images/wave_03_decoder_qec_top_d3_one_shot.png)

**The framer at BEATS 2, d5_r5.** d5_r5 has 72 detector bits per shot, so a shot is 2 beats. The
DMA sends 8 beats with one TLAST; the framer raises TLAST on every second beat, so the decoder
sees exactly 4 packets (markers S0 to S3).

![MM2S framer at BEATS 2, d5_r5](docs/images/wave_04_mm2s_framer_beats2_d5_r5.png)

## Interface

[SPEC.md](SPEC.md) is the full specification. The tables below are the parts a host needs.

<details>
<summary>Shot and result format, header fields, sizes per (d, rounds)</summary>

- **One shot** is one packet of BEATS 64-bit beats on s_axis. Detector bit zd is bit zd % 64 of
  beat zd / 64. TLAST is set on the last beat. A packet with the wrong length is not decoded; its
  result has LEN_ERR = 1 and an all-zero correction.
- **One result** is RES_BEATS 64-bit beats on m_axis: one header beat, then the correction. Edge e
  is bit e % 64 of correction beat e / 64. Results leave in input order.
- **m_axis TLAST** closes a batch of BATCH_LEN results, not each result.

| Bits | Field | Meaning |
|---|---|---|
| [0] | PRED_OBS0 | Predicted flip of logical observable 0. 0 when LEN_ERR or OVERFLOW is 1. |
| [1] | LEN_ERR | The input packet length was not BEATS. |
| [2] | OVERFLOW | The watchdog stopped the decode of this shot. |
| [7:3] | reserved | 0 |
| [23:8] | NUM_EVENTS | Number of detection events in the shot. 0 when LEN_ERR is 1. |
| [31:24] | SEQ | Result sequence number, modulo 256. |
| [63:32] | CYCLES | Clock cycles from the edge that accepts the last input beat of the shot to the first edge where the header is valid on m_axis. |

Example, d = 3 code capacity: detectors Z1 and Z2 fire, so the shot is the single beat 0x6. One X
error on data qubit 4 explains both events. The decoder returns a header with low word
0x0000_0200 (NUM_EVENTS 2, PRED_OBS0 0) and the correction beat 0x10, which is edge 4.

Sizes per shot (SPEC 2.1): NZDET detector bits, BEATS input beats, NEDGE correction bits,
RES_BEATS result beats.

Code capacity (1 round):

| d | NZDET | BEATS | NEDGE | RES_BEATS |
|---|---|---|---|---|
| 3 | 4 | 1 | 9 | 2 |
| 5 | 12 | 1 | 25 | 2 |
| 7 | 24 | 1 | 49 | 2 |
| 9 | 40 | 1 | 81 | 3 |
| 11 | 60 | 1 | 121 | 3 |

Phenomenological (d rounds):

| d | NZDET | BEATS | NEDGE | RES_BEATS |
|---|---|---|---|---|
| 3 | 16 | 1 | 48 | 2 |
| 5 | 72 | 2 | 210 | 5 |
| 7 | 192 | 3 | 560 | 10 |
| 9 | 400 | 7 | 1,170 | 20 |
| 11 | 720 | 12 | 2,112 | 34 |

</details>

<details>
<summary>Registers, address map and the host procedure</summary>

The 4 KB register window sits at 0xA000_0000. All registers are 32 bits.

| Offset | Name | Access | Content |
|---|---|---|---|
| 0x000 | CTRL | RW | bit 0 ENABLE, bit 1 CLEAR (counters), bit 2 IRQ_EN |
| 0x004 | STATUS | R, W1C | bit 0 BUSY, bit 1 BATCH_DONE, bit 2 ERR_SEEN |
| 0x008 | ID | R | 0x5145_4344 ("QECD") |
| 0x00C | VERSION | R | 0x0001_0000 |
| 0x010 to 0x01C | D, ROUNDS, NZDET, BEATS | R | Build parameters |
| 0x020 | BATCH_LEN | RW | Results per output packet (TLAST) |
| 0x024 | HIST_SHIFT | RW | Bin width of the latency histogram, 2^HIST_SHIFT cycles |
| 0x028 to 0x030 | CLK_MHZ, RES_BEATS, NEDGE | R | Build parameters |
| 0x040 to 0x064 | SHOTS_IN, SHOTS_DONE, LEN_ERRS, OVERFLOWS, PRED_ONES, EVENTS_TOTAL, CYCLES_LAST, CYCLES_MAX, CYCLES_SUM | R | Saturating counters |
| 0x080 to 0x0BC | HIST[0] to HIST[15] | R | Latency histogram of the header CYCLES field |

W1C: write 1 to a bit to clear it. `irq` = CTRL.IRQ_EN and STATUS.BATCH_DONE.

| Address space | Segment | Base | High | Size |
|---|---|---|---|---|
| ps, M_AXI_HPM0_FPD | `qec/s_axi/reg0` | 0xA000_0000 | 0xA000_0FFF | 4 KB |
| ps, M_AXI_HPM0_FPD | `axi_dma_0/S_AXI_LITE/Reg` | 0xA001_0000 | 0xA001_FFFF | 64 KB |
| axi_dma_0, Data_MM2S | `ps/SAXIGP2/HP0_DDR_LOW` | 0x0000_0000 | 0x7FFF_FFFF | 2 GB |
| axi_dma_0, Data_S2MM | `ps/SAXIGP3/HP1_DDR_LOW` | 0x0000_0000 | 0x7FFF_FFFF | 2 GB |

Interrupts reach PS input pl_ps_irq0: bit 0 mm2s_introut, bit 1 s2mm_introut, bit 2 the `qec` irq.

Host procedure for one batch of S shots (SPEC 2.5):

1. With ENABLE = 0, read NZDET, BEATS, RES_BEATS and NEDGE and check them against the shot file.
2. Write BATCH_LEN = S. Write CLEAR when counters for this batch alone are wanted.
3. Arm S2MM for S x RES_BEATS x 8 bytes. Write ENABLE = 1.
4. Start one MM2S transfer of S x BEATS x 8 bytes.
5. Wait for S2MM done. Write ENABLE = 0, wait for BUSY = 0, then read the counters.

</details>

## Repository layout

```
SPEC.md              specification: conventions, registers, decode, graph, algorithm, interface, files
rtl/                 decoder RTL (SystemVerilog) and rtl/qec_axi.v, the Verilog-2001 block-design shell
model/               Python reference model, graph builder, compare and invariant checks
sim/                 Verilator testbench, sim/regress.sh, self-tests, exhaustive sweeps, unit benches
sim/xsim/            XSim netlist runs, wave views, integrated testbench
boards/zcu104/       build.sh and build_bd.tcl (block design and bitstream), the MM2S framer, OOC runs
sw/                  board host and smoke test (PYNQ), shot packing and result parsing
tools/               shot generation (Stim), baselines, logical error counting, threshold plots
build/               committed evidence files, results (ler.csv) and plots
docs/                build summaries, OOC tables, netlist compares, images
```

## Tool versions

Vivado and XSim 2025.2, Verilator 5.020, Python 3.12.3, Stim and sinter 1.16.0, PyMatching 2.4.0,
pytest 9.2.0, matplotlib 3.11.2.

## Status and limitations

| Area | State |
|---|---|
| RTL and reference model | Done. Same results on every simulated shot. |
| Bitstreams | Done. Ten configurations meet timing in Vivado 2025.2. |
| Board bring-up | Next. `tools/make_board_bundle.py` packs a d3_r1 board package (bitstream, overlay, smoke test, one shot file); it has not run on a board. |
| Hardware latency and logical error rate | After bring-up. No hardware number is claimed in this README. |
| Weighted edges and circuit-level noise | Planned for v2 ([SPEC.md](SPEC.md) section 4). |

Limitations today:

- Bitstream was successfully generated but has not been run on a board. Every latency and accuracy number here comes from simulation.
- The graph is unweighted and the noise is bit flips (code capacity or phenomenological). There is
  no circuit-level noise model yet, which is the noise model most papers compare on.
- One bitstream decodes one (d, rounds) pair. Changing the size means a new build.
- Union-Find makes more logical errors than minimum-weight matching: 1.18 to 2.35 times more at
  the points in the accuracy table. The largest ratio in `ler.csv` is 2.65 (phenomenological,
  d = 11, p = 0.5%), from only 53 and 20 errors.
- Timing slack is thin in some builds (0.003 ns setup at d5_r5, 0.005 ns hold at d3_r1).
- The XCZU7EV is also on the ZCU106 board. The design has not been built or run there.
- The code is released under the MIT License ([LICENSE](LICENSE)), without warranty.

## References

- N. Delfosse and N. H. Nickerson, "Almost-linear time decoding algorithm for topological codes",
  [arXiv:1709.06218](https://arxiv.org/abs/1709.06218). The Union-Find decoder.
- N. Liyanage, Y. Wu, S. Tagare and L. Zhong, "FPGA-based Distributed Union-Find Decoder for
  Surface Codes", [arXiv:2406.08491](https://arxiv.org/abs/2406.08491). Helios, the distributed
  form this RTL follows.
- N. Liyanage, Y. Wu, A. Deters and L. Zhong, "Scalable Quantum Error Correction for Surface
  Codes using FPGA", [arXiv:2301.08419](https://arxiv.org/abs/2301.08419). The
  first Helios paper.
- B. Barber et al., "A real-time, scalable, fast and highly resource efficient decoder for a
  quantum computer", [arXiv:2309.05558](https://arxiv.org/abs/2309.05558). Collision Clustering.
- C. Gidney, "Stim: a fast stabilizer circuit simulator", Quantum 5, 497 (2021),
  [arXiv:2103.02202](https://arxiv.org/abs/2103.02202).
- O. Higgott and C. Gidney, "Sparse Blossom: correcting a million errors per core second with
  minimum-weight matching", [arXiv:2303.15933](https://arxiv.org/abs/2303.15933). PyMatching 2.
- P. Das, C. A. Pattison, S. Manne, D. Carmean, K. Svore, M. Qureshi and N. Delfosse, "A Scalable
  Decoder Micro-architecture for Fault-Tolerant Quantum Computing",
  [arXiv:2001.06598](https://arxiv.org/abs/2001.06598). A pipelined Union-Find decoder design.
- Y. Wu, N. Liyanage and L. Zhong, "Micro Blossom: Accelerated Minimum-Weight Perfect Matching
  Decoding for Quantum Error Correction", [arXiv:2502.14787](https://arxiv.org/abs/2502.14787).
- Y. Wu and L. Zhong, "Fusion Blossom: Fast MWPM Decoders for QEC",
  [arXiv:2305.08307](https://arxiv.org/abs/2305.08307).

## Cite

```bibtex
@software{bagshaw_qec_2026,
  author  = {John Bagshaw},
  title   = {qec: a quantum error correction decoder on an FPGA (Union-Find, surface code, AMD ZCU104)},
  year    = {2026},
  version = {v1},
  url     = {https://github.com/taitashaw/qec-decoder}
}
```
