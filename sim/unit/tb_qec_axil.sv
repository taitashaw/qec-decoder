`include "tb_common.svh"
// Unit test of rtl/qec_axil.sv (SPEC 1.1, 1.2, 5.2). Built with D = 3, ROUNDS = 1.
module tb_qec_axil;
  import qec_pkg::*;
  logic aclk = 0; always #5 aclk = ~aclk;
  logic aresetn = 0;
  logic [11:0] s_axi_awaddr = 0, s_axi_araddr = 0; logic [2:0] s_axi_awprot = 0, s_axi_arprot = 0;
  logic s_axi_awvalid = 0, s_axi_wvalid = 0, s_axi_bready = 0, s_axi_arvalid = 0, s_axi_rready = 0;
  logic [31:0] s_axi_wdata = 0; logic [3:0] s_axi_wstrb = 4'hF;
  logic s_axi_awready, s_axi_wready, s_axi_bvalid, s_axi_arready, s_axi_rvalid;
  logic [1:0] s_axi_bresp, s_axi_rresp; logic [31:0] s_axi_rdata;
  qec_stats_t stats = '0;
  logic busy = 0, batch_done_set = 0, err_seen_set = 0;
  logic ctrl_enable, ctrl_irq_en, clear_pulse, status_batch_done, status_err_seen, irq;
  logic [15:0] batch_len; logic [4:0] hist_shift;
  qec_axil dut (.*);
  `include "tb_axil_tasks.svh"
  logic [31:0] r; int clr_count = 0;
  always @(posedge aclk) if (clear_pulse) clr_count++;
  // One-cycle pulse on batch_done_set (which = 0) or err_seen_set (which = 1), driven at falling edges.
  task automatic pulse(input int which);
    @(negedge aclk); if (which == 0) batch_done_set = 1; else err_seen_set = 1;
    @(negedge aclk); batch_done_set = 0; err_seen_set = 0;
  endtask
  initial begin
    repeat (4) @(posedge aclk); @(negedge aclk) aresetn = 1; @(posedge aclk);
    axil_read(12'h000, r); `CHECK_EQ(r, 32'h0000_0000, "CTRL reset")
    axil_read(12'h008, r); `CHECK_EQ(r, 32'h5145_4344, "ID")
    axil_read(12'h00C, r); `CHECK_EQ(r, 32'h0001_0000, "VERSION")
    axil_read(12'h010, r); `CHECK_EQ(r, 32'd3,   "D")
    axil_read(12'h014, r); `CHECK_EQ(r, 32'd1,   "ROUNDS")
    axil_read(12'h018, r); `CHECK_EQ(r, 32'd4,   "NZDET")
    axil_read(12'h01C, r); `CHECK_EQ(r, 32'd1,   "BEATS")
    axil_read(12'h020, r); `CHECK_EQ(r, 32'd1,   "BATCH_LEN reset")
    axil_read(12'h024, r); `CHECK_EQ(r, 32'd0,   "HIST_SHIFT reset")
    axil_read(12'h028, r); `CHECK_EQ(r, 32'd150, "CLK_MHZ")
    axil_read(12'h02C, r); `CHECK_EQ(r, 32'd2,   "RES_BEATS")
    axil_read(12'h030, r); `CHECK_EQ(r, 32'd9,   "NEDGE")
    axil_read(12'h034, r); `CHECK_EQ(r, 32'd0,   "unmapped 0x034")
    axil_read(12'h100, r); `CHECK_EQ(r, 32'd0,   "unmapped 0x100")
    axil_read(12'hFFC, r); `CHECK_EQ(r, 32'd0,   "unmapped 0xFFC")
    axil_write(12'h020, 32'hABCD_1234); axil_read(12'h020, r); `CHECK_EQ(r, 32'h0000_1234, "BATCH_LEN 15:0")
    `CHECK_EQ(batch_len, 16'h1234, "batch_len port")
    axil_write(12'h024, 32'hFFFF_FFFF); axil_read(12'h024, r); `CHECK_EQ(r, 32'h0000_001F, "HIST_SHIFT 4:0")
    `CHECK_EQ(hist_shift, 5'h1F, "hist_shift port")
    axil_write(12'h008, 32'h0); axil_read(12'h008, r); `CHECK_EQ(r, 32'h5145_4344, "ID read only")
    axil_write(12'h020, 32'd5, 3);  axil_read(12'h020, r); `CHECK_EQ(r, 32'd5, "AW before W")
    axil_write(12'h020, 32'd6, -3); axil_read(12'h020, r); `CHECK_EQ(r, 32'd6, "W before AW")
    clr_count = 0; axil_write(12'h000, 32'h7); repeat (3) @(posedge aclk);
    `CHECK_EQ(clr_count, 1, "CLEAR gives one pulse")
    axil_read(12'h000, r); `CHECK_EQ(r, 32'h5, "CLEAR self clears")
    `CHECK_EQ(ctrl_enable, 1'b1, "ENABLE port") `CHECK_EQ(ctrl_irq_en, 1'b1, "IRQ_EN port")
    axil_read(12'h020, r); `CHECK_EQ(r, 32'd6, "CLEAR keeps BATCH_LEN")
    axil_read(12'h024, r); `CHECK_EQ(r, 32'h1F, "CLEAR keeps HIST_SHIFT")
    @(negedge aclk) busy = 1; clr_count = 0; axil_write(12'h000, 32'h7); repeat (3) @(posedge aclk);
    `CHECK_EQ(clr_count, 0, "CLEAR ignored while BUSY")
    axil_read(12'h004, r); `CHECK_EQ(r, 32'h1, "STATUS.BUSY")
    @(negedge aclk) busy = 0;
    pulse(0); axil_read(12'h004, r); `CHECK_EQ(r, 32'h2, "BATCH_DONE set")
    `CHECK_EQ(status_batch_done, 1'b1, "status_batch_done port")
    `CHECK_EQ(irq, 1'b1, "irq = IRQ_EN & BATCH_DONE")
    axil_write(12'h004, 32'h2); axil_read(12'h004, r); `CHECK_EQ(r, 32'h0, "BATCH_DONE W1C")
    `CHECK_EQ(irq, 1'b0, "irq low after W1C")
    pulse(1); axil_read(12'h004, r); `CHECK_EQ(r, 32'h4, "ERR_SEEN set")
    `CHECK_EQ(status_err_seen, 1'b1, "status_err_seen port")
    pulse(0); axil_write(12'h000, 32'h3); repeat (3) @(posedge aclk);
    axil_read(12'h004, r); `CHECK_EQ(r, 32'h0, "CLEAR clears STATUS 2:1")
    axil_read(12'h000, r); `CHECK_EQ(r, 32'h1, "CTRL after write 0x3")
    pulse(0); `CHECK_EQ(status_batch_done, 1'b1, "BATCH_DONE set again")
    `CHECK_EQ(irq, 1'b0, "irq masked while IRQ_EN = 0")
    axil_write(12'h004, 32'h6); axil_read(12'h004, r); `CHECK_EQ(r, 32'h0, "STATUS W1C both bits")
    stats.shots_in = 32'h11; stats.shots_done = 32'h22; stats.len_errs = 32'h33; stats.overflows = 32'h44;
    stats.pred_ones = 32'h55; stats.events_total = 32'h66; stats.cycles_last = 32'h77; stats.cycles_max = 32'h88;
    stats.cycles_sum = 64'h0000_0001_8000_0000; stats.hist[0] = 32'h99; stats.hist[15] = 32'hAA;
    axil_read(12'h040, r); `CHECK_EQ(r, 32'h11, "SHOTS_IN")
    axil_read(12'h044, r); `CHECK_EQ(r, 32'h22, "SHOTS_DONE")
    axil_read(12'h048, r); `CHECK_EQ(r, 32'h33, "LEN_ERRS")
    axil_read(12'h04C, r); `CHECK_EQ(r, 32'h44, "OVERFLOWS")
    axil_read(12'h050, r); `CHECK_EQ(r, 32'h55, "PRED_ONES")
    axil_read(12'h054, r); `CHECK_EQ(r, 32'h66, "EVENTS_TOTAL")
    axil_read(12'h058, r); `CHECK_EQ(r, 32'h77, "CYCLES_LAST")
    axil_read(12'h05C, r); `CHECK_EQ(r, 32'h88, "CYCLES_MAX")
    axil_read(12'h060, r); `CHECK_EQ(r, 32'h8000_0000, "CYCLES_SUM_LO")
    axil_read(12'h064, r); `CHECK_EQ(r, 32'h0000_0001, "CYCLES_SUM_HI")
    axil_read(12'h068, r); `CHECK_EQ(r, 32'd0, "unmapped 0x068")
    axil_read(12'h080, r); `CHECK_EQ(r, 32'h99, "HIST[0]")
    axil_read(12'h0BC, r); `CHECK_EQ(r, 32'hAA, "HIST[15]")
    axil_read(12'h0C0, r); `CHECK_EQ(r, 32'd0, "unmapped 0x0C0")
    `TB_PASS("tb_qec_axil")
  end
endmodule
