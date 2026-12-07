// AXI4-Lite master tasks for unit testbenches. Include inside the module, after the s_axi_* signals
// (names as SPEC 5.2) and the clock aclk are declared. Inputs change only at a falling edge of aclk and
// handshakes are sampled 1 time unit later, so the DUT never sees an input change at a rising edge.
// Both tasks check that the response is OKAY and stop with "FAIL axil timeout" after 100 cycles.

// w_delay = 0: AW and W together. w_delay > 0: W follows AW by w_delay cycles. w_delay < 0: AW follows W.
task automatic axil_write(input logic [11:0] a, input logic [31:0] d, input int w_delay = 0);
  int c, aw_start, w_start;
  bit aw_done, w_done, b_done;
  c = 0; aw_done = 0; w_done = 0; b_done = 0;
  aw_start = (w_delay < 0) ? -w_delay : 0;
  w_start  = (w_delay > 0) ?  w_delay : 0;
  s_axi_awaddr = a;
  s_axi_wdata  = d;
  s_axi_wstrb  = 4'hF;
  while (!(aw_done && w_done)) begin
    @(negedge aclk);
    s_axi_awvalid = !aw_done && (c >= aw_start);
    s_axi_wvalid  = !w_done  && (c >= w_start);
    #1;
    if (s_axi_awvalid && s_axi_awready) aw_done = 1;
    if (s_axi_wvalid  && s_axi_wready)  w_done  = 1;
    c++;
    if (c > 100) begin $display("FAIL axil timeout (write 0x%03h)", a); $fatal(1); end
  end
  c = 0;
  while (!b_done) begin
    @(negedge aclk);
    s_axi_awvalid = 1'b0;
    s_axi_wvalid  = 1'b0;
    s_axi_bready  = 1'b1;
    #1;
    if (s_axi_bvalid) begin
      b_done = 1;
      `CHECK_EQ(s_axi_bresp, 2'b00, "BRESP OKAY")
    end
    c++;
    if (c > 100) begin $display("FAIL axil timeout (bresp 0x%03h)", a); $fatal(1); end
  end
  @(negedge aclk);
  s_axi_bready = 1'b0;
endtask

task automatic axil_read(input logic [11:0] a, output logic [31:0] d);
  int c;
  bit ar_done, r_done;
  c = 0; ar_done = 0; r_done = 0;
  s_axi_araddr = a;
  while (!ar_done) begin
    @(negedge aclk);
    s_axi_arvalid = 1'b1;
    #1;
    if (s_axi_arready) ar_done = 1;
    c++;
    if (c > 100) begin $display("FAIL axil timeout (read 0x%03h)", a); $fatal(1); end
  end
  c = 0;
  while (!r_done) begin
    @(negedge aclk);
    s_axi_arvalid = 1'b0;
    s_axi_rready  = 1'b1;
    #1;
    if (s_axi_rvalid) begin
      r_done = 1;
      d = s_axi_rdata;
      `CHECK_EQ(s_axi_rresp, 2'b00, "RRESP OKAY")
    end
    c++;
    if (c > 100) begin $display("FAIL axil timeout (rdata 0x%03h)", a); $fatal(1); end
  end
  @(negedge aclk);
  s_axi_rready = 1'b0;
endtask
