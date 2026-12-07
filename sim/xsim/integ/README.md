# Integrated data path of the ZCU104 block design (XSim)

This testbench runs the stream path of the ZCU104 block design:

    axi_dma_0 M_AXIS_MM2S (model)
      -> mm2s_framer  boards/zcu104/hdl/qec_mm2s_framer.v, parameter BEATS
      -> qec          rtl/qec_axi.v (AXI-Lite registers, s_axis in, m_axis out, irq)
      -> axi_dma_0 S_AXIS_S2MM (model, result sink)

Instance names follow the block design cells of `boards/zcu104/build_bd.tcl` (`mm2s_framer`,
`qec`). The framer contract is SPEC 1.5. No RTL, model, framer or block design file is changed
by anything in this folder.

Two configurations are set up. QEC_D and QEC_ROUNDS choose one (default d3_r1). NZDET, BEATS
and RES_BEATS follow SPEC 2.1:

| TAG | NZDET | NBYTES | framer BEATS | NEDGE | RES_BEATS | shots | work folders |
|---|---|---|---|---|---|---|---|
| d3_r1 | 4 | 1 | 1 | 9 | 2 | `d3_r1_p1500_s1` (p 0.15) | `work`, `out` |
| d5_r5 | 72 | 9 | 2 | 210 | 5 | `d5_r5_p0100_s1` (p 0.01) | `work_d5_r5`, `out_d5_r5` |

## Files

| file | what it is |
|---|---|
| `tb_integ.sv` | top `tb_integ`: DMA MM2S model, framer (or bypass), `qec_axi`, S2MM sink, AXI-Lite host, checks |
| `run_integ.sh` | every step: compile, shots, run, check, hs, probe, wcfg, png |
| `check_hs_vcd.py` | checks the three handshake rows in the VCD (step hs), Python standard library only |
| `cmp_vcd_rows.py` | compares every row of two VCD files of this bench and lists the rows that moved, Python standard library only |
| `view_integ.tcl` | row lists and modes for XSim: log the rows, probe them, build the wcfg files, take the GUI screenshots |
| `xwin.py` | small X11 helper (ctypes on libX11 and libXtst) that sizes the XSim window under Xvfb and clicks the wave panel tab |
| `work`, `out` | symlinks to INTEG_DATA for d3_r1 (not in git) |
| `work_d5_r5`, `out_d5_r5` | symlinks to INTEG_DATA for d5_r5 (not in git) |

## Commands

```bash
cd sim/xsim/integ
PY=/path/to/python ./run_integ.sh all                            # d3_r1
QEC_D=5 QEC_ROUNDS=5 PY=/path/to/python ./run_integ.sh all       # d5_r5
# or one step: compile shots run check hs probe wcfg png
```

`PY` must have stim and numpy (default `../../../.venv/bin/python`, then `python3`). `VIVADO`
sets the Vivado path (default `/tools/Xilinx/2025.2/Vivado/bin/vivado`). `PNG_DIR` sets the
PNG folder (default `out/png` of the TAG). `INTEG_P` overrides p. Every xvlog, xelab and xsim
call runs in `systemd-run --user --scope -p MemoryMax=8G -p MemorySwapMax=0`, stdin from
/dev/null, and starts only when MemAvailable is at least 12 GB. The whole flow takes about 2
minutes for d3_r1 and about 5 minutes for d5_r5. Below, `out/` means the out folder of the TAG
and TAG is `d3_r1` or `d5_r5`.

