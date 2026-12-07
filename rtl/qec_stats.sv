// Statistics block: the counters 0x040 to 0x064 of SPEC 1.1 and the latency histogram of SPEC 1.3.
// SHOTS_IN counts input TLAST handshakes. Every other counter updates when a result is sent: at the
// handshake of the result's last beat, beat RES_BEATS - 1 (eR of SPEC 2.4), from that result's header
// fields. Every update saturates (SPEC 0.1). clear (CTRL.CLEAR, gated by the register file) has
// priority over every update. Reset is synchronous and active low (SPEC 0.7).
module qec_stats import qec_pkg::*; (
  input  logic        clk, rst_n, clear,
  input  logic        in_tlast_hs,                 // SHOTS_IN += 1
  input  logic        last_hs,                     // last beat of one result accepted on m_axis
  input  logic        hdr_pred, hdr_len_err, hdr_ovf,
  input  logic [15:0] hdr_events,
  input  logic [31:0] hdr_cycles,
  input  logic [4:0]  hist_shift,
  output qec_stats_t  stats);

  // bin = min(hdr_cycles >> hist_shift, 15) (SPEC 1.3).
  logic [31:0] shifted;
  logic [3:0]  bin;
  assign shifted = hdr_cycles >> hist_shift;
  assign bin     = (shifted > 32'd15) ? 4'd15 : shifted[3:0];

  always_ff @(posedge clk) begin
    if (!rst_n || clear) begin
      stats <= '0;
    end else begin
      if (in_tlast_hs) stats.shots_in <= sat_add32(stats.shots_in, 32'd1);
      if (last_hs) begin
        stats.shots_done   <= sat_add32(stats.shots_done,   32'd1);
        stats.len_errs     <= sat_add32(stats.len_errs,     {31'd0, hdr_len_err});
        stats.overflows    <= sat_add32(stats.overflows,    {31'd0, hdr_ovf});
        stats.pred_ones    <= sat_add32(stats.pred_ones,    {31'd0, hdr_pred});
        stats.events_total <= sat_add32(stats.events_total, {16'd0, hdr_events});
        stats.cycles_last  <= hdr_cycles;
        if (hdr_cycles > stats.cycles_max) stats.cycles_max <= hdr_cycles;
        stats.cycles_sum   <= sat_add64(stats.cycles_sum,   {32'd0, hdr_cycles});
        stats.hist[bin]    <= sat_add32(stats.hist[bin],    32'd1);
      end
    end
  end
endmodule
