// qec_axil: AXI4-Lite slave and register file (SPEC 1.1, 1.2, 5.2). Written from SPEC.md only.
//
// Write channel: AW and W are accepted in either order or together. Once both are held the write is
// done, BVALID rises and is held until BREADY. No new AW or W is accepted while a response is pending
// (one write in flight). Read channel: one read in flight; RDATA is registered at the AR handshake and
// RVALID is held until RREADY. Every response is OKAY. Byte strobes and prot are ignored (SPEC 1.2).
// Addresses are decoded on [11:2]; reads of unmapped offsets return 0, writes to them are ignored.
//
// CTRL.CLEAR (bit1) is not stored: a write with bit1 = 1 while busy = 0 gives clear_pulse for one cycle
// and clears STATUS bits 1 and 2 here; qec_stats clears the counters and the batch counter on the pulse.
// A STATUS set and a W1C or CLEAR in the same cycle: the set wins, so no event is lost.
module qec_axil import qec_pkg::*; (
  input  logic aclk, aresetn,
  /* verilator lint_off UNUSEDSIGNAL */
  input  logic [11:0] s_axi_awaddr, input logic [2:0] s_axi_awprot, input logic s_axi_awvalid, output logic s_axi_awready,
  input  logic [31:0] s_axi_wdata,  input logic [3:0] s_axi_wstrb,  input logic s_axi_wvalid,  output logic s_axi_wready,
  output logic [1:0]  s_axi_bresp,  output logic s_axi_bvalid, input logic s_axi_bready,
  input  logic [11:0] s_axi_araddr, input logic [2:0] s_axi_arprot, input logic s_axi_arvalid, output logic s_axi_arready,
  /* verilator lint_on UNUSEDSIGNAL */
  output logic [31:0] s_axi_rdata,  output logic [1:0] s_axi_rresp, output logic s_axi_rvalid, input logic s_axi_rready,
  input  qec_stats_t  stats,
  input  logic busy, batch_done_set, err_seen_set,
  output logic ctrl_enable, ctrl_irq_en, clear_pulse,
  output logic [15:0] batch_len, output logic [4:0] hist_shift,
  output logic status_batch_done, status_err_seen, irq);

  // word indices (byte offset / 4), SPEC 1.1
  localparam logic [9:0] R_CTRL       = 10'h000;   // 0x000
  localparam logic [9:0] R_STATUS     = 10'h001;   // 0x004
  localparam logic [9:0] R_ID         = 10'h002;   // 0x008
  localparam logic [9:0] R_VERSION    = 10'h003;   // 0x00C
  localparam logic [9:0] R_D          = 10'h004;   // 0x010
  localparam logic [9:0] R_ROUNDS     = 10'h005;   // 0x014
  localparam logic [9:0] R_NZDET      = 10'h006;   // 0x018
  localparam logic [9:0] R_BEATS      = 10'h007;   // 0x01C
  localparam logic [9:0] R_BATCH_LEN  = 10'h008;   // 0x020
  localparam logic [9:0] R_HIST_SHIFT = 10'h009;   // 0x024
  localparam logic [9:0] R_CLK_MHZ    = 10'h00A;   // 0x028
  localparam logic [9:0] R_RES_BEATS  = 10'h00B;   // 0x02C
  localparam logic [9:0] R_NEDGE      = 10'h00C;   // 0x030
  localparam logic [9:0] R_SHOTS_IN   = 10'h010;   // 0x040
  localparam logic [9:0] R_SHOTS_DONE = 10'h011;   // 0x044
  localparam logic [9:0] R_LEN_ERRS   = 10'h012;   // 0x048
  localparam logic [9:0] R_OVERFLOWS  = 10'h013;   // 0x04C
  localparam logic [9:0] R_PRED_ONES  = 10'h014;   // 0x050
  localparam logic [9:0] R_EVENTS     = 10'h015;   // 0x054
  localparam logic [9:0] R_CYC_LAST   = 10'h016;   // 0x058
  localparam logic [9:0] R_CYC_MAX    = 10'h017;   // 0x05C
  localparam logic [9:0] R_CYC_SUM_LO = 10'h018;   // 0x060
  localparam logic [9:0] R_CYC_SUM_HI = 10'h019;   // 0x064
  localparam logic [9:0] R_HIST0      = 10'h020;   // 0x080 + 4k, k = 0..15

  // ------------------------------------------------------------ write channel
  logic        aw_got, w_got, do_wr;
  logic [9:0]  wr_word;
  logic [15:0] w_data_q;           // only bits 15:0 are stored anywhere (SPEC 1.2)
  logic        wr_clear, wr_w1c_done, wr_w1c_err;

  assign s_axi_awready = !aw_got && !s_axi_bvalid;
  assign s_axi_wready  = !w_got  && !s_axi_bvalid;
  assign s_axi_bresp   = 2'b00;
  assign do_wr         = aw_got && w_got && !s_axi_bvalid;
  assign wr_clear      = do_wr && (wr_word == R_CTRL) && w_data_q[1] && !busy;
  assign wr_w1c_done   = do_wr && (wr_word == R_STATUS) && w_data_q[1];
  assign wr_w1c_err    = do_wr && (wr_word == R_STATUS) && w_data_q[2];

  always_ff @(posedge aclk) begin
    if (!aresetn) begin
      aw_got            <= 1'b0;
      w_got             <= 1'b0;
      s_axi_bvalid      <= 1'b0;
      wr_word           <= '0;
      w_data_q          <= '0;
      ctrl_enable       <= 1'b0;
      ctrl_irq_en       <= 1'b0;
      clear_pulse       <= 1'b0;
      batch_len         <= 16'd1;
      hist_shift        <= 5'd0;
      status_batch_done <= 1'b0;
      status_err_seen   <= 1'b0;
    end else begin
      clear_pulse <= wr_clear;

      if (s_axi_awvalid && s_axi_awready) begin
        aw_got  <= 1'b1;
        wr_word <= s_axi_awaddr[11:2];
      end
      if (s_axi_wvalid && s_axi_wready) begin
        w_got    <= 1'b1;
        w_data_q <= s_axi_wdata[15:0];
      end
      if (s_axi_bvalid && s_axi_bready) s_axi_bvalid <= 1'b0;

      if (do_wr) begin
        aw_got       <= 1'b0;
        w_got        <= 1'b0;
        s_axi_bvalid <= 1'b1;
        case (wr_word)
          R_CTRL: begin
            ctrl_enable <= w_data_q[0];
            ctrl_irq_en <= w_data_q[2];
          end
          R_BATCH_LEN:  batch_len  <= w_data_q[15:0];
          R_HIST_SHIFT: hist_shift <= w_data_q[4:0];
          default: ;
        endcase
      end

      if (batch_done_set)                  status_batch_done <= 1'b1;
      else if (wr_clear || wr_w1c_done)    status_batch_done <= 1'b0;
      if (err_seen_set)                    status_err_seen   <= 1'b1;
      else if (wr_clear || wr_w1c_err)     status_err_seen   <= 1'b0;
    end
  end

  assign irq = ctrl_irq_en & status_batch_done;

  // ------------------------------------------------------------ read channel
  logic [9:0]  rd_word;
  logic [31:0] reg_rdata;

  assign s_axi_arready = !s_axi_rvalid;
  assign s_axi_rresp   = 2'b00;
  assign rd_word       = s_axi_araddr[11:2];

  always_comb begin
    case (rd_word)
      R_CTRL:       reg_rdata = {29'h0, ctrl_irq_en, 1'b0, ctrl_enable};
      R_STATUS:     reg_rdata = {29'h0, status_err_seen, status_batch_done, busy};
      R_ID:         reg_rdata = ID_VALUE;
      R_VERSION:    reg_rdata = VERSION_VALUE;
      R_D:          reg_rdata = 32'(D);
      R_ROUNDS:     reg_rdata = 32'(ROUNDS);
      R_NZDET:      reg_rdata = 32'(NZDET);
      R_BEATS:      reg_rdata = 32'(BEATS);
      R_BATCH_LEN:  reg_rdata = {16'h0, batch_len};
      R_HIST_SHIFT: reg_rdata = {27'h0, hist_shift};
      R_CLK_MHZ:    reg_rdata = 32'(CLK_MHZ);
      R_RES_BEATS:  reg_rdata = 32'(RES_BEATS);
      R_NEDGE:      reg_rdata = 32'(NEDGE);
      R_SHOTS_IN:   reg_rdata = stats.shots_in;
      R_SHOTS_DONE: reg_rdata = stats.shots_done;
      R_LEN_ERRS:   reg_rdata = stats.len_errs;
      R_OVERFLOWS:  reg_rdata = stats.overflows;
      R_PRED_ONES:  reg_rdata = stats.pred_ones;
      R_EVENTS:     reg_rdata = stats.events_total;
      R_CYC_LAST:   reg_rdata = stats.cycles_last;
      R_CYC_MAX:    reg_rdata = stats.cycles_max;
      R_CYC_SUM_LO: reg_rdata = stats.cycles_sum[31:0];
      R_CYC_SUM_HI: reg_rdata = stats.cycles_sum[63:32];
      default:      reg_rdata = (rd_word[9:4] == R_HIST0[9:4]) ? stats.hist[rd_word[3:0]] : 32'h0;
    endcase
  end

  always_ff @(posedge aclk) begin
    if (!aresetn) begin
      s_axi_rvalid <= 1'b0;
      s_axi_rdata  <= '0;
    end else begin
      if (s_axi_arvalid && s_axi_arready) begin
        s_axi_rvalid <= 1'b1;
        s_axi_rdata  <= reg_rdata;
      end else if (s_axi_rvalid && s_axi_rready) begin
        s_axi_rvalid <= 1'b0;
      end
    end
  end
endmodule