| step | what it does | output in `out/` |
|---|---|---|
| compile | xvlog `rtl/*.sv` (`qec_pkg.sv` first, `-d QEC_D=<D> -d QEC_ROUNDS=<ROUNDS>`), `rtl/qec_axi.v`, the framer, `tb_integ.sv` (`-d INTEG_FR_BEATS=<BEATS>`); xelab `-debug typical` twice | snapshots `integ_snap` (USE_FRAMER=1) and `integ_ctl_snap` (USE_FRAMER=0) in `work/` |
| shots | `tools/gen_shots.py --d <D> --rounds <ROUNDS> --p <p> --shots 4 --seed 1`, then `model/qec_model.py`, the command `sim/regress.sh` uses | `shots/<base>.dets.b8`, `model/<base>.*` |
| run | board path with waves, then the negative control without waves | `integ_TAG.wdb`, `integ_TAG.vcd`, `sim/integ_TAG.*`, `run_integ_TAG.log`, `events.txt`, `ctl/integ_ctl.*`, `control_TAG.log` |
| check | reads the two logs and compares `.corr.01` and `.pred.01` with the model (`cmp`) | `check_integ_TAG.log`, last line `INTEG PASS TAG ...` or `INTEG FAIL ...` |
| hs | `check_hs_vcd.py` on `integ_TAG.vcd` (see Wave views); `all` stops here on a FAIL | `check_hs_TAG.log`, last line `HS_CHECK PASS TAG ...` or `HS_CHECK FAIL TAG ...` |
| probe | every row path exists in `integ_snap` | `check_rows.log` (`WAVES_CHECK: 39 rows found, 0 missing`) |
| wcfg | three wave views from the wdb, batch mode | `view_integ_{overview,framing,results}.wcfg`, `wcfg.log` |
| png | XSim GUI on the wdb under `xvfb-run -s "-screen 0 2560x1440x24"`, `LIBGL_ALWAYS_SOFTWARE=1`, a fresh HOME; opens each wcfg and grabs the screen with ImageMagick `import -window root` | `PNG_DIR/<view>.png`, `png_gui.log` |

The framer BEATS reaches the testbench as the xvlog define `INTEG_FR_BEATS`, not as an xelab
`-generic_top`. A generic_top value that differs from the default renames the XSim top scope
(for example `/\tb_integ(FR_BEATS=2) `), and then no wave row path under `/tb_integ` is found.

## Stimulus

- Shots, d3_r1: the 4 shots of `d3_r1_p1500_s1.dets.b8` (bytes 07 04 06 01, so 3, 1, 2 and 1
  defects).
- Shots, d5_r5: the 4 shots of `d5_r5_p0100_s1.dets.b8`, 9 bytes each:
  `50 00 00 00 20 00 00 00 20`, `00 00 14 00 00 00 80 00 08`, `00 00 00 00 40 00 04 00 00`,
  `00 00 00 00 0a 00 00 00 00`. That is 4, 4, 2 and 2 defects. Byte 8 (beat 1) is non-zero in
  shots 0 and 1, so the second beat of a shot carries real detector bits. p = 0.01 is one of the
  `sim/regress.sh` d5_r5 rates; with seed 1 every one of the 4 shots has at least one defect.
- MM2S: ONE transfer of K = 4 shots, K * BEATS beats (4 for d3_r1, 8 for d5_r5), packed by the
  byte copy rule of SPEC 2.2. TLAST is on the last beat of the transfer only (axi_dma_0 Simple
  mode, SPEC 1.5). TVALID is low for 2, 3 and 1 cycles before beats 1, 3 and 4 of every 5.
- S2MM: armed for K * RES_BEATS beats. TREADY follows the fixed pattern 0110111 (bit cyc % 7),
  so 2 of every 7 cycles back-pressure the result stream.
- AXI-Lite: the order of `sw/qec_host.py run_file`: identity reads (ID, VERSION, D, ROUNDS,
  NZDET, BEATS, RES_BEATS, NEDGE, CLK_MHZ), CTRL = 0, wait for BUSY = 0, HIST_SHIFT = 4,
  CLEAR with ENABLE = 0 (SPEC 1.2), W1C of STATUS, CTRL = 0, BATCH_LEN = K, ENABLE; after the
  batch CTRL = 0, wait for BUSY = 0, read every counter and the histogram. One difference:
  ENABLE is written as CTRL = 0x5 (ENABLE and IRQ_EN), so the irq row shows BATCH_DONE.
- The testbench also checks that register 0x01C (BEATS) equals the framer parameter BEATS, as
  the board host does.

## Checks (board path, USE_FRAMER = 1)

