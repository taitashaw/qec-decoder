`include "tb_common.svh"
module tb_qec_axis_out;
  import qec_pkg::*;
  logic clk = 0; always #5 clk = ~clk;
  logic rst_n = 0, clear = 0, res_valid = 0, res_obs0 = 0, res_overflow = 0, res_len_err = 0, m_axis_tready = 1;
  logic [15:0] res_events = 0, batch_len = 1; logic [63:0] res_stamp = 0, cyc_now = 64'd1000;
  logic [NEDGE-1:0] res_edges = '0; logic [31:0] shots_done = 0;
  logic res_ready, m_axis_tlast, m_axis_tvalid, hdr_hs, hdr_pred, hdr_len_err, hdr_ovf, last_hs, err_hs, busy;
  logic [63:0] m_axis_tdata; logic [7:0] m_axis_tkeep; logic [15:0] hdr_events; logic [31:0] hdr_cycles;
  logic [63:0] got [0:RES_BEATS-1]; logic got_last [0:RES_BEATS-1]; logic [63:0] cyc_first;
  // per beat: the strobes seen at that beat's handshake; at the last beat: the held header fields
  logic got_hdr_hs [0:RES_BEATS-1]; logic got_last_hs [0:RES_BEATS-1]; logic got_err_hs [0:RES_BEATS-1];
  logic l_pred, l_len, l_ovf; logic [15:0] l_events; logic [31:0] l_cycles;
  qec_axis_out dut (.*);
  // SHOTS_DONE counts results sent: the handshake of the last beat (SPEC 1.1, 2.4 eR)
  always @(posedge clk) begin cyc_now <= cyc_now + 1; if (last_hs) shots_done <= shots_done + 1; end
  // Every input is driven, and every handshake checked and beat sampled, at the falling edge. There each
  // value is the one the next rising edge samples, whatever order the simulator runs processes at that edge
  // (Verilator 5.020 lets a process woken by the rising edge drive inputs the same edge then samples).
  task automatic send(input logic o, v, l, input logic [15:0] ev, input logic [63:0] st, input logic [NEDGE-1:0] c);
    @(negedge clk); res_valid = 1; res_obs0 = o; res_overflow = v; res_len_err = l;
    res_events = ev; res_stamp = st; res_edges = c;
    while (!res_ready) @(negedge clk);
    @(negedge clk); res_valid = 0;                      // the rising edge just passed was the res handshake
  endtask
  task automatic recv();                                // call at a falling edge; returns at the one after the last handshake
    for (int b = 0; b < RES_BEATS; b++) begin
      while (!(m_axis_tvalid && m_axis_tready)) @(negedge clk);
      got[b] = m_axis_tdata; got_last[b] = m_axis_tlast;
      got_hdr_hs[b] = hdr_hs; got_last_hs[b] = last_hs; got_err_hs[b] = err_hs;
      if (b == RES_BEATS - 1) begin
        l_pred = hdr_pred; l_len = hdr_len_err; l_ovf = hdr_ovf; l_events = hdr_events; l_cycles = hdr_cycles;
      end
      `CHECK_EQ(m_axis_tkeep, 8'hFF, "TKEEP")
      @(negedge clk);                                   // the rising edge just passed was this beat's handshake
    end
  endtask
  initial begin #100000 $display("FAIL tb_qec_axis_out: timeout"); $fatal(1); end
  initial begin
    repeat (3) @(negedge clk); rst_n = 1;
    if (D == 3) begin                                   // RES_BEATS = 2
      batch_len = 16'd2;
      fork send(1, 0, 0, 16'd2, 64'd0, NEDGE'(9'h010)); recv(); join
      `CHECK_EQ(got[0][31:0], 32'h0000_0201, "A header: pred 1, events 2, seq 0")
      `CHECK_EQ(got[1], 64'h10, "A edges: edge 4") `CHECK_EQ(got_last[1], 1'b0, "A not last of batch")
      `CHECK_EQ(got_hdr_hs[0], 1'b1, "A hdr_hs at the header beat") `CHECK_EQ(got_hdr_hs[1], 1'b0, "A hdr_hs header only")
      `CHECK_EQ(got_last_hs[0], 1'b0, "A last_hs not at the header") `CHECK_EQ(got_last_hs[1], 1'b1, "A last_hs at the last beat")
      `CHECK_EQ(got_err_hs[1], 1'b0, "A no err_hs")
      `CHECK_EQ(l_pred, 1'b1, "A hdr_pred held to the last beat") `CHECK_EQ(l_events, 16'd2, "A hdr_events held")
      fork send(1, 0, 1, 16'd5, 64'd0, NEDGE'(9'h1FF)); recv(); join
      `CHECK_EQ(got[0][31:0], 32'h0100_0002, "B header: LEN_ERR forces pred 0 events 0, seq 1")
      `CHECK_EQ(got[1], 64'h0, "B edges forced 0") `CHECK_EQ(got_last[1], 1'b1, "B ends batch of 2")
      `CHECK_EQ(got_err_hs[0], 1'b0, "B err_hs not at the header handshake")
      `CHECK_EQ(got_err_hs[1], 1'b1, "B err_hs at the last-beat handshake")
      `CHECK_EQ(l_len, 1'b1, "B hdr_len_err") `CHECK_EQ(l_pred, 1'b0, "B hdr_pred forced 0")
      `CHECK_EQ(l_events, 16'd0, "B hdr_events forced 0") `CHECK_EQ(l_ovf, 1'b0, "B hdr_ovf")
      fork send(1, 1, 0, 16'd3, 64'd0, NEDGE'(9'h1FF)); recv(); join
      `CHECK_EQ(got[0][31:0], 32'h0200_0304, "C header: OVERFLOW keeps events, pred 0, seq 2")
      `CHECK_EQ(got[1], 64'h0, "C edges forced 0") `CHECK_EQ(got_last[1], 1'b0, "C first of new batch")
      `CHECK_EQ(got_err_hs[0], 1'b0, "C err_hs not at the header handshake")
      `CHECK_EQ(got_err_hs[1], 1'b1, "C err_hs at the last-beat handshake")
      `CHECK_EQ(l_ovf, 1'b1, "C hdr_ovf") `CHECK_EQ(l_events, 16'd3, "C hdr_events kept")
      // CYCLES: stamp chosen so the difference is known; back-pressure must not change it
      m_axis_tready = 0;
      fork send(0, 0, 0, 16'd0, cyc_now, NEDGE'(9'h0)); begin do @(negedge clk); while (!m_axis_tvalid); cyc_first = cyc_now; end join
      `CHECK_EQ(res_ready, 1'b0, "res_ready 0 while a result is held") `CHECK_EQ(busy, 1'b1, "busy while held")
      repeat (2) @(negedge clk); m_axis_tready = 1; recv();
      `CHECK_EQ(got[0][63:32], 32'(cyc_first - res_stamp), "CYCLES taken at first TVALID, held under stall")
      `CHECK_EQ(l_cycles, got[0][63:32], "hdr_cycles equals the header CYCLES")
      `CHECK_EQ(got[0][31:24], 8'd3, "D seq 3")
      `CHECK_EQ(got_last[1], 1'b1, "D ends batch")
      @(negedge clk) clear = 1; @(negedge clk) clear = 0;
      `CHECK_EQ(busy, 1'b0, "not busy after the last beat")
      fork send(0, 0, 0, 16'd0, 64'd0, NEDGE'(9'h0)); recv(); join `CHECK_EQ(got_last[1], 1'b0, "clear restarts batch")
      // the batch counter is now 1 of 2: a clear here must return it to 0
      @(negedge clk) clear = 1; @(negedge clk) clear = 0;
      fork send(0, 0, 0, 16'd0, cyc_now - 64'h2_0000_0000, NEDGE'(9'h0)); recv(); join
      `CHECK_EQ(got[0][63:32], 32'hFFFF_FFFF, "CYCLES saturates")
      `CHECK_EQ(got_last[1], 1'b0, "clear mid-batch returns the batch counter to 0")
    end
    if (D == 11) begin                                  // NEDGE = 121, RES_BEATS = 3
      batch_len = 16'd0;                                // 0 acts as 1
      fork send(0, 0, 0, 16'd2, 64'd0, NEDGE'((121'(1) << 120) | 121'(1))); recv(); join
      `CHECK_EQ(got[1], 64'h0000_0000_0000_0001, "edge 0 in beat 1 bit 0")
      `CHECK_EQ(got[RES_BEATS-1], 64'h0100_0000_0000_0000, "edge 120 in beat 2 bit 56")
      `CHECK_EQ(got_last[RES_BEATS-1], 1'b1, "BATCH_LEN 0 acts as 1") `CHECK_EQ(got_last[1], 1'b0, "TLAST only on last beat")
      `CHECK_EQ(got_last_hs[1], 1'b0, "last_hs not on a middle beat") `CHECK_EQ(got_last_hs[RES_BEATS-1], 1'b1, "last_hs on beat 2")
    end
    `TB_PASS("tb_qec_axis_out")
  end
endmodule
