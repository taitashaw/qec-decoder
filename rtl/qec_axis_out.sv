// qec_axis_out: result framer (SPEC 2.3, 2.4, 4.8, 5.4). Written from SPEC.md only.
// One result is RES_BEATS beats: a header beat, then EBEATS correction edge beats.
// One holding register: a RES_BEATS-deep shift register loaded at the res handshake, with the
// LEN_ERR and OVERFLOW forcing of SPEC 5.4 applied at load. res_ready = 1 only when it is empty.
module qec_axis_out import qec_pkg::*; (
  input  logic clk, rst_n, clear,
  input  logic res_valid, output logic res_ready,
  input  logic res_obs0, res_overflow, res_len_err,
  input  logic [15:0] res_events, input logic [63:0] res_stamp, input logic [NEDGE-1:0] res_edges,
  input  logic [63:0] cyc_now, input logic [31:0] shots_done, input logic [15:0] batch_len,
  output logic [63:0] m_axis_tdata, output logic [7:0] m_axis_tkeep,
  output logic m_axis_tlast, m_axis_tvalid, input logic m_axis_tready,
  output logic hdr_hs, hdr_pred, hdr_len_err, hdr_ovf,
  output logic [15:0] hdr_events, output logic [31:0] hdr_cycles,
  output logic last_hs, err_hs, busy);

  localparam int EW = EBEATS * 64;              // edge bits on the wire, bits e >= NEDGE are 0
  localparam int BW = $clog2(RES_BEATS);        // RES_BEATS >= 2, so BW >= 1
  localparam logic [BW-1:0] LAST = BW'(RES_BEATS - 1);

  logic          full;                          // a result is held
  logic [BW-1:0] beat;                          // index of the beat now on TDATA
  logic [15:0]   bcnt;                          // batch counter: results sent in this batch
  logic [63:0]   sreg [RES_BEATS];              // sreg[0] is on TDATA

  // Header of the result being loaded (SPEC 5.4, forcing S4-h).
  logic          force0;
  logic          ld_pred;
  logic [15:0]   ld_events;
  logic [63:0]   age;
  logic [31:0]   ld_cycles;
  logic [EW-1:0] ld_edges;
  assign force0    = res_len_err | res_overflow;
  assign ld_pred   = res_obs0 & ~force0;
  assign ld_events = res_len_err ? 16'd0 : res_events;
  // CYCLES = e1 - eL. The header first shows TVALID one edge after the load edge, so at e1 the
  // free-running cycle counter (SPEC 0.7 edges) reads cyc_now + 1 of the load edge.
  assign age       = cyc_now + 64'd1 - res_stamp;
  assign ld_cycles = (age[63:32] != 32'd0) ? 32'hFFFF_FFFF : age[31:0];
  assign ld_edges  = force0 ? '0 : EW'(res_edges);
  // SEQ is the low 8 bits of SHOTS_DONE (SPEC 5.4); the rest of the counter is not used here.
  logic unused_shots_hi;
  assign unused_shots_hi = ^shots_done[31:8];

  logic load, beat_hs, at_last, ends_batch;
  logic [16:0] blen;                            // max(BATCH_LEN, 1)
  assign load       = res_valid & res_ready;
  assign beat_hs    = full & m_axis_tready;
  assign at_last    = (beat == LAST);
  assign blen       = (batch_len == 16'd0) ? 17'd1 : {1'b0, batch_len};
  assign ends_batch = ({1'b0, bcnt} + 17'd1) >= blen;

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      full <= 1'b0;
      beat <= '0;
      bcnt <= 16'd0;
    end else begin
      if (load) begin
        full <= 1'b1;
        beat <= '0;
      end else if (beat_hs) begin
        if (at_last) begin
          full <= 1'b0;
          bcnt <= ends_batch ? 16'd0 : bcnt + 16'd1;
        end else begin
          beat <= beat + BW'(1);
        end
      end
      if (clear) bcnt <= 16'd0;
    end
  end

  // Data path: no reset needed, only read while full = 1.
  always_ff @(posedge clk) begin
    if (load) begin
      sreg[0]     <= {ld_cycles, shots_done[7:0], ld_events, 5'b0, res_overflow, res_len_err, ld_pred};
      hdr_pred    <= ld_pred;
      hdr_len_err <= res_len_err;
      hdr_ovf     <= res_overflow;
      hdr_events  <= ld_events;
      hdr_cycles  <= ld_cycles;
      for (int k = 1; k < RES_BEATS; k++) sreg[k] <= ld_edges[64*(k-1) +: 64];
    end else if (beat_hs) begin
      for (int k = 0; k < RES_BEATS - 1; k++) sreg[k] <= sreg[k+1];
    end
  end

  assign res_ready     = ~full;
  assign busy          = full;
  assign m_axis_tvalid = full;
  assign m_axis_tdata  = sreg[0];
  assign m_axis_tkeep  = 8'hFF;
  assign m_axis_tlast  = at_last & ends_batch;
  assign hdr_hs        = beat_hs & (beat == '0);
  assign last_hs       = beat_hs & at_last;
  assign err_hs        = last_hs & (hdr_len_err | hdr_ovf);
endmodule
