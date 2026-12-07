# qec: a Union-Find surface-code decoder for the AMD ZCU104 (specification v1.0, 22 Nov 2026)

qec decodes the rotated surface code in a Z-basis memory experiment. The host streams the Z-type detection events of one shot into `qec_top` over AXI4-Stream; `qec_top` returns a header (predicted logical flip, flags, cycle count) and the full correction as one bit per edge of the decoding graph. Two modes: code capacity (ROUNDS = 1) and phenomenological noise (ROUNDS = D).

This document is the single source of truth. The RTL and the Python reference model are written separately from it. They must agree on every correction bit, every header field except CYCLES, and every counter the model checks.

Status: v1.0. Conformance check 0.9 passed against real Stim 1.16.0 on 22 Nov 2026 in a separate
run (0.9 gives the counts). The repository test named in 0.9
(tools/tests/test_conventions.py::test_detector_map_matches_stim) makes the same check and passes.

## 0. Conventions

### 0.1 Integer rules

- All values are unsigned integers unless a line says otherwise. No fixed point, no floats.
- `a // b` is floor division with a >= 0 and b > 0. `a % b` is the matching remainder.
- `ceil_div(a, b)` = (a + b - 1) // b.
- `bit(w, k)` = (w >> k) & 1. Bit 0 is the least significant bit.
- `popcount(v)` = number of 1 bits in v.
- Every counter in section 1 is 32 bits and saturates at 0xFFFF_FFFF. It never wraps.
- Intermediate results keep full precision. Any width the RTL picks must give the same result as
  unbounded integers for every input this spec allows.

### 0.2 Code distance and rounds

- D is the code distance. Supported set: D in {3, 5, 7, 9, 11}. D is odd. D = 13 is a stretch
  goal: the OOC sweep closed its gate (docs/estimates_vs_measured.md), and no D = 13 bitstream is built.
- ROUNDS is the number of Stim stabilizer rounds. Supported set: ROUNDS in {1, D}.
  - ROUNDS = 1 is the code-capacity case (mode A): data errors only, perfect measurement.
  - ROUNDS = D is the phenomenological case (mode B): data errors plus measurement flips at the
    same p.
- D and ROUNDS are build parameters in rtl/qec_pkg.sv, set by the Verilog defines QEC_D and
  QEC_ROUNDS (5.1). One bitstream or one Verilator build decodes one (D, ROUNDS) pair. Registers
  D and ROUNDS (section 1) report them; they are read only.
