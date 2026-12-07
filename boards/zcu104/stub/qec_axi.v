// qec_axi STUB for the ZCU104 block-design flow (boards/zcu104/build_bd.tcl).
//
// This is NOT the decoder. It is a minimal AXI4-Lite slave with the exact port list of SPEC.md
// section 5.2, so the block design, synthesis, implementation and bitstream can be proven before
// the real rtl/qec_axi.v and rtl/qec_top.sv exist. Plain Verilog-2001, no interface attributes:
// the block design must infer s_axi, s_axis, m_axis, aclk and aresetn from the port names alone,
// as it will for the real RTL.
//
// Behaviour (SPEC.md section 1.1 offsets, 12-bit decode, word aligned):
//   0x008 ID            R   constant 0x5145_4344 ("QECD")
//   every other offset  reads 0, writes ignored
// Every response is OKAY. Byte strobes are ignored. irq is tied low.
// AW and W may arrive in either order or together; one write and one read in flight;
// BVALID and RVALID are held until accepted.
// Streams: s_axis_tready is tied 1 (every input beat is taken and dropped); m_axis_tvalid is
// tied 0 (no result is ever sent), m_axis_tkeep reads 8'hFF.
module qec_axi (
    input  wire        aclk,
    input  wire        aresetn,
    input  wire [11:0] s_axi_awaddr,
    input  wire [2:0]  s_axi_awprot,
    input  wire        s_axi_awvalid,
    output wire        s_axi_awready,
    input  wire [31:0] s_axi_wdata,
    input  wire [3:0]  s_axi_wstrb,
    input  wire        s_axi_wvalid,
    output wire        s_axi_wready,
    output wire [1:0]  s_axi_bresp,
    output wire        s_axi_bvalid,
    input  wire        s_axi_bready,
    input  wire [11:0] s_axi_araddr,
    input  wire [2:0]  s_axi_arprot,
    input  wire        s_axi_arvalid,
    output wire        s_axi_arready,
    output wire [31:0] s_axi_rdata,
    output wire [1:0]  s_axi_rresp,
    output wire        s_axi_rvalid,
    input  wire        s_axi_rready,
    input  wire [63:0] s_axis_tdata,
    input  wire [7:0]  s_axis_tkeep,
    input  wire        s_axis_tlast,
    input  wire        s_axis_tvalid,
    output wire        s_axis_tready,
    output wire [63:0] m_axis_tdata,
    output wire [7:0]  m_axis_tkeep,
    output wire        m_axis_tlast,
    output wire        m_axis_tvalid,
    input  wire        m_axis_tready,
    output wire        irq
);

    localparam [9:0]  W_ID     = 10'h008 >> 2;
    localparam [31:0] ID_VALUE = 32'h51454344;

    // ---------------------------------------------------------------- write channel
    // No register is writable: a write is accepted and answered OKAY, its data dropped.
    reg aw_full;
    reg w_full;
    reg bvalid;

    assign s_axi_awready = ~aw_full & ~bvalid;
    assign s_axi_wready  = ~w_full  & ~bvalid;
    assign s_axi_bvalid  = bvalid;
    assign s_axi_bresp   = 2'b00;

    always @(posedge aclk) begin
        if (!aresetn) begin
            aw_full <= 1'b0;
            w_full  <= 1'b0;
            bvalid  <= 1'b0;
        end else begin
            if (s_axi_awvalid && s_axi_awready) begin
                aw_full <= 1'b1;
            end
            if (s_axi_wvalid && s_axi_wready) begin
                w_full <= 1'b1;
            end
            // both halves held: answer OKAY
            if (aw_full && w_full) begin
                aw_full <= 1'b0;
                w_full  <= 1'b0;
                bvalid  <= 1'b1;
            end
            if (bvalid && s_axi_bready) begin
                bvalid <= 1'b0;
            end
        end
    end

    // ---------------------------------------------------------------- read channel
    reg        rvalid;
    reg [31:0] rdata;
    wire [31:0] rdata_next = (s_axi_araddr[11:2] == W_ID) ? ID_VALUE : 32'd0;

    assign s_axi_arready = ~rvalid;
    assign s_axi_rvalid  = rvalid;
    assign s_axi_rdata   = rdata;
    assign s_axi_rresp   = 2'b00;

    always @(posedge aclk) begin
        if (!aresetn) begin
            rvalid <= 1'b0;
            rdata  <= 32'd0;
        end else if (!rvalid) begin
            if (s_axi_arvalid) begin
                rvalid <= 1'b1;
                rdata  <= rdata_next;
            end
        end else if (s_axi_rready) begin
            rvalid <= 1'b0;
        end
    end

    // ---------------------------------------------------------------- streams and interrupt
    assign s_axis_tready = 1'b1;
    assign m_axis_tvalid = 1'b0;
    assign m_axis_tdata  = 64'd0;
    assign m_axis_tkeep  = 8'hFF;
    assign m_axis_tlast  = 1'b0;
    assign irq           = 1'b0;

    // unused inputs (write address and data, protection bits, byte strobes, byte-address bits,
    // the whole input stream, the output stream ready)
    wire unused_ok = &{1'b0, s_axi_awaddr, s_axi_wdata, s_axi_awprot, s_axi_arprot, s_axi_wstrb,
                       s_axi_araddr[1:0], s_axis_tdata, s_axis_tkeep, s_axis_tlast,
                       s_axis_tvalid, m_axis_tready};

endmodule
