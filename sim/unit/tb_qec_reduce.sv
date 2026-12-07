`include "tb_common.svh"
module tb_qec_reduce;
  logic clk = 0; always #5 clk = ~clk;
  logic [3:0] a = 0; logic [1175:0] b = 0; logic [4095:0] c = 0; logic oa, ob, oc;
  qec_reduce #(.N(4))    ra (.clk, .in(a), .out(oa));
  qec_reduce #(.N(1176)) rb (.clk, .in(b), .out(ob));
  qec_reduce #(.N(4096)) rc (.clk, .in(c), .out(oc));
  initial begin
    repeat (3) @(posedge clk); #1
    `CHECK_EQ({oa, ob, oc}, 3'b000, "all zero")
    b[1175] = 1; c[4095] = 1; a[0] = 1;
    @(posedge clk); #1 `CHECK_EQ({oa, ob, oc}, 3'b000, "not yet after 1 edge")
    @(posedge clk); #1 `CHECK_EQ({oa, ob, oc}, 3'b111, "set after exactly 2 edges")
    b = 0; c = 0; a = 0; b[0] = 1;
    @(posedge clk); #1 `CHECK_EQ(ob, 1'b1, "old value still in pipe")
    @(posedge clk); #1 `CHECK_EQ({oa, ob, oc}, 3'b010, "bit 0 of 1176")
    b = 0; repeat (2) @(posedge clk); #1 `CHECK_EQ({oa, ob, oc}, 3'b000, "back to zero")
    `TB_PASS("tb_qec_reduce")
  end
endmodule
