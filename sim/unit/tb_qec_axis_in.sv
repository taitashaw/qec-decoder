`include "tb_common.svh"
// Timing discipline: the simulator (Verilator 5.020) can let the DUT's flops sample a testbench write made in
// the same time step as the rising edge, and resumes a process waiting on a rising edge after the DUT's
// nonblocking updates. So this bench drives inputs and reads outputs only at falling edges (plus #1 to
// settle). A read at a falling edge gives the state after the previous rising edge, and TREADY there is the
// value the next rising edge samples.
module tb_qec_axis_in;
  import qec_pkg::*;
  logic clk = 0; always #5 clk = ~clk;
  logic rst_n = 0, clear = 0, enable = 0, s_axis_tlast = 0, s_axis_tvalid = 0, shot_ready = 0;
  logic [63:0] s_axis_tdata = 0, cyc_now = 0;
  logic s_axis_tready, shot_valid, shot_len_err, in_tlast_hs, busy;
  logic [NZDET-1:0] shot_syn; logic [15:0] shot_events; logic [63:0] shot_stamp, stamp_at_tlast;
  int hs_count = 0, tlast_pulses = 0;
  qec_axis_in dut (.*);
  always @(posedge clk) begin
    cyc_now <= cyc_now + 1;
    if (s_axis_tvalid && s_axis_tready) begin hs_count++; if (s_axis_tlast) stamp_at_tlast = cyc_now; end
    if (in_tlast_hs) tlast_pulses++;
  end
  task automatic beat(input logic [63:0] d, input logic l);   // holds TVALID until accepted
    s_axis_tdata = d; s_axis_tlast = l; s_axis_tvalid = 1; #1;
    while (!s_axis_tready) begin @(negedge clk); #1; end
    @(negedge clk);                                            // past the handshake edge
    s_axis_tvalid = 0;
  endtask
  task automatic take();
    while (!shot_valid) @(negedge clk);
    @(negedge clk) shot_ready = 1; @(negedge clk) shot_ready = 0;
  endtask
  initial begin #100000 $display("FAIL tb_qec_axis_in: timeout"); $fatal(1); end
  initial begin
    repeat (3) @(negedge clk); rst_n = 1; #1;
    `CHECK_EQ(s_axis_tready, 1'b0, "tready 0 on first edge after reset")
    s_axis_tvalid = 1; repeat (5) begin @(negedge clk); `CHECK_EQ(s_axis_tready, 1'b0, "tready 0 while ENABLE = 0") end
    s_axis_tvalid = 0; enable = 1;
    // good two-beat shot: zd 0, 63, 64, 71 set; bits 72..127 must be dropped
    beat(64'h8000_0000_0000_0001, 0); beat(64'hFFFF_FFFF_FFFF_FF81, 1);
    @(negedge clk);
    `CHECK_EQ(shot_valid, 1'b1, "shot_valid") `CHECK_EQ(shot_len_err, 1'b0, "len ok")
    `CHECK_EQ(shot_syn, 72'h81_8000_0000_0000_0001, "syn bits 0 63 64 71") `CHECK_EQ(shot_events, 16'd4, "NUM_EVENTS")
    `CHECK_EQ(shot_stamp, stamp_at_tlast, "stamp = cyc_now at TLAST") `CHECK_EQ(tlast_pulses, 1, "in_tlast_hs once")
    s_axis_tvalid = 1; s_axis_tdata = 64'h1; s_axis_tlast = 1;
    repeat (4) begin @(negedge clk); `CHECK_EQ(s_axis_tready, 1'b0, "tready 0 while shot held") end
    s_axis_tvalid = 0; `CHECK_EQ(busy, 1'b1, "busy while held");
    take(); @(negedge clk); `CHECK_EQ(shot_valid, 1'b0, "shot taken") `CHECK_EQ(busy, 1'b0, "idle")
    // short packet
    beat(64'h0000_0000_0000_FFFF, 1); @(negedge clk);
    `CHECK_EQ(shot_len_err, 1'b1, "short: LEN_ERR") `CHECK_EQ(shot_events, 16'd0, "short: events 0")
    `CHECK_EQ(shot_syn, 72'h0, "short: syn 0") take();
    // long packet, three beats, all accepted
    hs_count = 0; beat(64'h1, 0); beat(64'h2, 0); beat(64'h4, 1); @(negedge clk);
    `CHECK_EQ(hs_count, 3, "long: 3 beats accepted") `CHECK_EQ(shot_len_err, 1'b1, "long: LEN_ERR")
    `CHECK_EQ(shot_syn, 72'h0, "long: syn 0") take();
    // ENABLE dropped mid-shot: the shot still completes, then input stops
    beat(64'h2, 0); enable = 0; beat(64'h0, 1); @(negedge clk);
    `CHECK_EQ(shot_valid, 1'b1, "mid-shot ENABLE drop finishes shot") `CHECK_EQ(shot_events, 16'd1, "events 1")
    take(); s_axis_tvalid = 1;
    repeat (3) begin @(negedge clk); `CHECK_EQ(s_axis_tready, 1'b0, "stopped at shot boundary") end
    `CHECK_EQ(tlast_pulses, 4, "4 TLAST handshakes")
    // CLEAR pulse while a shot is part way in (SPEC 1.1: ignored while BUSY = 1): framing is left alone,
    // so beat 0 stays and the next beat with TLAST completes a good shot
    s_axis_tvalid = 0; enable = 1;
    beat(64'h1, 0); `CHECK_EQ(busy, 1'b1, "busy mid-packet") clear = 1; @(negedge clk); clear = 0;
    beat(64'h2, 1); @(negedge clk);
    `CHECK_EQ(shot_len_err, 1'b0, "mid-packet CLEAR: len ok") `CHECK_EQ(shot_syn, 72'h02_0000_0000_0000_0001, "mid-packet CLEAR: syn")
    `CHECK_EQ(shot_events, 16'd2, "mid-packet CLEAR: events 2") take();
    // CLEAR pulse on the edge an idle beat is accepted: that beat is beat 0, the next beat completes a good shot
    @(negedge clk); `CHECK_EQ(busy, 1'b0, "idle before CLEAR edge")
    clear = 1; beat(64'h10, 0); clear = 0; `CHECK_EQ(busy, 1'b1, "busy after beat on CLEAR edge")
    beat(64'h20, 1); @(negedge clk);
    `CHECK_EQ(shot_len_err, 1'b0, "beat on idle CLEAR edge: len ok") `CHECK_EQ(shot_syn, 72'h20_0000_0000_0000_0010, "beat on idle CLEAR edge: syn")
    `CHECK_EQ(shot_events, 16'd2, "beat on idle CLEAR edge: events 2") take();
    // very long packet, 6 beats: the beat counter saturates (a 2-bit counter that wrapped would see TLAST on beat 1)
    hs_count = 0; repeat (5) beat(64'h1, 0); beat(64'h1, 1); @(negedge clk);
    `CHECK_EQ(hs_count, 6, "6 beats accepted") `CHECK_EQ(shot_len_err, 1'b1, "6 beats: LEN_ERR")
    `CHECK_EQ(shot_events, 16'd0, "6 beats: events 0") take();
    // reset with ENABLE = 1 and TVALID = 1: no handshake during reset or on the first edge after reset
    s_axis_tvalid = 1; rst_n = 0; #1;
    `CHECK_EQ(s_axis_tready, 1'b0, "tready 0 as soon as reset is low")
    repeat (2) @(negedge clk); `CHECK_EQ(s_axis_tready, 1'b0, "tready 0 during reset")
    hs_count = 0; rst_n = 1; #1;
    `CHECK_EQ(s_axis_tready, 1'b0, "tready 0 at first edge after reset")
    @(negedge clk); #1;
    `CHECK_EQ(hs_count, 0, "no handshake on first edge after reset")
    `CHECK_EQ(s_axis_tready, 1'b1, "tready 1 from second edge after reset")
    @(negedge clk); `CHECK_EQ(hs_count, 1, "handshake on second edge after reset")
    `TB_PASS("tb_qec_axis_in")
  end
endmodule
