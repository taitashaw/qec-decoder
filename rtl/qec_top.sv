// qec_top: the decoder top (SPEC 5.1, ports exactly SPEC 5.2). Written from SPEC.md only.
// Wiring only, plus two small registers:
//   cyc_now   64-bit free-running cycle counter, 0 in reset, +1 on every edge after (SPEC 0.7). The
//             framers stamp the TLAST input edge eL with it and form CYCLES = e1 - eL (SPEC 2.4).
//   meta      {len_err, events, stamp} of the shot in qec_core, captured at the shot handshake
//             qec_axis_in to qec_core and held until that shot's result handshake (the core holds one
//             shot, so the next shot handshake comes after it).
// Data path: qec_axis_in (one input holding register) -> qec_core (one shot) -> qec_axis_out (one output
// holding register), so up to three shots are in flight and results stay in input order. A LEN_ERR shot
// reaches the core as an all-zero syndrome (qec_axis_in clears it) and qec_axis_out forces its header
// and edge beats (SPEC 5.3, 5.4).
// qec_stats counts SHOTS_IN at the input TLAST handshake and every other counter at the handshake of a
// result's last beat (SPEC 1.1, controller ruling 2). qec_axil: BUSY = a shot part way in or held, in the
// core, or part way out; BATCH_DONE at a TLAST last beat; ERR_SEEN at the last beat of a LEN_ERR or
// OVERFLOW result. clear_pulse (CTRL.CLEAR, gated by BUSY = 0) goes to qec_stats, qec_axis_in and
// qec_axis_out. Reset is synchronous and active low (SPEC 5.2).
module qec_top import qec_pkg::*; (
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
  /* verilator lint_off UNUSEDSIGNAL */
  input  logic [7:0]  s_axis_tkeep,     // ignored (all bytes are always valid)
  /* verilator lint_on UNUSEDSIGNAL */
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
  // ------------------------------------------------------------ cycle counter (SPEC 0.7)
  logic [63:0] cyc_now;
  always_ff @(posedge aclk)
    if (!aresetn) cyc_now <= '0;
    else          cyc_now <= cyc_now + 64'd1;

  // ------------------------------------------------------------ register file
  qec_stats_t  stats;
  logic        ctrl_enable, clear_pulse, busy;
  logic [15:0] batch_len;
  logic [4:0]  hist_shift;
  /* verilator lint_off UNUSEDSIGNAL */
  logic        ctrl_irq_en, status_batch_done, status_err_seen;   // already folded into irq and STATUS
  /* verilator lint_on UNUSEDSIGNAL */

  // ------------------------------------------------------------ input framer
  logic             shot_valid, shot_ready, shot_len_err, in_tlast_hs, in_busy;
  logic [NZDET-1:0] shot_syn;
  logic [15:0]      shot_events;
  logic [63:0]      shot_stamp;

  qec_axis_in u_in (
    .clk(aclk), .rst_n(aresetn), .clear(clear_pulse), .enable(ctrl_enable),
    .s_axis_tdata, .s_axis_tlast, .s_axis_tvalid, .s_axis_tready,
    .cyc_now, .shot_valid, .shot_ready, .shot_syn, .shot_len_err, .shot_events, .shot_stamp,
    .in_tlast_hs, .busy(in_busy));

  // ------------------------------------------------------------ core and its shot metadata
  logic             core_syn_ready, core_res_valid, core_res_ready, core_obs0, core_ovf;
  logic [NEDGE-1:0] core_edges;
  logic             meta_len_err;
  logic [15:0]      meta_events;
  logic [63:0]      meta_stamp;

  assign shot_ready = core_syn_ready;

  always_ff @(posedge aclk)
    if (shot_valid && core_syn_ready) begin
      meta_len_err <= shot_len_err;
      meta_events  <= shot_events;
      meta_stamp   <= shot_stamp;
    end

  /* verilator lint_off PINCONNECTEMPTY */
  qec_core u_core (
    .clk(aclk), .rst_n(aresetn),
    .syn(shot_syn), .syn_valid(shot_valid), .syn_ready(core_syn_ready),
    .res_valid(core_res_valid), .res_ready(core_res_ready),
    .res_obs0(core_obs0), .res_edges(core_edges), .res_overflow(core_ovf),
    .res_grow_steps());                       // debug only (controller ruling 17)
  /* verilator lint_on PINCONNECTEMPTY */

  // ------------------------------------------------------------ result framer
  logic        hdr_pred, hdr_len_err, hdr_ovf, last_hs, err_hs, out_busy;
  /* verilator lint_off UNUSEDSIGNAL */
  logic        hdr_hs;                        // counters update at last_hs, not at the header (ruling 2)
  /* verilator lint_on UNUSEDSIGNAL */
  logic [15:0] hdr_events;
  logic [31:0] hdr_cycles;

  qec_axis_out u_out (
    .clk(aclk), .rst_n(aresetn), .clear(clear_pulse),
    .res_valid(core_res_valid), .res_ready(core_res_ready),
    .res_obs0(core_obs0), .res_overflow(core_ovf), .res_len_err(meta_len_err),
    .res_events(meta_events), .res_stamp(meta_stamp), .res_edges(core_edges),
    .cyc_now, .shots_done(stats.shots_done), .batch_len,
    .m_axis_tdata, .m_axis_tkeep, .m_axis_tlast, .m_axis_tvalid, .m_axis_tready,
    .hdr_hs, .hdr_pred, .hdr_len_err, .hdr_ovf, .hdr_events, .hdr_cycles,
    .last_hs, .err_hs, .busy(out_busy));

  // ------------------------------------------------------------ counters and histogram
  qec_stats u_stats (
    .clk(aclk), .rst_n(aresetn), .clear(clear_pulse),
    .in_tlast_hs, .last_hs, .hdr_pred, .hdr_len_err, .hdr_ovf, .hdr_events, .hdr_cycles,
    .hist_shift, .stats);

  assign busy = in_busy | ~core_syn_ready | out_busy;

  qec_axil u_axil (
    .aclk, .aresetn,
    .s_axi_awaddr, .s_axi_awprot, .s_axi_awvalid, .s_axi_awready,
    .s_axi_wdata, .s_axi_wstrb, .s_axi_wvalid, .s_axi_wready,
    .s_axi_bresp, .s_axi_bvalid, .s_axi_bready,
    .s_axi_araddr, .s_axi_arprot, .s_axi_arvalid, .s_axi_arready,
    .s_axi_rdata, .s_axi_rresp, .s_axi_rvalid, .s_axi_rready,
    .stats, .busy, .batch_done_set(last_hs & m_axis_tlast), .err_seen_set(err_hs),
    .ctrl_enable, .ctrl_irq_en, .clear_pulse, .batch_len, .hist_shift,
    .status_batch_done, .status_err_seen, .irq);
endmodule
