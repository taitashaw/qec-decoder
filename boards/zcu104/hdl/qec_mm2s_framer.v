// qec_mm2s_framer: AXI4-Stream shot framer between axi_dma_0/M_AXIS_MM2S and qec/s_axis.
//
// axi_dma_0 runs in simple mode, so one MM2S transfer is one packet with TLAST only on its
// last beat. qec_top frames shots by TLAST (SPEC.md 5.3). This module closes a shot every
// BEATS beats, so a transfer of k shots reaches qec_top as k packets (SPEC.md 1.5).
//
// TDATA, TVALID and TREADY pass straight through: no buffer, no added cycle.
// Output TLAST = (beat count == BEATS - 1) or input TLAST. The count advances on each
// handshake and returns to 0 after any output TLAST handshake and on reset, so a transfer
// always closes its last shot and the next transfer starts aligned.
// BEATS = ceil_div(NZDET, 64), set by build_bd.tcl from D and ROUNDS (SPEC.md 2.1).
`timescale 1ns / 1ps
module qec_mm2s_framer #(
  parameter integer BEATS = 1
) (
  (* X_INTERFACE_PARAMETER = "ASSOCIATED_BUSIF s_axis:m_axis, ASSOCIATED_RESET aresetn" *)
  input  wire        aclk,
  input  wire        aresetn,
  input  wire [63:0] s_axis_tdata,
  input  wire        s_axis_tvalid,
  output wire        s_axis_tready,
  input  wire        s_axis_tlast,
  output wire [63:0] m_axis_tdata,
  output wire        m_axis_tvalid,
  input  wire        m_axis_tready,
  output wire        m_axis_tlast
);
  localparam integer CW = (BEATS > 1) ? $clog2(BEATS) : 1;
  localparam integer LASTI = BEATS - 1;
  localparam [CW-1:0] LAST = LASTI[CW-1:0];

  reg [CW-1:0] cnt;
  wire at_end = (cnt == LAST);
  wire hs     = s_axis_tvalid && m_axis_tready;

  assign m_axis_tdata  = s_axis_tdata;
  assign m_axis_tvalid = s_axis_tvalid;
  assign s_axis_tready = m_axis_tready;
  assign m_axis_tlast  = at_end || s_axis_tlast;

  always @(posedge aclk) begin
    if (!aresetn)
      cnt <= {CW{1'b0}};
    else if (hs)
      cnt <= m_axis_tlast ? {CW{1'b0}} : cnt + 1'b1;
  end
endmodule
