// qec_top STUB for the Verilator harness. NOT the decoder.
// Port-exact copy of SPEC 5.2 qec_top. The ID register reads "QSTB" (0x5153_5442) on
// purpose, so a stub run can never pass for the real core ("QECD").
// Registers: 0x000 CTRL (RW, bits 2:0), 0x008 ID, 0x010 D, 0x014 ROUNDS, 0x020 BATCH_LEN (RW,
// 16 bits), 0x02C RES_BEATS, 0x030 NEDGE. Other offsets read 0, writes ignored.
// Streams: accepts s_axis beats until TLAST, then sends one all-zero header beat and
// ceil(NEDGE/64) all-zero edge beats, TLAST on the last. Ignores CTRL.ENABLE.
// Macros QEC_D, QEC_ROUNDS, QEC_NEDGE come from the Makefile (QEC_NEDGE: graph header field 6).
`ifndef QEC_D
`define QEC_D 3
`endif
`ifndef QEC_ROUNDS
`define QEC_ROUNDS 1
`endif
`ifndef QEC_NEDGE
`define QEC_NEDGE 9
`endif
/* verilator lint_off DECLFILENAME */
module qec_top (
  input  logic        aclk,
  input  logic        aresetn,
  input  logic [11:0] s_axi_awaddr,  input  logic [2:0] s_axi_awprot,
  input  logic        s_axi_awvalid, output logic       s_axi_awready,
  input  logic [31:0] s_axi_wdata,   input  logic [3:0] s_axi_wstrb,
  input  logic        s_axi_wvalid,  output logic       s_axi_wready,
  output logic [1:0]  s_axi_bresp,   output logic       s_axi_bvalid,
  input  logic        s_axi_bready,
  input  logic [11:0] s_axi_araddr,  input  logic [2:0] s_axi_arprot,
  input  logic        s_axi_arvalid, output logic       s_axi_arready,
  output logic [31:0] s_axi_rdata,   output logic [1:0] s_axi_rresp,
  output logic        s_axi_rvalid,  input  logic       s_axi_rready,
  input  logic [63:0] s_axis_tdata,
  input  logic [7:0]  s_axis_tkeep,
  input  logic        s_axis_tlast,
  input  logic        s_axis_tvalid,
  output logic        s_axis_tready,
  output logic [63:0] m_axis_tdata,
  output logic [7:0]  m_axis_tkeep,
  output logic        m_axis_tlast,
  output logic        m_axis_tvalid,
  input  logic        m_axis_tready,
  output logic        irq
);
  localparam logic [31:0] ID_VALUE = 32'h5153_5442;
  localparam int unsigned NEDGE    = `QEC_NEDGE;
  localparam int unsigned EBEATS   = (NEDGE + 63) / 64;
  localparam int unsigned RES_BEATS = 1 + EBEATS;

  // ---------------------------------------------------------------- AXI4-Lite write
  logic        aw_full, w_full;
  logic [9:0]  aw_word;
  logic [31:0] w_data;
  logic [2:0]  ctrl;
  logic [15:0] batch_len;

  assign s_axi_awready = ~aw_full & ~s_axi_bvalid;
  assign s_axi_wready  = ~w_full  & ~s_axi_bvalid;
  assign s_axi_bresp   = 2'b00;

  always_ff @(posedge aclk) begin
    if (!aresetn) begin
      aw_full <= 1'b0; w_full <= 1'b0; aw_word <= '0; w_data <= '0;
      s_axi_bvalid <= 1'b0; ctrl <= '0; batch_len <= 16'd1;
    end else begin
      if (s_axi_awvalid && s_axi_awready) begin aw_full <= 1'b1; aw_word <= s_axi_awaddr[11:2]; end
      if (s_axi_wvalid  && s_axi_wready)  begin w_full  <= 1'b1; w_data  <= s_axi_wdata; end
      if (aw_full && w_full) begin
        case (aw_word)
          10'h000: ctrl      <= w_data[2:0];
          10'h008: batch_len <= w_data[15:0];   // 0x020 >> 2
          default: ;
        endcase
        aw_full <= 1'b0; w_full <= 1'b0; s_axi_bvalid <= 1'b1;
      end
      if (s_axi_bvalid && s_axi_bready) s_axi_bvalid <= 1'b0;
    end
  end

  // ---------------------------------------------------------------- AXI4-Lite read
  logic [31:0] rdata_next;
  assign s_axi_arready = ~s_axi_rvalid;
  assign s_axi_rresp   = 2'b00;

  always_comb begin
    case (s_axi_araddr[11:2])
      10'h000: rdata_next = {29'd0, ctrl};
      10'h002: rdata_next = ID_VALUE;                       // 0x008
      10'h004: rdata_next = 32'(`QEC_D);                    // 0x010
      10'h005: rdata_next = 32'(`QEC_ROUNDS);               // 0x014
      10'h008: rdata_next = {16'd0, batch_len};             // 0x020
      10'h00B: rdata_next = 32'(RES_BEATS);                 // 0x02C
      10'h00C: rdata_next = 32'(NEDGE);                     // 0x030
      default: rdata_next = 32'd0;
    endcase
  end

  always_ff @(posedge aclk) begin
    if (!aresetn) begin
      s_axi_rvalid <= 1'b0; s_axi_rdata <= '0;
    end else if (!s_axi_rvalid) begin
      if (s_axi_arvalid) begin s_axi_rvalid <= 1'b1; s_axi_rdata <= rdata_next; end
    end else if (s_axi_rready) begin
      s_axi_rvalid <= 1'b0;
    end
  end

  // ---------------------------------------------------------------- streams
  logic        rx_ok;      // low during reset and on the first edge after it rises
  logic        tx_busy;
  logic [15:0] tx_cnt;     // 0 = header, 1..EBEATS = edge beats

  assign s_axis_tready = rx_ok & ~tx_busy;
  assign m_axis_tvalid = tx_busy;
  assign m_axis_tdata  = 64'd0;
  assign m_axis_tkeep  = 8'hFF;
  assign m_axis_tlast  = tx_busy && (tx_cnt == 16'(EBEATS));
  assign irq           = 1'b0;

  always_ff @(posedge aclk) begin
    if (!aresetn) begin
      rx_ok <= 1'b0; tx_busy <= 1'b0; tx_cnt <= '0;
    end else begin
      rx_ok <= 1'b1;
      if (s_axis_tvalid && s_axis_tready && s_axis_tlast) begin
        tx_busy <= 1'b1; tx_cnt <= '0;
      end
      if (m_axis_tvalid && m_axis_tready) begin
        if (m_axis_tlast) tx_busy <= 1'b0;
        else tx_cnt <= tx_cnt + 16'd1;
      end
    end
  end

  wire unused_ok = &{1'b0, s_axi_awprot, s_axi_arprot, s_axi_wstrb, s_axi_awaddr[1:0],
                     s_axi_araddr[1:0], s_axis_tdata, s_axis_tkeep, w_data[31:16]};
endmodule