- Derived constants (used everywhere below):

      HZ     = (D - 1) // 2            Z-type stabilizers per column
      NZ     = (D*D - 1) // 2          Z-type stabilizers (also X-type count NX = NZ)
      NM     = D*D - 1                 all stabilizers (measure qubits)
      N_DET  = ROUNDS * NM             detectors in the Stim circuit (all types)
      NZT    = 1 if ROUNDS == 1 else ROUNDS + 1    Z-detector layers kept (0.5)
      NZDET  = NZT * NZ                Z-type detectors kept: the bits of one shot
      BEATS  = ceil_div(NZDET, 64)     64-bit input stream beats per shot (section 5)
      NBYTES = ceil_div(NZDET, 8)      bytes per shot in a shots/*.dets.b8 file
      ESTRIDE   = D*D + NZ             edges per layer block (3.5)
      NEDGE     = NZT*D*D + (NZT - 1)*NZ    edges of the decoding graph (3.5 owns it)
      EBEATS    = ceil_div(NEDGE, 64)  64-bit edge-vector beats per result (section 5)
      RES_BEATS = 1 + EBEATS           64-bit result beats per shot: header beat plus edge beats

  NEDGE, EBEATS and RES_BEATS per D are tabulated in 2.1.

  Values (computed from the formulas above):

  | D | NZ | ROUNDS=1: N_DET / NZDET / BEATS / NBYTES | ROUNDS=D: N_DET / NZDET / BEATS / NBYTES |
  |---|---|---|---|
  | 3 | 4 | 8 / 4 / 1 / 1 | 24 / 16 / 1 / 2 |
  | 5 | 12 | 24 / 12 / 1 / 2 | 120 / 72 / 2 / 9 |
  | 7 | 24 | 48 / 24 / 1 / 3 | 336 / 192 / 3 / 24 |
  | 9 | 40 | 80 / 40 / 1 / 5 | 720 / 400 / 7 / 50 |
  | 11 | 60 | 120 / 60 / 1 / 8 | 1320 / 720 / 12 / 90 |
  | 13 (stretch) | 84 | 168 / 84 / 2 / 11 | 2184 / 1176 / 19 / 147 |

### 0.3 The circuit these conventions describe

Every shot comes from the Stim circuit

    stim.Circuit.generated("surface_code:rotated_memory_z", distance=D, rounds=ROUNDS, <noise args>)

Noise arguments add error instructions only. They do not add, remove or reorder detectors, so
the map in 0.5 holds for every noise setting. The noise settings per experiment belong to
section 6 and tools/gen_shots.py.

Memory Z: data qubits start in |0>, Z-type stabilizers give the deterministic detectors, and an
X error on a data qubit flips Z-type detectors. The decoder uses Z-type detectors only (section 4).
X-type detectors exist in the Stim circuit (rounds 1 to ROUNDS - 1). tools/gen_shots.py drops
them (0.6), so they never reach qec_top.

### 0.4 Lattice coordinates

All coordinates are Stim's own QUBIT_COORDS and DETECTOR coordinates: even integers for
stabilizers, odd integers for data qubits. Integer grid indices (i, j) and (a, b) are used below.

Data qubits:
- Data qubit (i, j), with i in [0, D-1] and j in [0, D-1], sits at (x, y) = (2i + 1, 2j + 1).
- Data index q = j*D + i, q in [0, D*D - 1]. This is the order of Stim's final data
  measurements (Stim sorts data qubits by its qubit index (2i + 1) + j*(2D + 1), which is
  ordered by j, then i).

Stabilizers (measure qubits):
- A stabilizer (a, b), with a in [0, D] and b in [0, D], sits at (x, y) = (2a, 2b).
- It is Z-type when a % 2 == b % 2, and X-type otherwise.
- It exists only if it passes the Stim filter: an X-type stabilizer needs 1 <= a <= D-1; a Z-type
  stabilizer needs 1 <= b <= D-1. (Stim: skip when `on_boundary_1 && parity` or
  `on_boundary_2 && !parity`.)

Z-type stabilizer index zi, zi in [0, NZ - 1] (this is Stim's std::set order: by x, then y):

    zi = a*HZ + (b - 1) // 2
    inverse:  a = zi // HZ ;  m = zi % HZ ;  b = 2*m + 2 - (a % 2)

So Z-type stabilizers fill D + 1 columns (a = 0 to D) of HZ each. Column a even holds
b = 2, 4, ..., D-1; column a odd holds b = 1, 3, ..., D-2.

X-type stabilizer index xi, xi in [0, NZ - 1] (Stim set order, by x then y):

    xi = (a - 1)*((D + 1) // 2) + b // 2
    inverse:  a = 1 + xi // ((D+1)//2) ;  m = xi % ((D+1)//2) ;  b = 2*m + 1 - (a % 2)

Neighbours: stabilizer (a, b) checks the data qubits (i, j) with i in {a-1, a} and j in {b-1, b},
keeping only those inside [0, D-1] x [0, D-1]. Z-type stabilizers with a = 0 or a = D have weight
2; all other Z-type stabilizers have weight 4.

Logical observable 0 (memory Z): the parity of the final Z measurements of data qubits with j = 0,
that is q = 0, 1, ..., D-1 (Stim: data with y == 1 go into `z_observable`). There is exactly one
observable.

d = 3 example (all coordinates are Stim (x, y)):

    Data:  d0 (1,1)  d1 (3,1)  d2 (5,1)
           d3 (1,3)  d4 (3,3)  d5 (5,3)
           d6 (1,5)  d7 (3,5)  d8 (5,5)
    Z-type: Z0 (0,4)  Z1 (2,2)  Z2 (4,4)  Z3 (6,2)     (Zn has zi = n)
    X-type: X0 (2,0)  X1 (2,4)  X2 (4,2)  X3 (4,6)     (Xn has xi = n)
    Z0 checks d3, d6. Z1 checks d0, d1, d3, d4.
    Z2 checks d4, d5, d7, d8. Z3 checks d2, d5.
    Observable 0 = d0 xor d1 xor d2.

### 0.5 Detector index to (x, y, t)

Stim numbers detectors in the order the DETECTOR instructions appear, and each SHIFT_COORDS adds
to the third coordinate of later detectors. The generator emits three groups. Detector index k is
in [0, N_DET - 1]. The time coordinate t is in [0, ROUNDS].

    Group 1, k in [0, NZ - 1]:                      Z-type, t = 0, zi = k
    Group 2, k in [NZ, NZ + (ROUNDS-1)*NM - 1]:     all types, t = 1 + (k - NZ) // NM,
                                                     row-major slot s = (k - NZ) % NM
    Group 3, k in [NZ + (ROUNDS-1)*NM, N_DET - 1]:  Z-type, t = ROUNDS,
                                                     zi = k - NZ - (ROUNDS-1)*NM

Group 2 slot s to stabilizer (a, b) (Stim sorts measure qubits by its qubit index 2a + b*(2D+1),
which is ordered by b, then a):

    if s < HZ:                     b = 0 ;  a = 2*s + 1                 (X-type)
    elif s < HZ + D*(D-1):         s2 = s - HZ ; b = 1 + s2 // D ; a = s2 % D + (b % 2)
    else:                          b = D ;  a = 2*(s - HZ - D*(D-1)) + 2  (X-type)
    type = Z if a % 2 == b % 2 else X ;  (x, y) = (2a, 2b)

Group 1 and group 3 use the zi order of 0.4 (by x, then y). Group 2 uses row order (by y, then x).
The two orders differ. Both are fixed by Stim; this spec copies them and does not reorder.

Meaning of t:
- t = 0: first round measurement of each Z-type stabilizer, compared with the reset value.
- 1 <= t <= ROUNDS - 1: round t compared with round t - 1, for every stabilizer.
- t = ROUNDS: Z-type stabilizer value rebuilt from the final data measurements, compared with the
  last round.
- With ROUNDS = 1 there is no group 2. Group 3 then has t = 1.

Canonical Z-detector index (used by the model, the testbench and section 4):

    zd = t*NZ + zi ,  zd in [0, NZDET - 1]

Layers kept: with ROUNDS = D, every Z-type detector is kept, t in [0, D] (D + 1 layers). With
ROUNDS = 1 (code capacity), only the t = 0 layer is kept. Under perfect measurement the t = 1
layer of a ROUNDS = 1 circuit carries no new information, so it is dropped.

The function `stim_to_zd(k)` returns zd for a kept Z-type detector k. It returns NONE for an
X-type detector, and for a t = 1 detector when ROUNDS = 1. tools/gen_shots.py applies it, so the
shot files and the input stream carry only the NZDET kept bits, in zd order (0.6).

d = 3, ROUNDS = 1 (N_DET = 8, NZDET = 4): k = 0..3 are (0,4,0) (2,2,0) (4,4,0) (6,2,0), that is
zi 0..3 at t = 0, zd = k; k = 4..7 are the same four places at t = 1, stim_to_zd = NONE.

d = 3, ROUNDS = 3 (N_DET = 24):

| k | (x, y, t) | type | zd |
|---|---|---|---|
| 0 | (0,4,0) | Z | 0 |
| 1 | (2,2,0) | Z | 1 |
| 2 | (4,4,0) | Z | 2 |
| 3 | (6,2,0) | Z | 3 |
| 4 | (2,0,1) | X | NONE |
| 5 | (2,2,1) | Z | 5 |
| 6 | (4,2,1) | X | NONE |
| 7 | (6,2,1) | Z | 7 |
| 8 | (0,4,1) | Z | 4 |
| 9 | (2,4,1) | X | NONE |
| 10 | (4,4,1) | Z | 6 |
| 11 | (4,6,1) | X | NONE |
| 12 to 19 | as 4 to 11 with t = 2 | | 9, 11, 8, 10 for k = 13, 15, 16, 18 |
| 20 | (0,4,3) | Z | 12 |
| 21 | (2,2,3) | Z | 13 |
| 22 | (4,4,3) | Z | 14 |
| 23 | (6,2,3) | Z | 15 |

### 0.6 Bit order of a shot

A shot is the NZDET kept Z-detection events of one decode (0.5), in zd order, plus the one
observable flip that Stim reports for it.

Shot files use Stim's b8 and 01 formats (section 6 names the files
shots/d{D}_r{R}_p{PPPP}_s{SEED}.dets.b8 and .obs.01); the .dets.b8 file holds NZDET bits per
shot, not N_DET:
- Detection events, b8: shot n takes NBYTES bytes starting at byte n*NBYTES. Z-detector zd is
  `bit(byte[n*NBYTES + zd // 8], zd % 8)`. Padding bits (zd >= NZDET in the last byte) are 0.
- Observable flips, b8: one byte per shot (one observable); the flip is bit 0, bits 7:1 are 0.
- Observable flips, 01: one line per shot, the character '0' or '1', then '\n'.

Stream order (section 5): the host turns shot n into BEATS 64-bit words. Word w holds Z-detectors
64w to 64w + 63; Z-detector zd is `bit(word[zd // 64], zd % 64)`. Equivalently, the NBYTES b8
bytes are copied in order and followed by 8*BEATS - NBYTES zero bytes; byte p of the shot is
TDATA[8*(p%8)+7 : 8*(p%8)] of beat p // 8 (little-endian, which is how the A53 stores a
uint64_t). Bits zd >= NZDET are 0 on the wire and the hardware ignores them.

Logical error rule (used by tools/threshold.py and by the planned board run): shot n is a logical error when
the result header field PRED_OBS0 (section 5) differs from the observable flip of shot n, or when
the header has LEN_ERR = 1 or OVERFLOW = 1.

### 0.7 Clock, reset and timing words

- One clock, aclk. Target 150 MHz (pl_clk0). A D that fails timing at 150 MHz is
  re-run at 125 MHz, then at 100 MHz. The build value comes from the Verilog define QEC_CLK_MHZ
  (default 150, 5.1) and is read back in register CLK_MHZ.
- aresetn is active low and synchronous to aclk.
- "Edge e" means the rising edge of aclk number e. A handshake on a stream "happens at edge e"
  when TVALID and TREADY are both 1 at edge e.

### 0.8 What the model checks

The Python model (model/qec_model.py) reproduces bit for bit: every result header's PRED_OBS0,
LEN_ERR, OVERFLOW, NUM_EVENTS and SEQ fields, every bit of the correction edge vector (5.4), and
the counters SHOTS_IN, SHOTS_DONE, LEN_ERRS,
OVERFLOWS, PRED_ONES and EVENTS_TOTAL. The timing words (CYCLES field, CYCLES_LAST, CYCLES_MAX,
CYCLES_SUM, HIST) are implementation defined and not compared with the model. They are checked
for consistency instead (1.4).

### 0.9 Conformance check of this section (must pass first)

A test compares 0.4 to 0.6 with real Stim output, for every D in {3, 5, 7, 9, 11, 13, 15} and ROUNDS
in {1, D}:
- `circuit.get_detector_coordinates()` equals [(x, y, t) from 0.5 for k in range(N_DET)].
- `circuit.num_detectors == N_DET` and `circuit.num_observables == 1`.
- The data qubits in the OBSERVABLE_INCLUDE targets are exactly q = 0..D-1 (coordinates
  (2i+1, 1)).
- A single X_ERROR on data qubit q, inserted before the first round of a noiseless circuit,
  fires exactly the t = 0 Z-type detectors whose stabilizers neighbour q (0.4), checked with
  `circuit.compile_detector_sampler()`.
- `stim_to_zd` maps exactly NZDET of the N_DET detectors, one to one, onto [0, NZDET - 1].

Test name:
`tools/tests/test_conventions.py::test_detector_map_matches_stim`. It stays a required gate before
RTL work, so a future Stim release that reorders detectors is caught.

Result: PASSED with Stim 1.16.0 (PyMatching 2.4.0, sinter 1.16.0, numpy 2.5.5, Python 3.12.3),
22 Nov 2026, for all 14 pairs D in {3, 5, 7, 9, 11, 13, 15},
ROUNDS in {1, D}:
- coordinate mismatches 0 and Z/X type mismatches 0 (checked two ways: noise sensitivity and the
  H gates on the measure qubit) in every pair; Stim num_detectors equals N_DET in all 14 pairs
  (ROUNDS = 1 then ROUNDS = D: D = 3: 8, 24; D = 5: 24, 120; D = 7: 48, 336; D = 9: 80, 720;
  D = 11: 120, 1320; D = 13: 168, 2184; D = 15: 224, 3360);
- observable targets exactly q = 0..D-1 in 14 of 14 pairs;
- single X_ERROR mismatches 0 of D*D in every pair;
- a circuit with all four noise arguments at 0.01 has the same detector list in 14 of 14 pairs
  (the claim of 0.3);
- negative controls fail as they must (group 2 in x-then-y order: 96 coordinate and 96 type
  mismatches at D = 5, ROUNDS = 5; Z and X swapped: 120 type mismatches).

No change to 0.4 or 0.5 was needed. One limit: that run checked the zd bijection with the older
  count NZDET = (ROUNDS + 1)*NZ for ROUNDS = 1. The ROUNDS = 1 bijection of this version (only the
  t = 0 layer, zd = k for k < NZ) follows from group 1 of 0.5 with 0 coordinate mismatches, and the
  repository test must check it directly.

---

## 1. Memory map (AXI4-Lite, byte addresses, 32-bit words, 4 KB window at 0xA000_0000)

The control window is 4 KB at 0xA000_0000 (PS M_AXI_HPM0_FPD through a SmartConnect). Syndromes and results do not use this window; they use the AXI DMA streams
of section 5.

### 1.1 Registers

| Offset | Name | Access | Reset | Meaning |
|---|---|---|---|---|
| 0x000 | CTRL | RW | 0 | bit0 ENABLE: 1 lets qec_top accept the first beat of a new shot; 0 stops new shots at a shot boundary (a shot in progress finishes and its result is sent). bit1 CLEAR: write 1 to clear the counters 0x040 to 0x0BC, the batch counter and STATUS bits 1 and 2; self-clearing, reads 0; acted on only when STATUS.BUSY = 0, ignored otherwise. bit2 IRQ_EN. Bits 31:3 read 0. |
| 0x004 | STATUS | R/W1C | 0 | bit0 BUSY (R): 1 from the edge a shot's first beat is accepted until the edge the last beat of its result is accepted, or while any shot is in flight. bit1 BATCH_DONE (W1C): set at the edge the last beat (beat RES_BEATS - 1) of a result is accepted with TLAST = 1 (2.4). bit2 ERR_SEEN (W1C): set at the edge the last beat (beat RES_BEATS - 1) of a result whose header has LEN_ERR = 1 or OVERFLOW = 1 is accepted. Write 1 to bit1 or bit2 to clear it. Other bits read 0. |
| 0x008 | ID | R | | Constant 0x5145_4344 ("QECD"). |
| 0x00C | VERSION | R | | Constant 0x0001_0000 (SPEC v1.0: [31:16] major, [15:0] minor). |
| 0x010 | D | R | | Build parameter D (qec_pkg::D). |
| 0x014 | ROUNDS | R | | Build parameter ROUNDS (qec_pkg::ROUNDS). |
| 0x018 | NZDET | R | | Z-detector bits per shot (0.2). |
| 0x01C | BEATS | R | | ceil_div(NZDET, 64), input beats per shot. |
| 0x020 | BATCH_LEN | RW | 1 | [15:0] results per output packet. m_axis_tlast = 1 on the last beat of every BATCH_LEN-th result (5.4). 0 acts as 1. Bits 31:16 read 0. |
| 0x024 | HIST_SHIFT | RW | 0 | [4:0] histogram bin width is 2^HIST_SHIFT cycles (1.3). Bits 31:5 read 0. |
| 0x028 | CLK_MHZ | R | | Build parameter qec_pkg::CLK_MHZ (150, or 125 or 100 when 0.7 lowers it). |
| 0x02C | RES_BEATS | R | | 1 + ceil_div(NEDGE, 64), result beats per shot (0.2, 2.3). |
| 0x030 | NEDGE | R | | Edges in the decoding graph (3.5), the bits of the correction edge vector. |
| 0x040 | SHOTS_IN | R | 0 | Shots whose TLAST input beat was accepted. |
| 0x044 | SHOTS_DONE | R | 0 | Results sent: results whose last beat (beat RES_BEATS - 1) was accepted on m_axis. |
| 0x048 | LEN_ERRS | R | 0 | Results sent whose header has LEN_ERR = 1. |
| 0x04C | OVERFLOWS | R | 0 | Results sent whose header has OVERFLOW = 1. |
| 0x050 | PRED_ONES | R | 0 | Results sent whose header has PRED_OBS0 = 1. |
| 0x054 | EVENTS_TOTAL | R | 0 | Sum of the header NUM_EVENTS fields over results sent. |
| 0x058 | CYCLES_LAST | R | 0 | Header CYCLES field of the last result sent. |
| 0x05C | CYCLES_MAX | R | 0 | Largest header CYCLES field over results sent since the last CLEAR. |
| 0x060 | CYCLES_SUM_LO | R | 0 | [31:0] of the 64-bit sum of CYCLES fields (saturates at 2^64 - 1). |
| 0x064 | CYCLES_SUM_HI | R | 0 | [63:32] of the same sum. |
| 0x080 + 4k | HIST[k], k = 0..15 | R | 0 | Count of results sent whose header CYCLES field falls in bin k (1.3). |

"Sent": a result is sent at the edge its last beat (beat RES_BEATS - 1) is accepted on m_axis
(eR of 2.4). Every counter except SHOTS_IN updates at that edge, from that result's header
fields. SHOTS_IN updates at the input TLAST handshake.

### 1.2 Access rules

- Registers marked RW keep the written value and read it back. The RTL stores only the bits
  listed; other bits read 0.
- Reads of unmapped offsets return 0. Writes to unmapped or read-only offsets are ignored.
  Every response is OKAY. Byte strobes are ignored (the host writes full words).
- The host writes BATCH_LEN and HIST_SHIFT only while CTRL.ENABLE = 0 and STATUS.BUSY = 0.
- The host reads the counters only while CTRL.ENABLE = 0 and STATUS.BUSY = 0. Then all counters
  are stable and CYCLES_SUM_LO and CYCLES_SUM_HI belong to the same sum. Reads while busy return
  some recent value and are never compared.
- A CLEAR does not change CTRL.ENABLE, CTRL.IRQ_EN, BATCH_LEN or HIST_SHIFT.
- The host writes CTRL.CLEAR = 1 only while CTRL.ENABLE = 0, and with bit 0 = 0 in the same
  write. Otherwise the counter values are not defined: a shot that starts at the write edge can
  lose its SHOTS_IN increment to the clear. The RTL guard,
  wr_clear gated on CTRL.ENABLE = 0 and write bit 0 = 0, is a v2 item. sw/qec_host.py and
  sw/tests/fake_qec.py raise on such a write.

### 1.3 Latency histogram

For each result sent (1.1) whose header has CYCLES = c:

    bin = min(c >> HIST_SHIFT, 15)
    HIST[bin] += 1 (saturating)

Bin 15 collects everything at or above 15 * 2^HIST_SHIFT cycles.

### 1.4 Consistency rules for the timing words (checked by the testbench; the planned board gate will also check them)

After a run of S shots that ended with CTRL.ENABLE = 0 and STATUS.BUSY = 0, with no CLEAR during
the run and no counter saturated:
- SHOTS_IN = SHOTS_DONE = S.
- HIST[0] + ... + HIST[15] = S.
- CYCLES_MAX equals the largest CYCLES field among the S result headers, and CYCLES_LAST the last.
- CYCLES_SUM equals the sum of the S CYCLES fields.
- CYCLES_MAX lies in bin min(CYCLES_MAX >> HIST_SHIFT, 15), and that bin is not 0, and every
  higher bin is 0.
- PRED_ONES, LEN_ERRS, OVERFLOWS and EVENTS_TOTAL equal the matching sums over the S result headers.

### 1.5 Other blocks in the board design (for reference, not part of qec_top)

| Base | Size | Block |
|---|---|---|
| 0xA000_0000 | 4 KB | qec_top AXI4-Lite (this section) |
| 0xA001_0000 | 64 KB | axi_dma_0 register space (Simple mode, no scatter gather) |

axi_dma_0 settings that follow from section 5: c_include_sg 0, c_m_axis_mm2s_tdata_width 64,
c_s_axis_s2mm_tdata_width 64, c_sg_length_width 26 (so one transfer can carry up to 2^26 - 1
bytes; the default is 14 bits, PG021 User Parameters table:
https://docs.amd.com/r/en-US/pg021_axi_dma/User-Parameters. Estimate: 14 bits allow 2^14 - 1 =
16,383 bytes, which is 16,383 // (8*BEATS) = 16,383 // 96 = 170 input shots at D = 11,
ROUNDS = 11). DMA data uses PS ports S_AXI_HP0_FPD and S_AXI_HP1_FPD.

MM2S framer. In Simple mode one MM2S transfer is one
packet: axi_dma_0 sets TLAST only on the last beat of the transfer. qec_top frames shots by
TLAST (5.3), so a batch of S > 1 shots in one transfer would reach it as one S * BEATS beat
packet and give one LEN_ERR result. The board design therefore places
`boards/zcu104/hdl/qec_mm2s_framer.v` (cell `mm2s_framer`, parameter BEATS, no address) between
axi_dma_0/M_AXIS_MM2S and qec/s_axis. TDATA, TVALID and TREADY pass straight through (no buffer,
no added cycle). Output TLAST = (beat count = BEATS - 1) or input TLAST. The count advances on
each handshake and returns to 0 after any output TLAST handshake and on reset, so a transfer
always closes its last shot and the next transfer starts aligned. The DMA TLAST only closes a
short last shot. build_bd.tcl sets BEATS = ceil_div(NZDET, 64) from D and ROUNDS (2.1) and
writes it to SUMMARY.txt; the board host checks register 0x01C against it. qec_top and
rtl/qec_axi.v do not change.

---

## 2. One decode

### 2.1 Sizes used in this section

    NZT       = 1 if ROUNDS == 1 else ROUNDS + 1     detector layers (3.2), 0.2
    NZDET     = NZT * NZ                             Z detectors per shot = bits the host sends
    NBYTES    = ceil_div(NZDET, 8)                   bytes per shot in a .dets.b8 file (6.2)
    BEATS     = ceil_div(NZDET, 64)                  64-bit input beats per shot
    NEDGE     = NZT * D*D + (NZT - 1) * NZ           edges of the decoding graph (3.5)
    EBEATS    = ceil_div(NEDGE, 64)                  64-bit edge-vector beats per result, 0.2
    RES_BEATS = 1 + EBEATS                           64-bit result beats per shot, 0.2

| D | Code capacity (ROUNDS = 1): NZDET / NBYTES / BEATS / NEDGE / RES_BEATS | Phenomenological (ROUNDS = D): NZDET / NBYTES / BEATS / NEDGE / RES_BEATS |
|---|---|---|
| 3 | 4 / 1 / 1 / 9 / 2 | 16 / 2 / 1 / 48 / 2 |
| 5 | 12 / 2 / 1 / 25 / 2 | 72 / 9 / 2 / 210 / 5 |
| 7 | 24 / 3 / 1 / 49 / 2 | 192 / 24 / 3 / 560 / 10 |
| 9 | 40 / 5 / 1 / 81 / 3 | 400 / 50 / 7 / 1170 / 20 |
| 11 | 60 / 8 / 1 / 121 / 3 | 720 / 90 / 12 / 2112 / 34 |
| 13 (stretch) | 84 / 11 / 2 / 169 / 4 | 1176 / 147 / 19 / 3458 / 56 |

(Computed from the formulas; arithmetic check for D = 11 phenomenological: NZT = 12,
NZDET = 12 * 60 = 720, NEDGE = 12 * 121 + 11 * 60 = 1452 + 660 = 2112,
RES_BEATS = 1 + ceil(2112 / 64) = 1 + 33 = 34.)

qec_pkg.sv gets these derived values (D and ROUNDS come from the Verilog defines QEC_D and
QEC_ROUNDS, default 3 and 1; 5.1 holds the full package listing):

    localparam int NZT       = (ROUNDS == 1) ? 1 : ROUNDS + 1;
    localparam int NZDET     = NZT * NZ;
    localparam int BEATS     = (NZDET + 63) / 64;
    localparam int ESTRIDE   = D*D + NZ;                       // edges per layer block (3.5)
    localparam int NEDGE     = NZT*D*D + (NZT - 1)*NZ;
    localparam int EBEATS    = (NEDGE + 63) / 64;
    localparam int RES_BEATS = 1 + EBEATS;

### 2.2 What the host sends (one shot = one input packet)

- One shot is the NZDET Z-detector bits of one decode, in zd order (0.5:
  zd = t*NZ + zi). Shot n of a .dets.b8 file (6.2) is the NBYTES bytes at byte offset n*NBYTES.
- The host sends one packet of BEATS beats on s_axis. Beat w carries zd = 64w to 64w + 63:
  zd is `bit(s_axis_tdata of beat zd // 64, zd % 64)`.
- Byte copy rule (same as 0.6, with NBYTES and BEATS): byte p of the shot record is
  TDATA[8*(p % 8) + 7 : 8*(p % 8)] of beat p // 8. The host appends 8*BEATS - NBYTES zero bytes.
  Bits zd >= NZDET are 0 on the wire and qec_top ignores them.
- TLAST = 1 on beat BEATS - 1 only. TKEEP is 8'hFF (ignored).
- A packet whose length is not BEATS is a length error, with 5.3's rules (longer: extra
  beats dropped until TLAST; shorter: ends at its TLAST). The shot is not decoded.
- The host sends no other per-shot data. D, ROUNDS and the graph are fixed by the bitstream.

### 2.3 What qec_top returns (one result = RES_BEATS beats)

Each accepted input packet produces exactly one result of RES_BEATS beats on m_axis, in input
order. The beats of one result are contiguous: after the header beat of shot n, the next
RES_BEATS - 1 beats on m_axis are shot n's edge beats. qec_top may hold TVALID low between beats
of a result; the host must not depend on gaps or on their absence.

Beat 0, the header (field positions exactly as 5.4):

| Bits | Field | Value |
|---|---|---|
| [0] | PRED_OBS0 | XOR of obs(e) over all e with corr[e] = 1 (3.6). 0 when LEN_ERR or OVERFLOW is 1. |
| [1] | LEN_ERR | 1 when the input packet length was not BEATS. |
| [2] | OVERFLOW | 1 when qec_core gave up on this shot (condition set in section 4). |
| [7:3] | reserved | 0 |
| [23:8] | NUM_EVENTS | popcount of the NZDET shot bits. 0 when LEN_ERR = 1. Largest value 1176 (D = 13, phenomenological), fits 16 bits. |
| [31:24] | SEQ | Low 8 bits of SHOTS_DONE before this header: the results whose last beat was accepted since reset or the last CLEAR (1.1, 5.4). |
| [63:32] | CYCLES | Decode latency, 2.4. Saturates at 0xFFFF_FFFF. Not compared with the model. |

Beats 1 to RES_BEATS - 1, the correction edge vector:

- corr[e] for edge e (edge order of 3.5) is `bit(TDATA of beat 1 + e // 64, e % 64)`.
- Bits e >= NEDGE in the last beat are 0.
- When LEN_ERR = 1 or OVERFLOW = 1, every edge beat is all zero. The result still has RES_BEATS
  beats, so the host's framing never changes.
- In every other case corr is the correction section 4 produces. It satisfies the invariant of
  3.6 (its syndrome equals the shot). The invariant is checked by the testbench on every shot.
  The planned board run will check it with tools after the run.

m_axis_tlast: the batch counter of 5.4 counts results, not beats. TLAST = 1 on the last beat
(beat RES_BEATS - 1) of every max(BATCH_LEN, 1)-th result, and 0 on every other beat.

### 2.4 When a decode is done

Edge numbering is 0.7 ("edge e" = rising edge e of aclk). For shot n:

- eL: the edge where shot n's TLAST input beat is accepted.
- DONE edge e1: the first edge where m_axis_tvalid = 1 and TDATA holds shot n's header beat.
  The decode of shot n is complete at e1: PRED_OBS0 and every edge bit are fixed from then on.
- CYCLES = e1 - eL (5.4). It does not include input transfer, the RES_BEATS - 1 edge beats or
  output back-pressure after e1.
- eR: the edge where shot n's last result beat (beat RES_BEATS - 1) is accepted. At eR
  SHOTS_DONE, PRED_ONES, LEN_ERRS, OVERFLOWS, EVENTS_TOTAL, the CYCLES words and HIST update
  (1.1).

What the host sees:

- STATUS.BATCH_DONE rises at the eR of every result whose last beat carries TLAST = 1.
- irq = CTRL.IRQ_EN & STATUS.BATCH_DONE (5.4). The S2MM done interrupt of axi_dma_0 marks the
  same moment for the DMA buffer.
- STATUS.BUSY = 0 means no shot is part way in, in decode, or part way out.
- A batch of S shots is finished when the S2MM transfer of S * RES_BEATS * 8 bytes is complete.
  Counters are read only after CTRL.ENABLE = 0 and STATUS.BUSY = 0 (1.2).

Whether qec_core accepts shot n + 1 while shot n decodes is section 4's choice. Results stay in
input order either way.

### 2.5 Host procedure for one batch (board and testbench do the same)

1. CTRL.ENABLE = 0, STATUS.BUSY = 0. Read NZDET, BEATS, RES_BEATS and NEDGE (registers 0x018, 0x01C, 0x02C, 0x030 of 1.1) and check
   them against 2.1 for the shot file's (D, ROUNDS). On a mismatch, stop with
   `build d<a>_r<b> does not match shot file d<c>_r<e>`.
2. Write BATCH_LEN = S (1 <= S <= 65535, the 16-bit field of 1.1). Write CTRL.CLEAR = 1 when
   counters for this batch alone are wanted.
3. Arm S2MM for S * RES_BEATS * 8 bytes. Write CTRL.ENABLE = 1.
4. Start MM2S with the S shots, S * BEATS * 8 bytes, built by the byte copy rule of 2.2. On
   the board this is one transfer; the MM2S framer of 1.5 sets TLAST on every BEATS-th beat, so
   qec_top sees S packets (the DMA's own TLAST only marks the end of the transfer). The
   testbench sends TLAST per shot itself.
5. Wait for S2MM done. Check that no DMA error bit is set and that S2MM received
   S * RES_BEATS * 8 bytes (S2MM_LENGTH). Write CTRL.ENABLE = 0. Wait for STATUS.BUSY = 0.
   Read the counters.
6. Append the S2MM buffer to `<prefix>.res.bin` unchanged (6.4).

Transfer limits (estimate, from 1.5's 26-bit length field, 2^26 - 1 = 67,108,863 bytes): at
D = 11 phenomenological one S2MM transfer holds 67,108,863 / 272 = 246,723 results, so the 65,535
BATCH_LEN limit binds first. A larger run is several batches.

### 2.6 Worked examples

d = 3, code capacity (NZDET = 4, NBYTES = 1, BEATS = 1, NEDGE = 9, RES_BEATS = 2). One X error on
data qubit q4 fires Z1 and Z2 (0.4), so zd 1 and 2. The shot byte is 0x06. Input: one beat,
s_axis_tdata = 64'h0000_0000_0000_0006, TLAST = 1. If section 4 returns the single edge 4 (q4,
3.7), the result is beat 0 = {CYCLES, 32'h0000_0200} (NUM_EVENTS = 2, SEQ = 0, PRED_OBS0 = 0) and
beat 1 = 64'h0000_0000_0000_0010 (bit 4). With BATCH_LEN = 1, TLAST = 1 on beat 1 only.

d = 3, phenomenological (NZDET = 16, NBYTES = 2, BEATS = 1, NEDGE = 48, RES_BEATS = 2). One
measurement flip of Z0 in round 1 fires zd 4 (t = 1) and zd 8 (t = 2). Shot bytes 0x10 0x01.
Input beat 64'h0000_0000_0000_0110. The matching time edge is e = 1*13 + 9 + 0 = 22 (3.5), so a
correction of that one edge is beat 1 = 64'h0000_0000_0040_0000, with PRED_OBS0 = 0.

Length error, d = 3 code capacity: a 2-beat packet gives header 32'h0000_0002 (low word, SEQ = 0)
and one all-zero edge beat.

---

## 3. The decoding graph

### 3.1 What the graph is

The graph G(D, ROUNDS) has one vertex per Z detector, two boundary vertices, and one edge per
independent X-flip error mechanism in the noise of 6.1. An edge's endpoints are the Z detectors
that the error flips (one detector plus a boundary vertex when it flips only one). Each edge also
carries obs(e), 1 when the error flips logical observable 0. Edges are never merged: two errors
with the same endpoints are two edges (3.4). Every edge has the same error probability p in both
modes (6.1), so the graph is unweighted.

Only Z detectors appear. In memory Z, an X flip on a data qubit flips Z detectors only, and a
measurement flip of a Z stabilizer flips Z detectors only (0.3). Y and Z data errors are not in
the noise (6.1), and X-stabilizer measurement flips touch X detectors, which the shot files drop.

### 3.2 Vertices

- Detector vertices: zd in [0, NZDET - 1], zd = t*NZ + zi (0.5), with t in [0, NZT - 1]
  and zi in [0, NZ - 1].
  - Code capacity (ROUNDS = 1): NZT = 1, only t = 0. Stim's t = 1 detectors (group 3 of
    0.5) compare the final data readout with round 0. No error lies between them in this noise
    (6.1), so they are always 0. The shot files drop them (6.2).
  - Phenomenological (ROUNDS = D): NZT = D + 1, t = 0 to D. Layers 1 to D - 1 are the Stim
    group 2 Z detectors and layer D is Stim group 3 (the final data readout).
- Position of zd (for placement and plots): a = zi // HZ, m = zi % HZ, b = 2*m + 2 - (a % 2);
  Stim coordinates (x, y, t) = (2a, 2b, t) (0.4 and 0.5).
- Boundary vertices (two, never a detector, never fire):
  - BND_S = NZDET: the south boundary, next to data row j = 0 (Stim y = 1). Every edge to BND_S
    flips the observable.
  - BND_N = NZDET + 1: the north boundary, next to data row j = D - 1 (Stim y = 2D - 1). No edge
    to BND_N flips the observable.
  - The west and east sides (a = 0 and a = D) are not boundaries of the Z graph. The weight-2 Z
    stabilizers there have no boundary edge.
- NZDET + 2 vertices in all: the NV = NZDET detector vertices of 4.1 plus BND_S and BND_N
  (NV always means the real vertex count, never NZDET + 2). Section 4 may treat the far end of each boundary edge as its own
  virtual vertex; the graph does not change, because the side of a boundary edge is fixed by
  obs(e) (south iff obs(e) = 1).

### 3.3 Space edges: one per data qubit per layer

For data qubit q (0.4: i = q % D, j = q // D), the Z stabilizers that check it are:

    if (i - j) % 2 == 0:  candidates (a, b) = (i, j) and (i + 1, j + 1)
    else:                 candidates (a, b) = (i + 1, j) and (i, j + 1)
    keep a candidate only when 1 <= b <= D - 1          (0.4 Z filter; a is always in [0, D])
    zi(a, b) = a*HZ + (b - 1) // 2                       (0.4)

- Rows 1 <= j <= D - 2: two candidates survive. Let z1 < z2 be their zi values. In layer t the
  space edge is (u, v) = (t*NZ + z1, t*NZ + z2).
- Row j = 0: only the candidate with b = 1 survives, zi = z1. Edge (u, v) = (t*NZ + z1, BND_S).
- Row j = D - 1: only the candidate with b = D - 1 survives. Edge (u, v) = (t*NZ + z1, BND_N).
- obs(e) = 1 when j = 0 (q < D), else 0 (0.4: observable 0 is the parity of data row j = 0).

Physical meaning of space edge (t, q): for t <= NZT - 1 and t < ROUNDS, an X flip on data qubit
q at the start of round t (the DEPOLARIZE1 slot of `append_begin_round_tick`, rewritten to
X_ERROR in 6.1). In phenomenological mode layer t = ROUNDS is the X_ERROR before the final data
measurement (`append_measure` in the tail), which flips the t = ROUNDS detectors and the
observable exactly as a data flip would.

### 3.4 Time edges (phenomenological only)

For t in [0, NZT - 2] and zi in [0, NZ - 1]: time edge (u, v) = (t*NZ + zi, (t+1)*NZ + zi),
obs = 0. Meaning: the X_ERROR before the MR of Z stabilizer zi in round t (`append_measure_reset`)
flips round t's result only, so it fires the detector comparing round t with round t - 1 (or with
reset, t = 0) and the one comparing round t + 1 (or the final readout, t = ROUNDS - 1) with round
t. Code capacity has no time edges. No time edge reaches a boundary.

Parallel edges: in the south row, data qubits 2c and 2c + 1 (c = 0 to (D - 3)/2) both connect
stabilizer (2c + 1, 1) to BND_S, and q = D - 1 alone connects (D, 1). In the north row, q =
(D-1)*D alone connects (0, D - 1), and data qubits (D-1)*D + 2c - 1 and (D-1)*D + 2c (c = 1 to
(D - 1)/2) both connect (2c, D - 1) to BND_N. So each layer has D - 1 pairs of parallel boundary
edges and D*D - D + 1 distinct (endpoint set, obs) keys. They stay separate edges, so corr is one
bit per data qubit per layer.

### 3.5 Edge order (the order of corr bits in the result and of every graph file)

Edges are numbered layer by layer. Layer t owns the block [t*ESTRIDE, t*ESTRIDE + ESTRIDE - 1],
ESTRIDE = D*D + NZ:

    space edge (t, q),  q in [0, D*D - 1]:  e = t*ESTRIDE + q
    time edge  (t, zi), zi in [0, NZ - 1]:  e = t*ESTRIDE + D*D + zi     (t in [0, NZT - 2])
    NEDGE = NZT*D*D + (NZT - 1)*NZ

The last layer has no time block, so the numbering is dense. Code capacity: e = q, NEDGE = D*D.
Endpoint rule for every edge: u < v for two detectors; for a boundary edge u is the detector and v
is BND_S or BND_N. Layer-major order keeps each t slice contiguous, which a v2 sliding window
needs.

Inverse (for tools): t = e // ESTRIDE, r = e % ESTRIDE; r < D*D is space qubit q = r; else time
zi = r - D*D.

### 3.6 Valid correction and the observable prediction

A correction is corr in {0,1}^NEDGE. For detector zd let inc(zd) be its incident edges (boundary
vertices have no parity condition).

- Invariant: for every zd, XOR of corr[e] over e in inc(zd) equals the shot bit at zd.
- Prediction: PRED_OBS0 = XOR of obs(e) over e with corr[e] = 1, which is the parity of corr
  bits on space edges with q < D, over all layers.
- Logical error for shot n (with 0.6): PRED_OBS0 differs from the true flip in .obs.01, or
  LEN_ERR = 1, or OVERFLOW = 1.

Section 4 guarantees the invariant for every shot without LEN_ERR or OVERFLOW.

### 3.7 Worked graphs

d = 3, code capacity (NZ = 4, BND_S = 4, BND_N = 5, NEDGE = 9). Edge e = q. Files write a boundary
as v = -1 (3.9):

| e = q | (i, j) | stabilizers kept | u | v | obs |
|---|---|---|---|---|---|
| 0 | (0,0) | (1,1) = Z1 | 1 | BND_S | 1 |
| 1 | (1,0) | (1,1) = Z1 | 1 | BND_S | 1 |
| 2 | (2,0) | (3,1) = Z3 | 3 | BND_S | 1 |
| 3 | (0,1) | (1,1), (0,2) = Z1, Z0 | 0 | 1 | 0 |
| 4 | (1,1) | (1,1), (2,2) = Z1, Z2 | 1 | 2 | 0 |
| 5 | (2,1) | (3,1), (2,2) = Z3, Z2 | 2 | 3 | 0 |
| 6 | (0,2) | (0,2) = Z0 | 0 | BND_N | 0 |
| 7 | (1,2) | (2,2) = Z2 | 2 | BND_N | 0 |
| 8 | (2,2) | (2,2) = Z2 | 2 | BND_N | 0 |

This agrees with the d = 3 example of 0.4 (Z0 checks d3, d6; Z1 checks d0, d1, d3, d4; Z2 checks d4, d5,
d7, d8; Z3 checks d2, d5).

d = 3, phenomenological (NZ = 4, NZT = 4, ESTRIDE = 13, NEDGE = 48, BND_S = 16, BND_N = 17):
- e = 0 to 8: the table above (layer 0).
- e = 9 to 12: time edges (0,4), (1,5), (2,6), (3,7).
- e = 13 to 21: the table above with u and v (detectors only) plus 4. e = 22 to 25: (4,8), (5,9),
  (6,10), (7,11).
- e = 26 to 34: layer 2 (plus 8). e = 35 to 38: (8,12), (9,13), (10,14), (11,15).
- e = 39 to 47: layer 3 (plus 12). Last edge e = 47 is (14, BND_N), obs 0.

d = 5, code capacity (NZ = 12, HZ = 2). zi to Stim (x, y) and data support, a cross-check for
hand-worked tests:

| zi | (x, y) | data qubits | | zi | (x, y) | data qubits |
|---|---|---|---|---|---|---|
| 0 | (0,4) | 5, 10 | | 6 | (6,2) | 2, 3, 7, 8 |
| 1 | (0,8) | 15, 20 | | 7 | (6,6) | 12, 13, 17, 18 |
| 2 | (2,2) | 0, 1, 5, 6 | | 8 | (8,4) | 8, 9, 13, 14 |
| 3 | (2,6) | 10, 11, 15, 16 | | 9 | (8,8) | 18, 19, 23, 24 |
| 4 | (4,4) | 6, 7, 11, 12 | | 10 | (10,2) | 4, 9 |
| 5 | (4,8) | 16, 17, 21, 22 | | 11 | (10,6) | 14, 19 |

Edges e = q, (u, v, obs): 0 (2,S,1), 1 (2,S,1), 2 (6,S,1), 3 (6,S,1), 4 (10,S,1), 5 (0,2), 6 (2,4),
7 (4,6), 8 (6,8), 9 (8,10), 10 (0,3), 11 (3,4), 12 (4,7), 13 (7,8), 14 (8,11), 15 (1,3), 16 (3,5),
17 (5,7), 18 (7,9), 19 (9,11), 20 (1,N), 21 (5,N), 22 (5,N), 23 (9,N), 24 (9,N); obs 0 where not
shown; S = BND_S, N = BND_N.

Vertex degree: a detector has as many space edges as its stabilizer weight (4 in the bulk, 2 at
a = 0 or a = D), plus up to 2 time edges. The maximum, 6, matches Helios's phenomenological graph
(6 neighbours per PE, Helios paper, https://arxiv.org/abs/2406.08491).

Size note (estimate): Helios's phenomenological graph has (d+1)(d-1)/2 * d vertices (d layers);
the qec graph has one more layer, the final readout (section 4.1). At D = 13 that is 1176 vs 1092
vertices, +7.7% (estimate: 1176 / 1092 = 1.077). Scaling Helios's 165,718 LUTs at d = 13
phenomenological (Helios paper Table 1, https://arxiv.org/abs/2406.08491) by
1176/1092 gives about 178,500 LUTs, 77% of the XCZU7EV's 230,400 CLB LUTs (Vivado
report_utilization on xczu7ev-ffvc1156-2-e, CLB LUTs available 230400; docs/estimates_vs_measured.md) (estimate: 165,718 * 1176 / 1092 = 178,466; 178,466 / 230,400 = 0.775). This
is one more reason D = 13 is a stretch goal.

### 3.8 Match with Stim's detector error model (required test)

The graph is written from 3.2 to 3.5 only. This test proves it equals the graph Stim derives from
the circuit that made the shots. Test `test_graph_matches_stim_dem` in
tools/tests/test_gen_shots.py (with `z_only_dem`, the step 2 logic below), for every D in {3, 5, 7, 9, 11} and
ROUNDS in {1, D}, at p = 0.01.
It extends the set-only checks (`test_matches_stim_dem_d3_r1` and the others in
model/tests/test_graph_edges.py) with multiplicity, probabilities and all five D.

1. circuit = `build_circuit(D, ROUNDS, 0.01)` (6.1).
   dem = circuit.detector_error_model(decompose_errors=True).flattened().
2. Stim side. For each instruction with type "error" and probability pr: split targets at
   separators into components. Assert there is exactly one component (the 6.1 noise has only
   X_ERROR, so no error needs decomposing). For its detector targets k: if every k has
   stim_to_zd(k) = NONE, skip it (X graph). Assert no component mixes X and Z detectors. Map each
   k to zd; in code capacity assert every zd < NZ. Key = (frozenset of zd, frozenset of
   observable ids). Combine pr into the key by XOR: p_key = p_key(1 - pr) + pr(1 - p_key).
3. Graph side. For each edge e: key = (frozenset {u} for a boundary edge else {u, v}, {0} if obs(e)
   else {}), each edge with probability 0.01, combined by the same XOR rule.
4. Assert: the key sets are equal; every combined probability agrees to a relative 1e-9. Expected
   key counts: code capacity D*D - D + 1 (7, 21, 43, 73, 111 for D = 3 to 11); phenomenological
   NZT*(D*D - D + 1) + ROUNDS*NZ (40, 186, 512, 1090, 1992). Parallel boundary pairs combine
   to 2 * 0.01 * 0.99 = 0.0198 on both sides.
5. Assert: for code capacity, no DEM error touches a t = 1 detector (Stim k in [NZ, 2NZ - 1]);
   so dropping them in 6.2 loses nothing.

The test is the reference: if it fails, the graph or the shot files are wrong. Record the
differing keys in build/evidence/graph_vs_stim.txt and fix SPEC 3 or tools/gen_shots.py.

Optional second check (helps the baseline): `pymatching.Matching.from_detector_error_model(dem)`
on the Z-only DEM gives the same distinct keys (`m.edges()`, boundary as None).

### 3.9 Graph file

`sim/graphs/d<D>_r<R>.edges`, written by model/graph_edges.py from this section only, plain ASCII, '\n' line ends:

    line 1:              QECGRAPH v1 <D> <R> <NZDET> <NEDGE>
    lines 2..NEDGE+1:    <u> <v> <obs>        in edge order e = 0, 1, ..., NEDGE - 1

v = -1 for a boundary edge (BND_S when obs = 1, BND_N when obs = 0). Single spaces, decimal, no
trailing spaces. d3_r1.edges line 2 is `1 -1 1`; line 6 is `1 2 0`.

### 3.10 The graph the baseline decodes

tools/baseline.py decodes the same .dets.b8 files with PyMatching on this graph: one
`add_edge(u, v, fault_ids={0} if obs else set(), weight=ln((1-p)/p), error_probability=p,
merge_strategy="independent")` per edge, or `add_boundary_edge(u, ...)` for v = -1. "independent"
combines parallel edges the way Stim does (step 2 of 3.8). PyMatching then sees the same Z-only
graph and the same shot bits as the hardware, so the two curves differ only by decoder.
(add_edge and add_boundary_edge parameters per the PyMatching API docs,
https://pymatching.readthedocs.io/en/stable/api.html , read 22 Nov 2026: merge_strategy is
keyword-only, default "disallow", and "independent" is one of its listed values.)

---

## 4. Decoder algorithm (Union-Find, unweighted)

### 4.0 Scope

- v1 decodes the Z-type detectors only (they catch X and Y errors on data qubits) of the
  rotated memory Z experiment of section 0.3.
- Two modes, set by ROUNDS (0.2):
  - Mode A, code capacity, ROUNDS = 1, perfect measurement. Only the t = 0 Z detectors are
    decoded.
  - Mode B, phenomenological, ROUNDS = D. Z detectors of all layers t = 0 to ROUNDS are decoded.
- All edges have the same weight: 2 half-edges. Weighted edges are v2. Circuit-level noise (a
  weighted graph from Stim's full detector error model) is also v2.
- One call of the algorithm takes one shot (the Z-detector bits of one decode) and returns a
  correction edge vector, PRED_OBS0 and OVERFLOW. Nothing is kept between shots.

### 4.1 Layers and vertices

    NL = 1            if ROUNDS = 1        (mode A)
    NL = ROUNDS + 1   if ROUNDS = D        (mode B)
    NV = NL * NZ                            real vertices

  NL is NZT of 0.2 and section 3 (the same value; NL is only a short local name in this
  section, not a qec_pkg localparam), and NV is NZDET of 0.2.

- Real vertex v, v in [0, NV - 1], is Z detector zd = v (0.5: zd = t*NZ + zi). So vertex v
  has layer t = v // NZ and stabilizer zi = v % NZ.
- The input is `syn[v]`, v in [0, NV - 1]. syn[v] = 1 means detector zd = v fired (a "defect").
- There is one extra vertex, the boundary vertex B. It stands for both open boundaries (j = 0
  side and j = D - 1 side), that is both BND_S and BND_N of section 3, merged into one vertex.
  B has no syndrome bit.
- Vertex key (used for every "lowest" rule):

      key(B) = 0
      key(v) = v + 1      for a real vertex v

- NV = NZDET in both modes: 0.2 sets NZDET = NZT*NZ, which is NZ in mode A and
  (ROUNDS + 1)*NZ in mode B.

### 4.2 Edges (the order section 3 must fix)

An edge is one error mechanism that flips one or two Z detectors. Each edge e has two endpoints
u(e) < v(e), where v(e) is a real vertex or B (B counts as larger than every real vertex here),
and one flag obs(e).

Space edges (an X error on data qubit q at layer t), t in [0, NL - 1], q in [0, D*D - 1]:

    ESTRIDE = D*D + NZ                      (section 3.5)
    e = t*ESTRIDE + q
    (i, j) = (q % D, q // D)
    endpoints: the Z-type stabilizers (a, b) in {(i, j), (i+1, j), (i, j+1), (i+1, j+1)}
               with a % 2 == b % 2 and 1 <= b <= D - 1 (0.4), mapped to v = t*NZ + zi(a, b).
               There are 2 of them, or 1. With 1, the other endpoint is B.
    obs(e) = 1 if j == 0, else 0

Data qubits with j = 0 or j = D - 1 have exactly one Z neighbour, so their edges go to B. All
other data qubits have two. obs(e) = 1 exactly on the j = 0 edges, because observable 0 is the
parity of data qubits q = 0 to D - 1 (0.4).

Time edges (a flipped measurement of stabilizer zi between layer t and t + 1), mode B only,
t in [0, NL - 2], zi in [0, NZ - 1]:

    e = t*ESTRIDE + D*D + zi
    endpoints: t*NZ + zi and (t + 1)*NZ + zi
    obs(e) = 0

    NEDGE = NL*D*D + (NL - 1)*NZ

The last layer has no time block, so the numbering is dense. In mode A, e = q.

| D | Mode A NV / NEDGE / EBEATS | Mode B NV / NEDGE / EBEATS |
|---|---|---|
| 3 | 4 / 9 / 1 | 16 / 48 / 1 |
| 5 | 12 / 25 / 1 | 72 / 210 / 4 |
| 7 | 24 / 49 / 1 | 192 / 560 / 9 |
| 9 | 40 / 81 / 2 | 400 / 1170 / 19 |
| 11 | 60 / 121 / 2 | 720 / 2112 / 33 |
| 13 (stretch) | 84 / 169 / 3 | 1176 / 3458 / 55 |

EBEATS = ceil_div(NEDGE, 64) (0.2), the number of edge-vector beats after the header beat (4.8).
Arithmetic from the formulas above (estimate). model/tests/test_graph_edges.py checks NEDGE for
D = 3 and 5 in mode A (`test_d3_r1_counts`, `test_d5_r1_counts_and_lone_d3_neighbours`).

Each real vertex has at most 6 edges (4 space, 2 time), as in [HEL-J]. A vertex may have two
edges to B (example: D = 3, Z1 has edges 0 and 1, both to B). No two real vertices share more than
one edge.

D = 3, mode A edge list (e: u, v, obs), from the rules above:

    0: 1, B, 1     1: 1, B, 1     2: 3, B, 1
    3: 0, 1, 0     4: 1, 2, 0     5: 2, 3, 0
    6: 0, B, 0     7: 2, B, 0     8: 2, B, 0

### 4.3 State (abstract)

These are the only quantities the algorithm uses. The RTL may store them in any form that gives
the same values at the points this section names.

| Name | Range | Meaning |
|---|---|---|
| syn[v] | 0/1, v in [0, NV-1] | input defect bits, never changed |
| s[e] | 0, 1, 2, e in [0, NEDGE-1] | edge support in half-edge units; starts at 0 |
| full(e) | 0/1 | s[e] == 2 |
| cluster | set of vertices | a connected component of the graph G = (V plus B, full edges) |
| cid(x) | key | lowest key in x's cluster; cid = 0 means the cluster contains B |
| par(C) | 0/1 | XOR of syn[v] over the real vertices of cluster C |
| bnd(C) | 0/1 | 1 if B is in C (same as cid = 0). "Touches the boundary" |
| act(C) | 0/1 | par(C) == 1 and bnd(C) == 0. Only active clusters grow |
| NITER | integer | number of grow steps done |
| dist(x), pe(x) | integer, edge | peel tree depth and parent edge (4.6) |
| st(x) | 0/1 | subtree parity (4.6) |
| c[e] | 0/1 | output correction bit of edge e |

A vertex with no full edge is a cluster by itself. B is always in the cluster with cid = 0.

### 4.4 Growth loop (normative)

    NITER = 0 ; s[e] = 0 for every e
    loop:
      (1) Merge.  Recompute the clusters of G from the current full edges.
                  For every vertex x: cid(x) = lowest key in its cluster.
                  For every cluster C: par(C), bnd(C), act(C) as in 4.3.
      (2) Stop test.  If no cluster is active: leave the loop.
      (3) Watchdog.  If NITER == ITER_MAX: OVERFLOW = 1, leave the loop (4.7).
      (4) Grow.  For every edge e with s[e] < 2 and cid(u(e)) != cid(v(e)), all at once,
                 using the cluster state of step (1):
                     s[e] = min(2, s[e] + act(u(e)) + act(v(e)))
                 where act(x) means act of x's cluster, and act(B) = 0.
                 Edges with s[e] == 2, or with both endpoints in the same cluster, keep s[e].
      (5) NITER = NITER + 1 ; go to (1)

Rules that fix every choice:
- Grow is simultaneous. Every s[e] in step (4) is computed from the step (1) state, never from a
  value already updated in the same step. The order in which a sequential model visits edges in
  step (4) therefore does not change the result.
- An edge between two different active clusters grows by 2 in one step and becomes full. An edge
  from an active cluster to an inactive cluster, or to B, grows by 1. An edge between two
  inactive clusters does not grow.
- An edge inside one cluster never grows (the [HEL-J] rule "u.cid != v.cid"). Such an edge can
  stay at s = 0 or s = 1 for ever. It does not matter for membership, but it does matter for the
  peel tree (4.6), so the rule is normative.
- Merge (step 1) depends only on the set of full edges. Any union-find method (path compression,
  union by size, min-key flooding) is allowed, because only cluster membership and the lowest
  key are used.
- A cluster that contains B (bnd = 1) never grows, whatever its parity ([CC]). Two clusters that
  each reach B become one cluster through B. This is allowed: B absorbs any parity.
- An even cluster that merges with an odd cluster becomes odd and active again.

Why the loop ends (proof sketch): every real vertex has a path of edges to B (each layer has
boundary edges, and time edges join the layers). So an active cluster C (which does not contain B)
has at least one edge with one endpoint in C and one outside C. That edge is not full (else its
far end would be in C) and its endpoints have different cid, so step (4) adds at least 1 to it.
The sum of s[e] grows by at least 1 per step and is at most 2*NEDGE. So the stop test passes after
at most 2*NEDGE steps.

    ITER_MAX = 2 * NEDGE

So step (3) never fires for any input in a correct implementation (invariant I5). It is a
watchdog against RTL faults (a hung flood, a stuck counter), not a give-up rule.

### 4.5 Distributed form (informative: one way the RTL meets 4.4)

Following [HEL-J], one PE per real vertex v holds syn[v], its cid, its cluster parity copy and the
s[e] of each edge for which it is the lower endpoint u(e) (2 bits per edge, as [AFS]). Each PE
treats B as a neighbour with constant cid = 0 and act = 0, through its boundary edges. A step
(1) is done by flooding min cid over full edges and by a parity convergecast and broadcast,
repeated until no PE changes (a global busy OR). Step (4) is one cycle. Any number of cycles per
step is allowed. Only the state at the end of each step (1) and each step (4) is normative.

### 4.6 Peel (normative)

After the growth loop ends with OVERFLOW = 0, the clusters of the final step (1) are peeled.

Peel tree. For each cluster C, its root r is the vertex with the lowest key (so r = B when
bnd(C) = 1). Using full edges only:

    dist(r) = 0
    dist(x) = length of the shortest path of full edges from r to x   (each edge counts 1)
    pe(x)   = for x != r: the full edge e with x as one endpoint, whose other endpoint y has
              dist(y) = dist(x) - 1, and with the LOWEST edge index among all such edges

The peel tree of C is the set {pe(x) : x in C, x != r}. Every cluster is a tree in this way.
Full edges not chosen as pe(x) are not tree edges.

Subtree parity and correction:

    st(x) = syn[x] XOR (XOR of st(y) over all children y of x)     (children: pe(y) joins y to x)
            with syn[B] taken as 0
    c[pe(x)] = st(x)   for every x != r
    c[e]     = 0       for every edge that is not a tree edge

Equivalent sequential form (this gives the same c): process the vertices x != r in order of
decreasing dist(x); vertices with equal dist may be taken in any order. Keep a working bit w[x]
that starts at syn[x] (0 for B). For each x: if w[x] = 1, set c[pe(x)] = 1 and flip w of the other
endpoint of pe(x). At the end, w[r] = par(C) for a cluster without B, and w[B] is thrown away.

Rules that fix every choice:
- The tree is rebuilt from the final full edges. Parent pointers left over from the growth
  merges (as in [HEL-J] section III-D) are NOT the peel tree, because they depend on the order
  of merges.
- Why the distributed form gives the same tree (informative): reset each PE to cid = key, then
  flood min cid over full edges, one hop per cycle. The root key reaches x first at cycle dist(x),
  and at that cycle the neighbours that show it are exactly those with dist = dist(x) - 1. The PE
  takes the one whose edge has the lowest index. The PE keeps its incident edges sorted by edge
  index, so this is a local compare. Vertices with a full boundary edge see B (key 0) at cycle 1.
  Then a convergecast of st over the tree gives c.
- Edges with s[e] = 1 at the end are never in the correction.

Why the result is right ([DZ], [DN]): every cluster without B has even parity (else it would be
active), so w[r] = 0 after the peel. Every peel step keeps "syndrome of c plus w equals syn". So the
syndrome of c equals syn (invariant I1).

### 4.7 Outputs

    c[e], e in [0, NEDGE - 1]       correction edge vector
    PRED_OBS0 = XOR of obs(e) over all e with c[e] = 1
    OVERFLOW  = 1 only if step (3) fired, else 0

When OVERFLOW = 1: c[e] = 0 for every e and PRED_OBS0 = 0 (5.4).
When qec_top flags LEN_ERR = 1 the shot is not decoded, and the edge vector beats it sends are all
0 (5.3, 5.4).

Core outputs (5.3 owns the port list and names):

    output logic [NEDGE-1:0] res_edges    // res_edges[e] = c[e]
    output logic             res_obs0     // PRED_OBS0
    output logic             res_overflow // OVERFLOW, set only by step (3)

qec_pkg localparams NEDGE, EBEATS and ITER_MAX are defined in 4.2 and 4.4 and listed in 5.1 (NL and
NV are NZT and NZDET of 0.2, not new localparams).

### 4.8 Edge vector on the result stream

After the header beat, EBEATS beats carry c. Edge e is bit e % 64 of edge-vector beat e // 64,
which is result beat 1 + e // 64 of the shot. Bits for e >= NEDGE are 0. (Header fields are in 5.4.)

### 4.9 Invariants (true for every input; checked by model tests and the testbench; the planned board gate will also check them)

- I1 Syndrome reproduced. For every real vertex v: XOR of c[e] over the edges e that have v as an
  endpoint equals syn[v]. (B is not checked.) This is the invariant the planned board run will
  check on every shot from the edge vector.
- I2 Correction inside the erasure. c[e] = 1 implies s[e] = 2 and e is a peel tree edge.
- I3 Neutral clusters. At the end of growth, every cluster with cid != 0 has par = 0.
- I4 Zero in, zero out. If syn is all 0: NITER = 0, c is all 0, PRED_OBS0 = 0.
- I5 No overflow. The stop test of 4.4 step (2) passes with NITER <= ITER_MAX = 2*NEDGE, so
  step (3) never fires and OVERFLOW = 0 for every input.
- I6 Observable. PRED_OBS0 = XOR of obs(e) over c, so PRED_OBS0 can be recomputed by the host
  from the edge vector and must equal the header bit.

Guarantee (tested, not an invariant): every set of at most (D - 1)/2 edges, used as the error,
gives PRED_OBS0 equal to the XOR of obs over that set ([DN] proves this weight bound for
Union-Find). The [HEL-J] same-cid rule and the B vertex are choices of this design, so the bound must be
re-tested, not assumed (Lin and Lai, 2025, state that the iterative UF variant does not
guarantee correction up to half the distance, https://arxiv.org/abs/2506.14745 ). The bound is tested for D = 3, 5, 7 in mode A by
`test_weight_guarantee_code_capacity` in model/tests/test_qec_model.py, and for D = 3, 5 in both
modes by the fault sweep of sim/exhaustive/run_exhaustive.sh (records in
build/evidence/faults_d{D}_r{R}.txt).

### 4.10 Worked examples (exact values; edge numbers as in 4.2)

"c as integer" means sum of c[e] * 2^e.

D = 3, mode A, all 16 syndromes. syn bit k is syn[k] (Z0 = bit 0 ... Z3 = bit 3).

| syn (Z3..Z0) | corrected edges | c as integer | PRED_OBS0 | NITER |
|---|---|---|---|---|
| 0000 | none | 0 | 0 | 0 |
| 0001 | 6 | 64 | 0 | 2 |
| 0010 | 0 | 1 | 1 | 2 |
| 0011 | 3 | 8 | 0 | 1 |
| 0100 | 7 | 128 | 0 | 2 |
| 0101 | 6, 7 | 192 | 0 | 2 |
| 0110 | 4 | 16 | 0 | 1 |
| 0111 | 0, 6, 7 | 193 | 1 | 2 |
| 1000 | 2 | 4 | 1 | 2 |
| 1001 | 2, 6 | 68 | 1 | 2 |
| 1010 | 0, 2 | 5 | 0 | 2 |
| 1011 | 2, 3 | 12 | 1 | 2 |
| 1100 | 5 | 32 | 0 | 1 |
| 1101 | 5, 6 | 96 | 0 | 2 |
| 1110 | 0, 2, 7 | 133 | 0 | 2 |
| 1111 | 3, 5 | 40 | 0 | 1 |

Walk-through of 0010 (only Z1 fires), which shows the boundary tie-break:
- Step 1: four single-vertex clusters plus {B}. Z1 cluster is odd and active.
- Grow 1: Z1's edges 0, 1, 3, 4 go to s = 1 (each has one active endpoint). NITER = 1.
- Grow 2: the same four edges go to s = 2. NITER = 2. Step 1 now gives one cluster
  {B, Z1, Z0, Z2} with cid = 0, so nothing is active and growth stops.
- Peel: root B. dist(Z1) = 1 through edge 0 or edge 1; both are full and lead to B; the lowest
  index wins, so pe(Z1) = 0. dist(Z0) = 2 (pe = 3), dist(Z2) = 2 (pe = 4). Z3 is a single-vertex
  cluster (root Z3, nothing to peel). st(Z0) = st(Z2) = 0, st(Z1) = 1. So c = {0}, PRED_OBS0 =
  obs(0) = 1.
- A mutant that picks the highest index would give c = {1} (integer 2) with the same PRED_OBS0.
  Only the edge vector compare catches it, which is why the result stream carries the vector.

Walk-through of 0111 (Z0, Z1, Z2 fire), which shows that UF is not minimum weight:
- Grow 1: Z0, Z1, Z2 are all odd. Edges 3 (Z0-Z1) and 4 (Z1-Z2) join two active clusters and go
  to s = 2 at once. Edges 0, 1, 6, 7, 8 (to B) and 5 (Z2 to the inactive Z3) go to s = 1.
  NITER = 1. Step 1: cluster {Z0, Z1, Z2}, parity 1, still active.
- Grow 2: edges 0, 1, 5, 6, 7, 8 go to s = 2. NITER = 2. One cluster with B; stop.
- Peel: Z0, Z1, Z2 each have a full edge to B, so each has dist 1, with pe = 6, 0, 7 (Z2 has edges
  7 and 8 to B; 7 is lower). Z3 has dist 2 through edge 5. c = {0, 6, 7}, weight 3, although
  {3, 7} (weight 2) has the same syndrome. Both are valid; the spec fixes {0, 6, 7}.

D = 3, mode B (ROUNDS = 3, NL = 4, NV = 16, NEDGE = 48, ESTRIDE = 13; space edge (t, q) is
13t + q; time edge 13t + 9 + zi, t in [0, 2], joins zd = 4t + zi and 4(t+1) + zi):

| defects (zd) | meaning | corrected edges | PRED_OBS0 | NITER |
|---|---|---|---|---|
| 1, 5 | Z1 measurement flip in round 0 | 10 | 0 | 1 |
| 5 | single defect at t = 1, zi = 1 | 13 | 1 | 2 |
| 0, 1, 2, 3 | all t = 0 detectors | 3, 5 | 0 | 1 |
| 13 | single defect in the last layer, t = 3, zi = 1 | 39 | 1 | 2 |
| 1, 13 | two far-apart single defects | 0, 39 | 0 | 2 |

The largest NITER over all 2^16 mode B syndromes at D = 3 is 2 (a one-off computation outside
the repository tests; no repository test asserts this value).

D = 5, mode A (NV = 12, NEDGE = 25):

| defects (zi) | corrected edges | PRED_OBS0 | NITER |
|---|---|---|---|
| 0 | 0, 5 | 1 | 4 |
| 4 | 0, 6 | 1 | 4 |
| 5, 6 | 2, 21 | 1 | 2 |
| 1, 4 | 11, 15 | 0 | 2 |

### 4.11 Normative versus implementation defined

Normative (the model and the RTL must agree bit for bit, for every input):
- c[e] for every e, PRED_OBS0, OVERFLOW.
- The set of full edges and the cluster membership at the end of growth.
- NITER (the model reports it; the RTL may expose it on a debug signal, see the open question at the end of section 4).

Implementation defined (not compared with the model):
- Clock cycles per merge, grow, peel-tree build and convergecast; the CYCLES header field and all
  timing counters of section 1.
- How merge is computed (flooding, pointer jumping, sequential union-find).
- Internal encodings, pipeline depth, how many shots are in flight, and whether peel overlaps the
  next shot's input.
- Intermediate cid values and parent pointers during a merge, before it converges.

### 4.12 Mutants this section must make detectable

The first, fourth and sixth change c or PRED_OBS0 on the named D = 3 example of 4.10 (worked
by hand from the rules). The others are expected to; the mutation run must confirm each:
- pe tie-break by highest edge index (0010 gives integer 2, not 1).
- grow internal edges too (drop the cid(u) != cid(v) test).
- let a cluster with B keep growing.
- grow by 1 instead of 2 between two active clusters (0011 then gives c = {0, 6}, not {3}).
- use leftover merge parents instead of the rebuilt tree.
- treat the j = D - 1 boundary edges as obs = 1 (0001 then gives PRED_OBS0 = 1).

---

Open question:
- NITER. It is normative and the model computes it, but the result header (5.4) has no field for
  it. Option: a debug output of qec_core, read only by the Verilator testbench (the RTL
  has `res_grow_steps`; it is not part of 5.3 until this question is closed).

## 5. Hardware interface

### 5.1 Top module and parameters

Top module **`qec_top`** in rtl/qec_top.sv. It holds the AXI4-Lite register file of section 1,
the input framing of 5.3, one instance of `qec_core` (rtl/qec_core.sv) and the result
formatter of 5.4. Parameters come from package `qec_pkg` (rtl/qec_pkg.sv):

    package qec_pkg;
    `ifdef QEC_D
      parameter int D       = `QEC_D;
    `else
      parameter int D       = 3;     // odd, 3 to 11, 13 stretch (0.2)
    `endif
    `ifdef QEC_ROUNDS
      parameter int ROUNDS  = `QEC_ROUNDS;
    `else
      parameter int ROUNDS  = 1;     // 1 or D (0.2)
    `endif
    `ifdef QEC_CLK_MHZ
      parameter int CLK_MHZ = `QEC_CLK_MHZ;
    `else
      parameter int CLK_MHZ = 150;   // reported in register CLK_MHZ
    `endif
      // derived, as in 0.2:
      localparam int HZ     = (D - 1) / 2;
      localparam int NZ     = (D*D - 1) / 2;
      localparam int NM     = D*D - 1;
      localparam int N_DET  = ROUNDS * NM;
      localparam int NZT    = (ROUNDS == 1) ? 1 : ROUNDS + 1;
      localparam int NZDET  = NZT * NZ;
      localparam int BEATS  = (NZDET + 63) / 64;
      localparam int NBYTES = (NZDET + 7) / 8;
      // graph sizes, as in 0.2 (3.5 owns the formula):
      localparam int ESTRIDE   = D*D + NZ;
      localparam int NEDGE     = NZT*D*D + (NZT - 1)*NZ;
      localparam int EBEATS    = (NEDGE + 63) / 64;
      localparam int RES_BEATS = 1 + EBEATS;
      // watchdog, as in 4.4:
      localparam int ITER_MAX  = 2 * NEDGE;
    endpackage

The RTL may add its own localparams (widths, latencies, graph functions) next to these; it may not
rename these or give them other values.

Builds for other (D, ROUNDS) pairs set the Verilog defines QEC_D and QEC_ROUNDS (Verilator
`+define+QEC_D=<D> +define+QEC_ROUNDS=<R>`; Vivado `-verilog_define QEC_D=<D>
-verilog_define QEC_ROUNDS=<R>`), and QEC_CLK_MHZ when 0.7 lowers the clock. One bitstream per
(D, ROUNDS).

Block-design shell: rtl/qec_axi.v, module `qec_axi`, is a thin Verilog-2001 wrapper with exactly
the ports of 5.2 (plain `input`/`output wire`/`reg`, same names and widths) that instantiates
`qec_top`. The block design uses `qec_axi` as its module reference, because Vivado module references cannot use a
SystemVerilog file as the top.

### 5.2 Ports

    module qec_top (
      input  logic        aclk,
      input  logic        aresetn,          // active low, synchronous to aclk

      // AXI4-Lite slave, 4 KB window (section 1)
      input  logic [11:0] s_axi_awaddr,  input  logic [2:0] s_axi_awprot,
      input  logic        s_axi_awvalid, output logic       s_axi_awready,
      input  logic [31:0] s_axi_wdata,   input  logic [3:0] s_axi_wstrb,
      input  logic        s_axi_wvalid,  output logic       s_axi_wready,
      output logic [1:0]  s_axi_bresp,   output logic       s_axi_bvalid,
      input  logic        s_axi_bready,
      input  logic [11:0] s_axi_araddr,  input  logic [2:0] s_axi_arprot,
      input  logic        s_axi_arvalid, output logic       s_axi_arready,
      output logic [31:0] s_axi_rdata,   output logic [1:0] s_axi_rresp,
      output logic        s_axi_rvalid,  input  logic       s_axi_rready,

      // AXI4-Stream syndrome input (from axi_dma_0 M_AXIS_MM2S)
      input  logic [63:0] s_axis_tdata,
      input  logic [7:0]  s_axis_tkeep,     // ignored (all bytes are always valid)
      input  logic        s_axis_tlast,     // 1 on the last beat of each shot
      input  logic        s_axis_tvalid,
      output logic        s_axis_tready,

      // AXI4-Stream result output (to axi_dma_0 S_AXIS_S2MM)
      output logic [63:0] m_axis_tdata,
      output logic [7:0]  m_axis_tkeep,     // constant 8'hFF
      output logic        m_axis_tlast,     // 1 on the last beat of every BATCH_LEN-th result
      output logic        m_axis_tvalid,
      input  logic        m_axis_tready,

      output logic        irq               // = CTRL.IRQ_EN & STATUS.BATCH_DONE
    );

AXI4-Lite rules: AW and W may arrive in either order or together; one write and
one read in flight at most; BVALID and RVALID stay high until accepted; every response is OKAY.

AXI4-Stream rules (both streams): TVALID never waits for TREADY. While TVALID = 1 and TREADY = 0,
TDATA, TKEEP and TLAST hold. During reset and on the first edge after aresetn rises, m_axis_tvalid
= 0 and s_axis_tready = 0. No TUSER, TID or TDEST.

### 5.3 Syndrome input stream

- One shot is one packet of BEATS beats on s_axis, packed as in 0.6. Beat w carries
  Z-detectors zd = 64w to 64w + 63 in TDATA bits 0 to 63. TLAST = 1 on beat BEATS - 1 only.
  X-type detectors never arrive (0.5).
- Framing is by TLAST only. qec_top counts beats from the first beat after reset, after a
  TLAST, or after a CLEAR. A packet whose length is not BEATS is a length error:
  - longer than BEATS: beats after beat BEATS - 1 are accepted and dropped until TLAST.
  - shorter than BEATS: the missing beats are not waited for; the packet ends at its TLAST.
  - Either way the shot is not decoded. Its result header has LEN_ERR = 1, PRED_OBS0 = 0,
    OVERFLOW = 0 and NUM_EVENTS = 0, its EBEATS edge-vector beats are all 0, and it is sent in
    order like any other result.
- TDATA bits at zd >= NZDET (last beat padding) are ignored. Bits zd = 0 to NZDET - 1 reach
  qec_core unchanged, in zd order (0.5).
- s_axis_tready = 0 while CTRL.ENABLE = 0 and no shot is part way in, and whenever the core cannot
  take another beat. How many shots qec_top and qec_core hold at once (input of shot n + 1
  overlapping the decode of shot n, or one shot at a time) is implementation defined (4.11);
  results stay in input order either way (2.3).
- Interface to the core (inside qec_top, given here so the top and the core agree on names):

      qec_core ports used by qec_top:
        input  logic             clk, rst_n,
        input  logic [NZDET-1:0] syn,          // syn[zd] = event at Z-detector zd
        input  logic             syn_valid,    // one cycle pulse, one shot
        output logic             syn_ready,
        output logic             res_valid,
        input  logic             res_ready,
        output logic             res_obs0,     // predicted flip of observable 0
        output logic [NEDGE-1:0] res_edges,    // res_edges[e] = 1: edge e (3.5 order) in the correction
        output logic             res_overflow  // OVERFLOW of 4.7

  qec_core takes the whole shot as one NZDET-bit vector (one processing element per detector
  vertex, as Helios's distributed design, https://github.com/NamiLiy/Helios_scalable_QEC; SPEC
  section 4 is written fresh and no Helios RTL is copied). Round-by-round sliding-window decode is a v2 option.
  res_overflow is 1 only when the watchdog of 4.4 step (3) fires (NITER == ITER_MAX = 2*NEDGE).
  By invariant I5 (4.9) it never fires on a correct core, and the model never sets it. Any other
  internal limit the RTL adds must not set res_overflow for an input the model decodes.

### 5.4 Result output stream

One result per shot, in the same order as the input packets. A result is RES_BEATS = 1 + EBEATS
beats (2.3): one 64-bit header beat, then the correction edge vector res_edges in EBEATS beats. Edge-vector beat
w (w = 0 to EBEATS - 1) carries edges e = 64w to 64w + 63; edge e is
`bit(edge_beat[e // 64], e % 64)`; bits e >= NEDGE are 0. The edge vector is all 0 when LEN_ERR
or OVERFLOW is 1. Header TDATA fields:

| Bits | Field | Meaning |
|---|---|---|
| [0] | PRED_OBS0 | Decoder's predicted flip of observable 0 (section 4). 0 when LEN_ERR or OVERFLOW is 1. |
| [1] | LEN_ERR | Input packet length was not BEATS (5.3). |
| [2] | OVERFLOW | qec_core gave up on this shot (res_overflow). |
| [7:3] | 0 | Reserved, 0. |
| [23:8] | NUM_EVENTS | Number of Z-type detection events in the shot: popcount of the NZDET input bits. 0 when LEN_ERR = 1. Largest value is NZDET = 720 (D = 11, ROUNDS = 11), or 1176 for the D = 13 stretch build; both fit 16 bits. |
| [31:24] | SEQ | Result sequence number mod 256: the low 8 bits of SHOTS_DONE before this header (results whose last beat was accepted since reset or the last CLEAR, 1.1). Lets the host spot a lost or doubled result. |
| [63:32] | CYCLES | Decode latency (below). Saturates at 0xFFFF_FFFF. Not compared with the model. |

- CYCLES: let eL be the edge where the shot's TLAST input beat is accepted, and e1 the first edge
  where m_axis_tvalid = 1 with this shot's result header on TDATA. CYCLES = e1 - eL. It measures the time
  from the last syndrome beat to the answer, the figure that matters for real-time decoding. It
  does not include input transfer (BEATS beats) or output back-pressure after e1.
- m_axis_tlast: a batch counter starts at 0 after reset and after CLEAR. It counts results, not
  beats: it counts up by 1 at the handshake of each result's last beat (beat RES_BEATS - 1). The
  last beat of a result has TLAST = 1 when that count reaches max(BATCH_LEN, 1), and the counter
  then returns to 0. No other beat has TLAST = 1. The host sets BATCH_LEN to the number of shots
  in one S2MM transfer, so each DMA transfer ends on the last beat of its last shot.
- m_axis_tkeep is 8'hFF on every beat.
- irq = CTRL.IRQ_EN & STATUS.BATCH_DONE. The board software may use the DMA interrupts
  (mm2s_introut, s2mm_introut through an xlconcat) instead; irq is wired to a third
  xlconcat input so both are available.

### 5.5 Worked example (d = 3, ROUNDS = 1, BATCH_LEN = 1)

N_DET = 8, NZDET = 4, BEATS = 1, NEDGE = 9, EBEATS = 1, RES_BEATS = 2. Only the t = 0 layer is
kept and zd = zi. A .dets.b8 shot byte
0x06 (zd = 1 and zd = 2: Z1 and Z2, which share data qubit d4, 0.4) becomes one beat
s_axis_tdata = 64'h0000_0000_0000_0006, TLAST = 1. The result header (SHOTS_DONE was 0 before
it) has NUM_EVENTS = 2, SEQ = 0, LEN_ERR = 0, OVERFLOW = 0, PRED_OBS0 from section 4, so
m_axis_tdata[31:0] = 32'h0000_0200 | PRED_OBS0. One edge-vector beat follows (beat 1 of 2) and
carries TLAST = 1. Section 4 gives the single edge 4 (4.10, syndrome 0110), so beat 1 is
64'h0000_0000_0000_0010 and PRED_OBS0 = 0 (the same example as 2.6).

Length-error example: same build, a packet of 2 beats with TLAST on the second. The result header
has m_axis_tdata[31:0] = 32'h0000_0002 for SEQ = 0, its one edge-vector beat is 0 and carries
TLAST = 1, and LEN_ERRS becomes 1 at that beat's handshake.

### 5.6 Target

Target clock 150 MHz on xczu7ev-ffvc1156-2-e (board part zcu104:part0:1.1).

## 6. Shot files and result files

### 6.1 The circuits (tools/gen_shots.py `build_circuit`)

    build_circuit(d: int, rounds: int, p: float) -> stim.Circuit

- rounds must be 1 (code capacity) or d (phenomenological). Any other value raises ValueError.
- p must be a whole multiple of 1e-4 in [0.0001, 0.9999] (6.3 file names). Else ValueError.
- Step 1: `stim.Circuit.generated("surface_code:rotated_memory_z", distance=d, rounds=rounds,
  before_round_data_depolarization=p, before_measure_flip_probability=(p if rounds == d else 0))`.
  after_clifford_depolarization and after_reset_flip_probability are 0. d must be in
  {3, 5, 7, 9, 11, 13}, else ValueError.
- Step 2: rewrite every DEPOLARIZE1(p) instruction, inside REPEAT blocks too, into X_ERROR(p) on
  the same targets in the same place. Nothing else changes, so detectors and their order stay
  exactly as 0.5.
- Why the rewrite: then every edge of section 3 has probability exactly p (data flips p,
  measurement flips p, final readout flips p), the graph is truly unweighted, and p on the plot is
  a bit-flip rate, the noise of the published UF and MWPM thresholds (UF 9.9% code capacity, 2.6%
  phenomenological, https://arxiv.org/abs/1709.06218 ; MWPM 10.31% and 2.93%,
  https://arxiv.org/abs/quant-ph/0207088 ; those are toric-code values). Without it, data flips
  would have rate 2p/3 and the final layer rate p.
- Resulting noise per mode:
  - Code capacity: one X_ERROR(p) layer on all data qubits before round 0. Measurements perfect.
  - Phenomenological: X_ERROR(p) on all data before each of the d rounds, X_ERROR(p) before every
    ancilla MR (Z and X ancillas), X_ERROR(p) before the final data measurement.
- gen_shots.py also writes the circuit text to `shots/d{D}_r{R}_p{PPPP}.stim` (no seed in the
  name; the circuit does not depend on it) for audit.

### 6.2 Detection-event file `.dets.b8` (Z detectors only, zd order)

- Format: Stim b8 (Stim's result format documentation,
  https://github.com/quantumlib/Stim/blob/main/doc/result_formats.md): no header; each shot is NBYTES = ceil(NZDET/8) bytes; bit j
  of a shot is bit (j % 8) of byte j // 8 (LSB first); padding bits are 0.
- Content: bit j of shot n is Z detector zd = j. The file never holds X detectors and never holds
  Stim index order. (Stim's own sample_write cannot be used directly for this reason.)
- Production: sampler = circuit.compile_detector_sampler(seed=SEED). Sample in chunks of
  CHUNK = 65,536 shots (the last chunk smaller) with
  `dets, obs = sampler.sample(n, separate_observables=True)` (bool arrays, shape (n, N_DET) and
  (n, 1)). Column map zcols[zd] = the Stim index k with stim_to_zd(k) = zd, for zd in
  [0, NZDET - 1] (code capacity: k = zd for zd < NZ, 0.5 group 1). Select
  `dets[:, zcols]`, pack each row with `numpy.packbits(row, bitorder="little")` to NBYTES bytes,
  append to the file.
- Code capacity only: assert the dropped Stim t = 1 columns (k in [NZ, 2NZ - 1]) are all 0 in
  every chunk. A non-zero bit means the noise of 6.1 is wrong; gen_shots exits 1.
- Readers: shots = file size // NBYTES; a file size that is not a multiple of NBYTES is an error
  (`bad .dets.b8 size <s> for NBYTES <b>`). Readers take NBYTES from 2.1 for (D, ROUNDS) in the name.
- Reproducibility: Stim results for a fixed seed will differ between Stim versions, may differ
  between machines with different SIMD width, and may differ when the shots are split into
  different call sizes, so CHUNK is part of the record (stim API reference,
  compile_detector_sampler seed notes:
  https://github.com/quantumlib/Stim/blob/main/doc/python_api_reference_vDev.md). The file and
  its sha256 in the manifest are the record. Never regenerate a file and assume the same bits.

### 6.3 Names

    shots/d{D}_r{R}_p{PPPP}_s{SEED}.dets.b8     detection events (6.2)
    shots/d{D}_r{R}_p{PPPP}_s{SEED}.obs.01      true observable flips (6.5)
    shots/d{D}_r{R}_p{PPPP}.stim                circuit text (6.1)
    shots/manifest.json                          one record per shot file (6.6)

- D: decimal, no padding (3, 5, 7, 9, 11, 13). R: ROUNDS, decimal, no padding (1, or equal to D).
- PPPP: p in units of 1e-4, exactly 4 digits, zero padded: PPPP = round(p * 10000), and
  gen_shots asserts abs(PPPP / 10000 - p) < 1e-12. Examples: p = 0.05 is p0500, p = 0.001 is
  p0010, p = 0.12 is p1200, p = 0.025 is p0250.
- SEED: decimal, no padding, 0 <= SEED <= 2^32 - 1.
- Base name regex: `^d(3|5|7|9|11|13)_r([0-9]+)_p([0-9]{4})_s([0-9]+)$`, and R is 1 or D.
- Example: `shots/d5_r1_p0500_s1.dets.b8` holds code-capacity d = 5 shots at p = 5%, seed 1;
  `shots/d7_r7_p0100_s3.obs.01` holds phenomenological d = 7 truth at p = 1%, seed 3.
- Synthetic files (not sampled by Stim, no p, no seed) use `d{D}_r{R}_x{NAME}` with NAME in
  [a-z0-9]+, for example `d3_r1_xall.dets.b8`: all 2^NZDET syndromes, shot n has bit zd = bit
  zd of n (n = 0 to 15 for d = 3 code capacity), so it is one byte per shot, bytes 0x00 to 0x0F
  in order. Synthetic files have no .obs.01 unless the test that uses them defines one.
- CLI: `python3 tools/gen_shots.py --d D --rounds R --p P --shots N --seed S [--outdir shots]`.
  The names are derived; there is no free output name. For p = 0.05 the name is
  `shots/d3_r1_p0500_s1`, never `shots/d3_r1_p0.05_s1`.

### 6.4 Result files (written by the testbench, the board host and the model)

The caller picks a prefix. Threshold runs use `build/results/<source>/<base>` with source in
{model, verilator, board, pymatching} and base the shot file's base name.

`<prefix>.res.bin` (primary record):
- The m_axis result stream exactly as received: per shot, RES_BEATS beats of 8 bytes; beat w of
  the whole run at bytes 8w to 8w + 7, little-endian (how the A53 stores the S2MM buffer and how
  tb_qec.cpp stores a uint64_t). Shot n starts at byte n * RES_BEATS * 8. File size =
  shots * RES_BEATS * 8.
- Written by sim/tb_qec.cpp (Verilator), sw/qec_host.py (board, the S2MM buffers appended in
  batch order, 2.5 step 6) and model/qec_model.py (with CYCLES = 0, since the model has no
  clock).
- Two sources agree on shot n when their RES_BEATS beats are equal after masking header bits
  63:32 (CYCLES). This is the bit-exact compare (0.8).

Derived views (made from .res.bin by tools/resfile.py `unpack(path, d, rounds)`, or written
directly by the testbench):
- `<prefix>.pred.01`: one line per shot, '0' or '1' (PRED_OBS0), then '\n'.
- `<prefix>.corr.01`: one line per shot, NEDGE characters, character e is corr[e] ('0' or '1'),
  then '\n'. Edge order of 3.5.
- `<prefix>.json`: keys `tool`, `d`, `rounds`, `num_det` (= NZDET), `num_edges` (= NEDGE),
  `shots`, `id`, `cycles` (list, one int per shot: the header CYCLES field, bits 63:32 of the
  shot's header beat; 0 for the model), `cycles_max`, `cycles_mean`,
  `invariant_fail`, plus `source`, `clk_mhz`, `dets_file`, `dets_sha256`,
  `res_sha256`, `len_err` (count), `overflow` (count), `time_pst` ("YYYY-MM-DD HH:MM PST"), and
  for the board `counters` (object of 1.1 register names to values read in 2.5 step 5).

PyMatching baseline output is `<prefix>.pred.01` only (it has no edge vector in the qec edge order and no
header).

tools/threshold.py counts a logical error for shot n by 3.6: from .res.bin when it exists
(PRED_OBS0, LEN_ERR, OVERFLOW), else from .pred.01 alone. It never counts a shot twice and checks
shots(.res.bin) = lines(.obs.01).

### 6.5 Observable file `.obs.01`

Stim 01 format with one observable: one line per shot, '0' or '1', then '\n'. Line n is
obs[n, 0] from the same sample call as .dets.b8 shot n. Number of lines = shots in .dets.b8.

### 6.6 Manifest

`shots/manifest.json` is one JSON object keyed by base name. gen_shots.py adds or replaces its
record after both files are fully written:

    "d5_r1_p0500_s1": {
      "d": 5, "rounds": 1, "mode": "cc", "p": 0.05, "pppp": 500, "seed": 1,
      "shots": 100000, "nzdet": 12, "nbytes": 2, "chunk": 65536,
      "dets_sha256": "<hex>", "obs_sha256": "<hex>", "stim_sha256": "<hex>",
      "stim_version": "1.16.0", "numpy_version": "<numpy.__version__>",
      "created_pst": "2026-11-22 14:03 PST"
    }

mode is "cc" for ROUNDS = 1 and "phen" for ROUNDS = D. In the repository, shots/ holds only
points.json. gen_shots.py writes the manifest, the .stim circuit text and the shot files when it
runs; none of them is committed (the root .gitignore excludes the .dets.b8 and .obs.01 files). The
sha256 values in the manifest identify the shot files of a run.

Size check (estimate): D = 11 phenomenological, NBYTES = 90 bytes, 5,000,000 shots is 450 MB of
.dets.b8 plus 10 MB of .obs.01; the matching .res.bin at RES_BEATS = 34 is 5e6 * 272 = 1.36 GB.
Per-shot result files under build/results/<source>/ are not committed. The committed parts of
build/ are build/evidence, build/results/*.csv and build/plots.

