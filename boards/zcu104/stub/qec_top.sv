// qec_top STUB for the OOC flow (boards/zcu104/run_ooc.tcl): the SPEC.md 5.2 ports, passed to the stub qec_axi.v.
module qec_top (
  input  logic aclk, input logic aresetn,
  input  logic [11:0] s_axi_awaddr, input logic [2:0] s_axi_awprot, input logic s_axi_awvalid, output logic s_axi_awready,
  input  logic [31:0] s_axi_wdata, input logic [3:0] s_axi_wstrb, input logic s_axi_wvalid, output logic s_axi_wready,
  output logic [1:0] s_axi_bresp, output logic s_axi_bvalid, input logic s_axi_bready,
  input  logic [11:0] s_axi_araddr, input logic [2:0] s_axi_arprot, input logic s_axi_arvalid, output logic s_axi_arready,
  output logic [31:0] s_axi_rdata, output logic [1:0] s_axi_rresp, output logic s_axi_rvalid, input logic s_axi_rready,
  input  logic [63:0] s_axis_tdata, input logic [7:0] s_axis_tkeep, input logic s_axis_tlast, input logic s_axis_tvalid,
  output logic s_axis_tready,
  output logic [63:0] m_axis_tdata, output logic [7:0] m_axis_tkeep, output logic m_axis_tlast, output logic m_axis_tvalid,
  input  logic m_axis_tready,
  output logic irq
);
  qec_axi u_axi (.*);
endmodule
