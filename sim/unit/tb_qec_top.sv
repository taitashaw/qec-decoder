`include "tb_common.svh"
module tb_qec_top;
  import qec_pkg::*;
  logic aclk = 0; always #5 aclk = ~aclk;
  logic aresetn = 0;
  logic [11:0] s_axi_awaddr = 0, s_axi_araddr = 0; logic [2:0] s_axi_awprot = 0, s_axi_arprot = 0;
  logic s_axi_awvalid = 0, s_axi_wvalid = 0, s_axi_bready = 0, s_axi_arvalid = 0, s_axi_rready = 0;
  logic [31:0] s_axi_wdata = 0; logic [3:0] s_axi_wstrb = 4'hF;
  logic s_axi_awready, s_axi_wready, s_axi_bvalid, s_axi_arready, s_axi_rvalid;
  logic [1:0] s_axi_bresp, s_axi_rresp; logic [31:0] s_axi_rdata;
  logic [63:0] s_axis_tdata = 0; logic [7:0] s_axis_tkeep = 8'hFF; logic s_axis_tlast = 0, s_axis_tvalid = 0;
  logic s_axis_tready; logic [63:0] m_axis_tdata; logic [7:0] m_axis_tkeep;
  logic m_axis_tlast, m_axis_tvalid, m_axis_tready = 1, irq;
  qec_top dut (.*);
  `include "tb_axil_tasks.svh"
  logic [31:0] r; logic [63:0] hdr [0:15]; logic [63:0] edg [0:15]; logic lst [0:15];
  logic [31:0] cyc_sum = 0, cyc_max = 0;
  logic [63:0] zeros [];                    // one empty shot: BEATS all-zero beats (12 at d = 11, r = 11)
  // Stream drivers: inputs change only at a falling edge, and a handshake is seen 1 time unit later, so
  // it happens at the next rising edge (same scheme as tb_axil_tasks.svh; Verilator 5.020 runs a task's
  // '<=' as '=', rtl/NOTES.md).
  task automatic send_shot(input logic [63:0] beats [], input int n);   // TLAST on beat n-1
    for (int w = 0; w < n; w++) begin
      @(negedge aclk); s_axis_tdata = beats[w]; s_axis_tlast = (w == n - 1); s_axis_tvalid = 1; #1;
      while (!s_axis_tready) begin @(negedge aclk); #1; end
      @(posedge aclk);
    end
    @(negedge aclk); s_axis_tvalid = 0; s_axis_tlast = 0;
  endtask
  task automatic get_result(output logic [63:0] h, output logic [63:0] e0, output logic last);
    for (int b = 0; b < RES_BEATS; b++) begin
      @(negedge aclk); #1;
      while (!(m_axis_tvalid && m_axis_tready)) begin @(negedge aclk); #1; end
      begin `CHECK_EQ(m_axis_tkeep, 8'hFF, "TKEEP") end
      if (b == 0) h = m_axis_tdata;
      else if (b == 1) e0 = m_axis_tdata;
      else begin `CHECK_EQ(m_axis_tdata, 64'h0, "edge beats after the first are 0 in every shot here") end
      if (b < RES_BEATS - 1) begin `CHECK_EQ(m_axis_tlast, 1'b0, "TLAST only on the last beat") end
      else last = m_axis_tlast;
      @(posedge aclk);
    end
  endtask
  initial begin
    repeat (4) @(posedge aclk); aresetn = 1; @(posedge aclk);
    `CHECK_EQ(s_axis_tready, 1'b0, "tready 0 first edge after reset") `CHECK_EQ(m_axis_tvalid, 1'b0, "tvalid 0")
    axil_read(12'h008, r); `CHECK_EQ(r, 32'h5145_4344, "ID")
    axil_write(12'h020, 32'd4); axil_write(12'h024, 32'd0); axil_write(12'h000, 32'h1);
    // 1. empty shot alone: CYCLES = 9 exactly
    zeros = new[BEATS]; foreach (zeros[i]) zeros[i] = 64'h0;
    send_shot(zeros, BEATS); get_result(hdr[0], edg[0], lst[0]);
    `CHECK_EQ(hdr[0], 64'h0000_0009_0000_0000, "empty: CYCLES 9, SEQ 0, events 0, pred 0")
    `CHECK_EQ(edg[0], 64'h0, "empty: no edges") `CHECK_EQ(lst[0], 1'b0, "1 of 4")
    if (D == 3 && ROUNDS == 1) begin
      axil_read(12'h004, r); `CHECK_EQ(r[2:1], 2'b00, "BATCH_DONE stays 0 after a result without TLAST")
      // 2. back to back: t01, t02, then a 2-beat length error; results in order
      fork
        begin send_shot('{64'h6}, 1); send_shot('{64'h8}, 1); send_shot('{64'h1, 64'h1}, 2); end
        begin get_result(hdr[1], edg[1], lst[1]); get_result(hdr[2], edg[2], lst[2]);
              get_result(hdr[3], edg[3], lst[3]); end
      join
      `CHECK_EQ(hdr[1][31:0], 32'h0100_0200, "t01: SEQ 1, events 2, pred 0") `CHECK_EQ(edg[1], 64'h10, "t01 edge 4")
      `CHECK_EQ(hdr[2][31:0], 32'h0200_0101, "t02: SEQ 2, events 1, pred 1") `CHECK_EQ(edg[2], 64'h04, "t02 edge 2")
      `CHECK_EQ(hdr[3][31:0], 32'h0300_0002, "len err: SEQ 3, LEN_ERR")    `CHECK_EQ(edg[3], 64'h0, "len err no edges")
      `CHECK_EQ(lst[3], 1'b1, "4th result ends the batch")
      // 3. counters (SPEC 1.4), read with ENABLE = 0 and BUSY = 0
      axil_write(12'h000, 32'h0); do axil_read(12'h004, r); while (r[0]);
      `CHECK_EQ(r, 32'h6, "STATUS: BATCH_DONE, ERR_SEEN (the LEN_ERR result, SPEC 1.1), not busy")
      axil_read(12'h040, r); `CHECK_EQ(r, 32'd4, "SHOTS_IN")   axil_read(12'h044, r); `CHECK_EQ(r, 32'd4, "SHOTS_DONE")
      axil_read(12'h048, r); `CHECK_EQ(r, 32'd1, "LEN_ERRS")   axil_read(12'h04C, r); `CHECK_EQ(r, 32'd0, "OVERFLOWS")
      axil_read(12'h050, r); `CHECK_EQ(r, 32'd1, "PRED_ONES")  axil_read(12'h054, r); `CHECK_EQ(r, 32'd3, "EVENTS_TOTAL")
      for (int k = 0; k < 4; k++) begin cyc_sum += hdr[k][63:32]; if (hdr[k][63:32] > cyc_max) cyc_max = hdr[k][63:32]; end
      axil_read(12'h058, r); `CHECK_EQ(r, hdr[3][63:32], "CYCLES_LAST") axil_read(12'h05C, r); `CHECK_EQ(r, cyc_max, "CYCLES_MAX")
      axil_read(12'h060, r); `CHECK_EQ(r, cyc_sum, "CYCLES_SUM_LO") axil_read(12'h064, r); `CHECK_EQ(r, 32'd0, "CYCLES_SUM_HI")
      r = 0; for (int k = 0; k < 16; k++) begin logic [31:0] h; axil_read(12'h080 + 12'(4*k), h); r += h; end
      `CHECK_EQ(r, 32'd4, "HIST sums to SHOTS_DONE")
      // 4. CLEAR, then SEQ restarts at 0
      // SPEC 1.2: CLEAR only while ENABLE = 0 and with bit 0 = 0 in the same write
      axil_write(12'h000, 32'h0); axil_write(12'h000, 32'h2); axil_read(12'h044, r); `CHECK_EQ(r, 32'd0, "CLEAR zeroes SHOTS_DONE")
      axil_read(12'h004, r); `CHECK_EQ(r, 32'h0, "CLEAR clears STATUS") axil_write(12'h000, 32'h1);
      send_shot('{64'h6}, 1); get_result(hdr[4], edg[4], lst[4]); `CHECK_EQ(hdr[4][31:24], 8'd0, "SEQ restarts")
      // 5. back-pressure: 20 cycles of m_axis_tready = 0 fill the 3-stage pipe, nothing is lost or reordered
      @(negedge aclk); m_axis_tready = 0;
      fork begin send_shot('{64'h6}, 1); send_shot('{64'h8}, 1); send_shot('{64'h2}, 1); end join_none
      repeat (20) @(posedge aclk); `CHECK_EQ(s_axis_tready, 1'b0, "input stalls when pipe is full")
      @(negedge aclk); m_axis_tready = 1;
      get_result(hdr[5], edg[5], lst[5]); get_result(hdr[6], edg[6], lst[6]); get_result(hdr[7], edg[7], lst[7]);
      `CHECK_EQ(edg[5], 64'h10, "stall: t01") `CHECK_EQ(edg[6], 64'h04, "stall: t02") `CHECK_EQ(edg[7], 64'h01, "stall: t04 edge 0")
      `CHECK_EQ({hdr[5][31:24], hdr[6][31:24], hdr[7][31:24]}, {8'd1, 8'd2, 8'd3}, "stall: SEQ in order")
      `CHECK_EQ(hdr[5][23:0], 24'h000200, "stall: t01 events 2, pred 0") `CHECK_EQ(hdr[6][23:0], 24'h000101, "stall: t02 events 1, pred 1")
      `CHECK_EQ(hdr[7][23:0], 24'h000101, "stall: t04 events 1, pred 1")
      // 6. irq: BATCH_DONE is cleared first, so irq rises only from this shot's TLAST result
      axil_write(12'h000, 32'h0); axil_write(12'h004, 32'h2); axil_write(12'h020, 32'd1); axil_write(12'h000, 32'h5);
      `CHECK_EQ(irq, 1'b0, "irq 0 with IRQ_EN set and BATCH_DONE clear")
      send_shot('{64'h0}, 1); get_result(hdr[8], edg[8], lst[8]); @(posedge aclk);
      `CHECK_EQ(irq, 1'b1, "irq after a TLAST result with IRQ_EN") axil_write(12'h004, 32'h2); @(posedge aclk);
      `CHECK_EQ(irq, 1'b0, "irq cleared by W1C")
    end
    `TB_PASS("tb_qec_top")
  end
endmodule