`tb_integ.sv` prints `INTEG TB OK TAG ...` only when all of these hold, and `run_integ.sh
check` then prints `INTEG PASS TAG ...` after the model compare:

- exactly 1 DMA TLAST, K * BEATS MM2S beats, K packets into qec s_axis (one per shot);
- every qec s_axis beat has TLAST exactly when it is beat BEATS - 1 of a shot (with BEATS = 2:
  beats 1, 3, 5 and 7 of the transfer), and qec s_axis took K * BEATS beats;
- S2MM got exactly K * RES_BEATS beats; of those accepted beats only the last beat of
  result K has TLAST, because BATCH_LEN = K (SPEC 5.4: TLAST closes the batch, not each
  result); TKEEP 0xFF;
- per result: SEQ = 0, 1, 2, 3; LEN_ERR 0; OVERFLOW 0; reserved bits 0; NUM_EVENTS = popcount;
  edge padding bits (e >= NEDGE) 0;
- irq rose once, at the S2MM TLAST beat, and fell after CTRL = 0; no extra result; STATUS 0x2;
- counters: SHOTS_IN = SHOTS_DONE = K, LEN_ERRS 0, OVERFLOWS 0, PRED_ONES, EVENTS_TOTAL,
  CYCLES_LAST, CYCLES_MAX, CYCLES_SUM and the histogram agree with the headers (SPEC 1.4);
- `out/sim/integ_TAG.corr.01` and `.pred.01` are byte-identical to the model output.

## Negative control (USE_FRAMER = 0)

The same stimulus with the framer bypassed: the MM2S stream goes straight into qec s_axis. The
control prints one line `INTEG CONTROL no framer: ...`. `run_integ.sh check` fails if that line
does not end in `defect shown 1`. On 5 Dec 2026:

- d3_r1: qec_top saw 1 packet of 4 beats, returned 1 result with LEN_ERR 1 (header
  0x0000000900000002), LEN_ERRS 1, ERR_SEEN 1, and S2MM got 16 of 64 bytes with no TLAST before
  the 20,000 cycle wait ran out.
- d5_r5: qec_top saw 1 packet of 8 beats, returned 1 result with LEN_ERR 1 (header
  0x0000000900000002), LEN_ERRS 1, ERR_SEEN 1, and S2MM got 40 of 160 bytes (1 result of 5
  beats, where 4 results were expected) with no TLAST before the 20,000 cycle wait ran out.

That is the defect the framer removes (SPEC 1.5).

## Wave views

Rows are read-only `mon_*` copies in `tb_integ.sv` where a short path helps (counters, header
fields of the last header S2MM accepted, registered handshake pulses). XSim names the framer scope
`/tb_integ/g_fr.mm2s_framer`. Group colours avoid red, orange, blue and yellow (the XSim X, U, Z
and cursor colours).

| view | zoom | markers | groups |
|---|---|---|---|
| overview | ENABLE write - 100 ns to irq + 300 ns | E ENABLE write, L DMA TLAST, Q irq | clock and reset; AXI-Lite host; axi_dma_0 MM2S stream; framer output into qec s_axis; qec m_axis into S2MM; interrupt |
| framing | first MM2S beat - 60 ns to DMA TLAST + 60 ns | S0 to S2 shot ends, "L DMA TLAST, S3 end" | clock; MM2S stream (DMA side) with DMA TLAST count; mm2s_framer (cnt, at_end, TLAST); qec s_axis (framer side) |
| results | first result beat - 60 ns to irq + 150 ns | R0 to R3 headers; the cursor is on the S2MM TLAST beat | clock; qec m_axis into S2MM; result header fields (SEQ, LEN_ERR, PRED_OBS0, NUM_EVENTS, CYCLES, SHOTS_DONE); status and interrupt |

