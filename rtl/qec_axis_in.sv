// qec_axis_in: syndrome input framer (SPEC 0.6, 2.2, 5.2, 5.3).
// Written from SPEC.md only.
//
// One shot is one s_axis packet framed by TLAST. Beat w < BEATS fills shot_syn[64w +: 64]; TDATA bits at
// zd >= NZDET are dropped. shot_events is the popcount of the kept bits (NUM_EVENTS, SPEC 5.4).
// At the TLAST handshake (edge eL) the shot is stored: shot_stamp = cyc_now, shot_valid = 1 from the edge
// after eL until shot_ready. A packet whose TLAST is not on beat BEATS - 1 gives shot_len_err = 1 with
// shot_syn = 0 and shot_events = 0 (SPEC 5.3: longer packets are accepted and dropped until TLAST).
// shot_syn is the one input holding register of qec_top (plan B3.A item 3): it is written only while
// shot_valid = 0, because s_axis_tready = 0 while a shot is held.
// CLEAR contract: clear (clear_pulse from qec_axil) changes nothing in this module. SPEC 1.1 acts on CLEAR
// only when STATUS.BUSY = 0, and then the beat counter is already 0, so the SPEC 5.3 restart after a CLEAR
// needs no logic. clear_pulse comes one cycle after the CTRL write, so a shot may have started by then: a
// pulse that lands while a shot is part way in leaves its framing, beats and syndrome alone, and a beat
// accepted on the pulse edge is beat 0 as for any idle beat.
module qec_axis_in import qec_pkg::*; (
  input  logic clk, rst_n, clear, enable,
  input  logic [63:0] s_axis_tdata, input logic s_axis_tlast, s_axis_tvalid, output logic s_axis_tready,
  input  logic [63:0] cyc_now,
  output logic shot_valid, input logic shot_ready,
  output logic [NZDET-1:0] shot_syn, output logic shot_len_err,
  output logic [15:0] shot_events, output logic [63:0] shot_stamp,
  output logic in_tlast_hs, output logic busy);

  localparam int CW = $clog2(BEATS + 1);                 // beat counter 0 to BEATS (BEATS = past the end)
  localparam int LASTN = NZDET - 64*(BEATS - 1);         // kept bits in beat BEATS - 1 (1 to 64)
  localparam logic [63:0] LAST_MASK = (LASTN == 64) ? {64{1'b1}} : ((64'd1 << LASTN) - 64'd1);

  function automatic logic [6:0] popcount64(logic [63:0] x);
    logic [6:0] n;
    n = '0;
    for (int b = 0; b < 64; b++) n = n + {6'd0, x[b]};
    return n;
  endfunction

  logic [CW-1:0] cnt;      // beats of the current packet accepted so far, saturates at BEATS
  logic          unused_clear; // clear is not used (CLEAR contract above)
  logic          started;  // 0 after a reset edge: TREADY = 0 during reset and on the first edge after (SPEC 5.2)
  logic          part;     // a shot is part way in
  logic          hs;
  logic [63:0]   kept;     // TDATA with the bits at zd >= NZDET cleared

  assign unused_clear  = clear;                          // see the CLEAR contract above
  assign part          = (cnt != '0);
  assign s_axis_tready = rst_n && started && !shot_valid && (enable || part);
  assign hs            = s_axis_tvalid && s_axis_tready;
  assign in_tlast_hs   = hs && s_axis_tlast;
  assign busy          = part || shot_valid;
  assign kept          = (cnt == CW'(BEATS - 1)) ? (s_axis_tdata & LAST_MASK) : s_axis_tdata;

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      started    <= 1'b0;
      cnt        <= '0;
      shot_valid <= 1'b0;
    end else begin
      started <= 1'b1;
      if (shot_valid && shot_ready) shot_valid <= 1'b0;
      if (hs) begin
        // syndrome bits of beat cnt (no write past the end of a long packet)
        for (int b = 0; b < BEATS; b++)
          if (cnt == CW'(b))
            for (int k = 0; k < 64; k++)
              if (64*b + k < NZDET) shot_syn[64*b + k] <= s_axis_tdata[k];
        if (cnt == '0)                shot_events <= {9'd0, popcount64(kept)};
        else if (cnt < CW'(BEATS))    shot_events <= shot_events + {9'd0, popcount64(kept)};
        if (s_axis_tlast) begin
          cnt          <= '0;
          shot_valid   <= 1'b1;
          shot_stamp   <= cyc_now;
          shot_len_err <= (cnt != CW'(BEATS - 1));
          if (cnt != CW'(BEATS - 1)) begin
            shot_syn    <= '0;
            shot_events <= '0;
          end
        end else begin
          cnt <= (cnt == CW'(BEATS)) ? cnt : cnt + 1'b1;
        end
      end
    end
  end
endmodule
