`include "tb_common.svh"
module tb_qec_pe;
  import qec_pkg::*;
  logic clk = 0; always #5 clk = ~clk;
  logic rst_n = 0, load = 0, merge = 0, m_in = 0;
  logic [3:0] nb_full = 0, nb_odd = 0, nb_child = 0, nb_st_odd = 0;
  logic [3:0][IDW-1:0] nb_cid = '{default: 3'd7};
  logic [IDW-1:0] cid; logic [PKW-1:0] parent; logic [3:0] par_onehot; logic odd, st_odd, busy;
  qec_pe #(.ID(2)) dut (.*);
  // Inputs change 1 time unit after a rising edge, so the DUT samples them at the next edge. Verilator 5.020
  // runs a nonblocking assignment in an initial block as a blocking one (INITIALDLY), which would race the edge.
  task automatic do_load(input logic m); @(posedge clk); #1 begin load = 1; m_in = m; merge = 0; end
    @(posedge clk); #1 begin load = 0; merge = 1; end endtask
  initial begin
    repeat (3) @(posedge clk); rst_n = 1;
    do_load(1);
    `CHECK_EQ(cid, 3'd2, "cid = ID") `CHECK_EQ(parent, 3'd4, "parent = ROOT")
    `CHECK_EQ(odd, 1'b1, "odd = m") `CHECK_EQ(st_odd, 1'b1, "st_odd = m") `CHECK_EQ(busy, 1'b0, "isolated: settled")
    // S4-c: minimum over full ports only
    nb_full = 4'b0110; nb_cid[0] = 3'd7; nb_cid[1] = 3'd3; nb_cid[2] = 3'd5; nb_cid[3] = 3'd1;
    #1 `CHECK_EQ(busy, 1'b0, "3 and 5 are not below 2: no change")
    nb_cid[1] = 3'd1; #1 `CHECK_EQ(busy, 1'b1, "busy before the update")
    @(posedge clk); #1 `CHECK_EQ(cid, 3'd1, "cid takes full port 1") `CHECK_EQ(parent, 3'd1, "parent port 1")
    `CHECK_EQ(par_onehot, 4'b0010, "onehot")
    // tie, lowest port wins (S4-c)
    do_load(1); nb_full = 4'b0110; nb_cid[1] = 3'd1; nb_cid[2] = 3'd1; @(posedge clk); #1
    `CHECK_EQ(parent, 3'd1, "tie: lowest port")
    nb_cid[2] = 3'd1; @(posedge clk); #1 `CHECK_EQ(parent, 3'd1, "equal ID does not move the parent")
    nb_cid[2] = 3'd0; @(posedge clk); #1 `CHECK_EQ(cid, 3'd0, "strictly lower ID") `CHECK_EQ(parent, 3'd2, "moves parent")
    // boundary parent forces odd 0 (S4-a, S4-d)
    do_load(1); nb_full = 4'b0001; nb_cid[0] = 3'd0; nb_odd = 4'b0000; repeat (2) @(posedge clk); #1
    `CHECK_EQ(parent, 3'd0, "parent is the boundary port") `CHECK_EQ(odd, 1'b0, "boundary cluster is even")
    // st_odd convergecast counts full children only (S4-d)
    do_load(1); nb_cid = '{default: 3'd7}; nb_full = 4'b0011; nb_child = 4'b0111; nb_st_odd = 4'b0101;
    repeat (2) @(posedge clk); #1
    `CHECK_EQ(st_odd, 1'b0, "1 xor child0 1 xor child1 0; port 2 not full") `CHECK_EQ(odd, 1'b0, "root odd = st_odd")
    `CHECK_EQ(busy, 1'b0, "settled")
    // non-root odd follows the parent's odd
    nb_child = 0; nb_cid[1] = 3'd1; nb_odd = 4'b0010; repeat (3) @(posedge clk); #1
    `CHECK_EQ(parent, 3'd1, "child of port 1") `CHECK_EQ(odd, 1'b1, "odd copied from parent")
    nb_odd = 4'b0000; @(posedge clk); #1 `CHECK_EQ(odd, 1'b0, "follows parent to 0")
    `TB_PASS("tb_qec_pe")
  end
endmodule
