`include "tb_common.svh"
// Stimulus uses non-blocking assignments so the DUT samples the values set on the previous edge.
/* verilator lint_off INITIALDLY */
module tb_qec_stats;
  import qec_pkg::*;
  logic clk = 0; always #5 clk = ~clk;
  logic rst_n = 0, clear = 0, in_tlast_hs = 0, last_hs = 0, hdr_pred = 0, hdr_len_err = 0, hdr_ovf = 0;
  logic [15:0] hdr_events = 0; logic [31:0] hdr_cycles = 0; logic [4:0] hist_shift = 0;
  qec_stats_t stats;
  qec_stats dut (.*);
  // One result sent: the handshake of its last beat, carrying that result's header fields.
  task automatic res(input logic p, l, o, input logic [15:0] ev, input logic [31:0] cy);
    @(posedge clk); last_hs <= 1; hdr_pred <= p; hdr_len_err <= l; hdr_ovf <= o; hdr_events <= ev; hdr_cycles <= cy;
    @(posedge clk); last_hs <= 0;
  endtask
  initial begin
    repeat (3) @(posedge clk); rst_n = 1;
    hist_shift = 5'd2;
    repeat (4) begin @(posedge clk) in_tlast_hs <= 1; @(posedge clk) in_tlast_hs <= 0; end
    res(1, 0, 0, 16'd2, 32'd3); res(0, 1, 0, 16'd1, 32'd17); res(1, 0, 1, 16'd0, 32'd40);
    @(posedge clk);
    `CHECK_EQ(stats.shots_in, 32'd4, "SHOTS_IN")        `CHECK_EQ(stats.shots_done, 32'd3, "SHOTS_DONE")
    `CHECK_EQ(stats.len_errs, 32'd1, "LEN_ERRS")        `CHECK_EQ(stats.overflows, 32'd1, "OVERFLOWS")
    `CHECK_EQ(stats.pred_ones, 32'd2, "PRED_ONES")      `CHECK_EQ(stats.events_total, 32'd3, "EVENTS_TOTAL")
    `CHECK_EQ(stats.cycles_last, 32'd40, "CYCLES_LAST") `CHECK_EQ(stats.cycles_max, 32'd40, "CYCLES_MAX")
    `CHECK_EQ(stats.cycles_sum, 64'd60, "CYCLES_SUM")
    `CHECK_EQ(stats.hist[0], 32'd1, "bin 0 (3>>2)") `CHECK_EQ(stats.hist[4], 32'd1, "bin 4 (17>>2)")
    `CHECK_EQ(stats.hist[10], 32'd1, "bin 10 (40>>2)")
    for (int k = 0; k < 16; k++) if (k != 0 && k != 4 && k != 10) `CHECK_EQ(stats.hist[k], 32'd0, "other bins 0")
    @(posedge clk) clear <= 1; @(posedge clk) clear <= 0; @(posedge clk);
    `CHECK_EQ(stats, qec_stats_t'(0), "CLEAR zeroes every counter")
    hist_shift = 5'd0;
    res(0, 0, 0, 16'd0, 32'd15); res(0, 0, 0, 16'd0, 32'd14); res(0, 0, 0, 16'd0, 32'hFFFF_FFFF);
    @(posedge clk);
    `CHECK_EQ(stats.hist[15], 32'd2, "bin 15 holds 15 and 0xFFFFFFFF") `CHECK_EQ(stats.hist[14], 32'd1, "bin 14")
    `CHECK_EQ(stats.cycles_max, 32'hFFFF_FFFF, "CYCLES_MAX")
    `CHECK_EQ(stats.cycles_sum, 64'h0000_0001_0000_001C, "CYCLES_SUM 15+14+0xFFFFFFFF")
    `TB_PASS("tb_qec_stats")
  end
endmodule
