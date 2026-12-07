`include "tb_common.svh"
module tb_qec_edge;
  import qec_pkg::*;
  logic clk = 0; always #5 clk = ~clk;
  logic rst_n = 0, load = 0, grow = 0, peel = 0;
  logic u_odd = 0, v_odd = 0, u_child = 0, v_child = 0, u_st_odd = 0, v_st_odd = 0;
  logic [IDW-1:0] u_cid = 1, v_cid = 2;
  logic full_in, corr_in, full_bd, corr_bd;
  qec_edge #(.BND(1'b0)) e_in (.full(full_in), .corr(corr_in), .*);
  qec_edge #(.BND(1'b1)) e_bd (.v_odd(1'b0), .v_cid('0), .v_child(1'b0), .v_st_odd(1'b0),
                               .full(full_bd), .corr(corr_bd), .clk, .rst_n, .load, .grow, .peel,
                               .u_odd, .u_cid, .u_child, .u_st_odd);
  // One-cycle pulse on a control input. Inputs change on the falling edge, so the DUT samples them at the
  // rising edge between, and each check after a pulse reads the registers after that rising edge.
  // (A task with a ref argument does not elaborate in Verilator 5.020.)
  `define TICK(S) begin @(negedge clk) S = 1'b1; @(negedge clk) S = 1'b0; end
  initial begin
    repeat (3) @(posedge clk); rst_n = 1; `TICK(load)
    `CHECK_EQ(full_in, 1'b0, "load clears") `CHECK_EQ(corr_in, 1'b0, "load clears corr")
    u_odd = 1; v_odd = 0; `TICK(grow) `CHECK_EQ(full_in, 1'b0, "one odd end: 1 half edge")
    `CHECK_EQ(full_bd, 1'b0, "boundary edge: 1 half edge")
    `TICK(grow) `CHECK_EQ(full_in, 1'b1, "second step: full") `CHECK_EQ(full_bd, 1'b1, "boundary full")
    `TICK(grow) `CHECK_EQ(full_in, 1'b1, "saturates at 2")
    `TICK(load) u_odd = 1; v_odd = 1; `TICK(grow) `CHECK_EQ(full_in, 1'b1, "both odd: full in one step")
    `TICK(load) u_odd = 1; v_odd = 0; `TICK(grow) v_odd = 1; `TICK(grow)
    `CHECK_EQ(full_in, 1'b1, "1 half edge, then both odd: saturates at 2")
    `TICK(load) u_odd = 1; v_odd = 1; u_cid = 3; v_cid = 3; `TICK(grow) `TICK(grow)
    `CHECK_EQ(full_in, 1'b0, "same cluster: no growth")
    `TICK(load) u_odd = 0; v_odd = 0; u_cid = 1; v_cid = 2; `TICK(grow) `TICK(grow)
    `CHECK_EQ(full_in, 1'b0, "no odd end: no growth")
    `TICK(load) u_odd = 1; u_cid = 0; `TICK(grow) `TICK(grow)
    `CHECK_EQ(full_bd, 1'b0, "boundary edge of a vertex already on the boundary: no growth")
    // peel (S4-e)
    `TICK(load) u_odd = 1; v_odd = 1; u_cid = 1; v_cid = 2; `TICK(grow)
    u_child = 1; u_st_odd = 1; `TICK(peel) `CHECK_EQ(corr_in, 1'b1, "full tree edge, child st_odd 1")
    u_st_odd = 0; `TICK(peel) `CHECK_EQ(corr_in, 1'b0, "child st_odd 0")
    u_child = 0; v_child = 1; v_st_odd = 1; `TICK(peel) `CHECK_EQ(corr_in, 1'b1, "v side child")
    v_child = 0; `TICK(peel) `CHECK_EQ(corr_in, 1'b0, "not a tree edge")
    `TICK(load) u_child = 1; u_st_odd = 1; `TICK(peel) `CHECK_EQ(corr_in, 1'b0, "not full: never corrected")
    `TICK(load) u_odd = 1; v_odd = 1; u_cid = 1; v_cid = 2; `TICK(grow) `TICK(peel)
    `CHECK_EQ(corr_in, 1'b1, "full tree edge again")
    `TICK(load) `CHECK_EQ(corr_in, 1'b0, "load clears a set corr") `CHECK_EQ(full_in, 1'b0, "load clears a full edge")
    `TB_PASS("tb_qec_edge")
  end
endmodule
