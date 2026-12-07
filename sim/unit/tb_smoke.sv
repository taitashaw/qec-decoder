`include "tb_common.svh"
module tb_smoke;
  initial begin
    `CHECK_EQ(32'd3 + 32'd4, 32'd7, "add")
    `CHECK_EQ(8'hA5 ^ 8'hFF, 8'h5A, "xor")
    `TB_PASS("tb_smoke")
  end
endmodule
