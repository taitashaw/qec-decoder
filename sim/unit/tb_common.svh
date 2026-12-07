`ifndef TB_COMMON_SVH
`define TB_COMMON_SVH
// Shared helpers for self-checking unit testbenches.
int unsigned tb_checks = 0;

`define CHECK_EQ(GOT, EXP, WHAT) \
  if ((GOT) !== (EXP)) begin \
    $display("FAIL %s: got 0x%0h expected 0x%0h", WHAT, (GOT), (EXP)); \
    $fatal(1); \
  end else begin \
    tb_checks++; \
  end

`define TB_PASS(NAME) \
  begin \
    $display("PASS %s checks=%0d", NAME, tb_checks); \
    $finish; \
  end
`endif