The DMA TLAST beat is also the end of the last shot, so the framing view puts one marker there
with the label "L DMA TLAST, S3 end" (two markers at one time hide each other's label). For
d3_r1 that marker is at 1,010.203 ns, and the saved `view_integ_framing.wcfg` holds S0, S1, S2
and "L DMA TLAST, S3 end". The first d3_r1 images of 5 Dec 2026 (06:45 PST) were made before
this change: their framing view has no S3 marker, only "L DMA TLAST" at that time. The d3_r1
rerun of 5 Dec 2026 (14:30 PST) has the merged marker.

The three handshake rows ("DMA TLAST handshake", "shot end handshake into qec", "S2MM TLAST
handshake") are registered. At each rising edge of aclk a row takes TVALID && TREADY && TLAST of
its stream, the same sample the counters take. So the row goes to 1 at the rising edge that
accepts a beat with TLAST and stays 1 for one clock cycle (6.668 ns in the VCD), until the next
rising edge. It never changes between rising edges. The EVENT times, and so the markers, are
1 ps later than the clock edge in the VCD (`now_ps()` adds 0.5 before a cast that already
rounds), so each pulse starts at its marker.

With BEATS = 1 (d3_r1) every beat is a shot end: the framer counter `cnt` stays 0, `at_end` and
the framer TLAST stay 1, and the row "shot end handshake into qec" pulses after every accepted
beat, while "DMA TLAST handshake" pulses once.

With BEATS = 2 (d5_r5) `cnt` counts 0, 1, 0, 1 on the accepted beats. `at_end` and the framer
TLAST are 1 while `cnt` = 1, so "shot end handshake into qec" has 4 pulses, one after each of
beats 1, 3, 5 and 7 of the transfer, and "DMA TLAST handshake" has 1, after beat 7. The framer
TLAST rises at the edge that accepts a shot's first beat, and the MM2S model holds TVALID of that
beat until the next falling edge. When a TVALID gap follows that beat, a combinational AND of
TVALID, TREADY and TLAST is 1 for half a cycle that no rising edge samples. The first d5_r5 run
of 5 Dec 2026 used that AND: its qec row had 6 windows, 4 real. The framer TLAST also stays 1 while TVALID is low in the gaps before a
shot's second beat; only the handshake counts.

`run_integ.sh hs` checks the three rows in the VCD with `check_hs_vcd.py`: the window count (1, K
and 1), every window holds an accepting edge (TVALID, TREADY and TLAST all 1 just before a rising
edge), every accepting edge has its window, and the row changes only at rising edges, with the
value "this edge accepted a TLAST beat". d5_r5 on 5 Dec 2026: `HS_CHECK PASS d5_r5: windows
mon_dma_tlast_hs 1, mon_qec_tlast_hs 4, mon_s2mm_tlast_hs 1`. d3_r1 rerun on 5 Dec 2026 (14:30
PST): `HS_CHECK PASS d3_r1: windows mon_dma_tlast_hs 1, mon_qec_tlast_hs 4, mon_s2mm_tlast_hs 1`.

`cmp_vcd_rows.py OLD.vcd NEW.vcd` compares every row of two VCD files. On the d3_r1 VCD with
the combinational rows against the rerun VCD, 36 of 39 rows are the same and only the three
handshake rows differ. Each of their pulses now starts at its accepting edge, one clock cycle
(6.668 ns) later than the old pulse, which ended there. The first two qec pulses were also half
a cycle wide (606.788 to 610.122 ns and 626.792 to 630.126 ns) and are now one cycle wide.

Two rows show X before their first load, as designed: `m_axis TDATA` before the first result
(the output data register has no reset and is only read while TVALID = 1) and "held shot
LEN_ERR" before the first shot (only read while "qec input holds a shot" is 1).

The m_axis TLAST wire is also high while TVALID is 0 between results 3 and 4: `qec_axis_out`
drives it from its beat and batch counters, and AXI4-Stream ignores TLAST while TVALID is 0. The
row "S2MM TLAST handshake" shows the one beat that S2MM accepted with TLAST.

To open a view: `xsim out/integ_d3_r1.wdb -gui -view out/view_integ_results.wcfg` (or
`out_d5_r5/integ_d5_r5.wdb` with `out_d5_r5/view_integ_results.wcfg`).
