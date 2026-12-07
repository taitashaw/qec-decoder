# XSim wave views of qec_top: RTL and routed netlist, d = 3, MODE cc

Two wave views of one decoded shot, made in batch mode (no GUI window is needed to build them):

| view | design | snapshot | waveform database |
|---|---|---|---|
| gate | post-route netlist `build/ooc/d3_r1/qec_top_funcsim.v` (Vivado `write_verilog -mode funcsim`, no timing) + `glbl.v` | `work_gate/gate_snap` | `gate_d3_cc.wdb` |
| rtl | `rtl/*.sv` (`qec_pkg.sv` first) with `-d QEC_D=3 -d QEC_ROUNDS=1` | `work_rtl/rtl_snap` | `rtl_d3_cc.wdb` |

Both are driven by the unchanged shot host `sim/xsim/tb_funcsim.sv`. `waves_mon.sv` is a
second top module that only reads testbench nets and prints `EVENT <name> <time_ps>` lines; it
drives nothing. Both snapshots are elaborated with `-debug typical`.

The shot: `sim/selftest/t01_bulk.b8` (`NSHOTS=1`, NZDET 4), one of the four self-test shots of the
d = 3 gate-level batch. It has two defects, Z1 and Z2 (byte 0x06), which the hand table decodes to the
correction {4} and prediction 0 (`sim/selftest/NOTES.md`). Both views give that result:
`out_gate/shot.corr.01` and `out_rtl/shot.corr.01` are `000010000`, `shot.pred.01` is `0`, the
header CYCLES is 25, and `cmp out_gate/shot.res.bin out_rtl/shot.res.bin` prints nothing.

## Commands

```bash
cd sim/xsim/waves
./build_waves.sh compile gate   # and: compile rtl
./build_waves.sh run gate       # gate_d3_cc.wdb, run_gate_d3_cc.log, events_gate.txt
./build_waves.sh probe gate     # check_gate.log: WAVES_CHECK: 25 rows found, 0 missing
./build_waves.sh wcfg gate      # view_gate_{overview,ingest,result}.wcfg, log wcfg_gate.log
./open_waves.sh gate            # GUI on gate_d3_cc.wdb (rtl: rtl_d3_cc.wdb), log open_gate.log
```

Every xvlog, xelab and xsim call runs in `systemd-run --user --scope -p MemoryMax=8G
-p MemorySwapMax=0`, stdin from /dev/null. `SHOT=<file.b8>` replaces the shot; `VIVADO`
replaces the Vivado path. `open_waves.sh` sets `LIBGL_ALWAYS_SOFTWARE=1` and `DISPLAY` (default `:0`).

## Rows

`waves_common.tcl` holds the shared mechanics (`log`, `check`, `build`
and GUI modes). `view_gate.tcl` and `view_rtl.tcl` set `view`, `groups`, `parts` and call `wv_main`.

| group | colour | rows |
|---|---|---|
| 0 clock and reset | #00FF00 | aclk, aresetn |
| 1 AXI-Lite | #FF55FF | s_axi_awaddr, s_axi_awvalid, s_axi_awready, s_axi_wdata, s_axi_wvalid, s_axi_wready, s_axi_bvalid, s_axi_bready, s_axi_araddr, s_axi_arvalid, s_axi_arready, s_axi_rdata, s_axi_rvalid, s_axi_rready |
| 2 syndrome in | #00FFFF | s_axis_tdata, s_axis_tvalid, s_axis_tready, s_axis_tlast |
| 3 result out | #B58CFF | m_axis_tdata, m_axis_tvalid, m_axis_tready, m_axis_tlast |
| 4 interrupt | #20C0A0 | irq |
| 5 decoder core (rtl only) | #FFA0D0 | u_ctrl.state, u_ctrl.grow_steps, u_ctrl.wait_cnt, u_core.syn_q, u_core.busy_any, u_core.odd_any, u_core.e_full, u_core.res_valid, u_core.res_edges, u_core.res_obs0 |

The gate view has 25 port rows, the RTL view 35 rows. `u_ctrl.state` is the qec_ctrl FSM
register (`state_t`, 4 bits: S_IDLE, S_LOAD, S_SETTLE, S_GROW, S_MERGE, S_REBUILD, S_REFLOOD,
S_PEEL1, S_PEEL2, S_DONE); `u_ctrl.grow_steps` is NITER of SPEC 4.4. The netlist has no core
group: synthesis splits these registers into FDRE and LUT nets with generated names.
No group uses red, orange, blue or yellow (the XSim X, U, Z and cursor colours).

## Parts (zoom windows), from events_<v>.txt

| part | zoom start | zoom end | markers |
|---|---|---|---|
| overview | 0 | irq_rise + 200,000 ps (first_out + 200,000 ps when irq never rises) | A aresetn, I first in, O first out (Q irq if it rose) |
| ingest | first_in - 100,000 ps | last_in + 100,000 ps | I first in, L last in |
| result | last_in | first_out + 100,000 ps | L last in, O first out |

## Measured events

`events_gate.txt` (from `run_gate_d3_cc.log`):

| event | time_ps | meaning |
|---|---|---|
| aresetn_rise | 106688 | aresetn rises (testbench, falling edge after rising edge 16) |
| first_in | 316730 | first s_axis handshake (rising edge 48) |
| last_in | 316730 | s_axis handshake with tlast: the same beat, NZDET 4 fits one 64-bit beat |
| first_out | 483430 | first m_axis handshake, the header beat (rising edge 73) |
| irq_rise | none | irq stays 0 for the whole run |

`events_rtl.txt` (from `run_rtl_d3_cc.log`):

| event | time_ps | meaning |
|---|---|---|
| aresetn_rise | 106688 | as gate |
| first_in | 316730 | as gate |
| last_in | 316730 | as gate |
| first_out | 483430 | as gate |
| irq_rise | none | as gate |

Clock: rising edge k at 3,334 ps + (k - 1) x 6,668 ps (`#3.3335` rounds to 3,334 ps at the 1 ps
precision). The two tables are equal: every event is a handshake sampled at a rising edge, or a
level driven by the testbench, so the 100 ps output delay of the UNISIM FDRE model
(`assign #100 Q = Q_out`) does not move them. That delay shows only on register output rows of
the gate view. Measured on both live snapshots with 10 ps steps (xsim batch, same shot); each time is the
first 10 ps step that shows the new value, so it is the change time rounded up to 10 ps:

| row | rtl change | gate change |
|---|---|---|
| s_axis_tready 1 to 0 | 316,730 ps (edge 48) | 316,830 ps |
| s_axis_tready 0 to 1 | 323,400 ps (edge 49) | 323,500 ps |
| m_axis_tvalid 0 to 1 | 476,770 ps (edge 72) | 476,870 ps |
| m_axis_tvalid 1 to 0 | 490,100 ps (edge 74) | 490,200 ps |

The edge counts are equal: the header beat follows the syndrome beat by 25 rising edges in both.

irq never rises because tb_funcsim.sv writes CTRL = 1 (ENABLE) and never sets CTRL.IRQ_EN, and
SPEC 1.1 makes irq = CTRL.IRQ_EN & STATUS.BATCH_DONE. The irq row is still shown, at 0.
