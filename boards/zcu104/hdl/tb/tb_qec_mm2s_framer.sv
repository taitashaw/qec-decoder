// Unit test of qec_mm2s_framer (verilator --binary --timing -GBEATS=<n>).
// Each transfer of L beats carries TLAST only on its last input beat, as axi_dma_0 sends it.
// Expected output TLAST on beat i of a transfer: (i % BEATS == BEATS - 1) or (i == L - 1).
// Every transfer starts at count 0, so beat i sits at count i % BEATS.
// Short transfers of 2 * BEATS + e beats, e = 1 .. BEATS-1, end a shot at every count
// 0 .. BEATS-2. An aligned transfer follows each one, so the count must clear on the input TLAST.
// Stalls check that the count only moves on a handshake (TVALID and TREADY both high):
//   - TREADY held low for several cycles with TVALID high, at every count of a shot,
//     including the mid-shot counts (1 .. BEATS-2 when BEATS >= 3, count 1 when BEATS = 2);
//   - TVALID held low for 1 to 3 cycles with TREADY high, before every count of a shot;
//   - TREADY held low for 3 cycles with TVALID high on the beat of each short transfer that
//     carries the input TLAST, so the output TLAST must hold while TREADY is low there too;
//   - a random section: per-cycle random TVALID and TREADY, plus random holds and gaps.
// Random numbers come from a bench-local xorshift32 with the fixed seed 12345, so every
// run applies the same stalls. TVALID never drops before its handshake (AXI4-Stream rule).
// The PASS or FAIL line prints the stall cycles the bench applied.
`timescale 1ns / 1ps
module tb_qec_mm2s_framer;
  parameter integer BEATS = 1;
  reg         aclk = 0;
  reg         aresetn = 0;
  reg  [63:0] s_tdata = 0;
  reg         s_tvalid = 0;
  reg         s_tlast = 0;
  wire        s_tready;
  wire [63:0] m_tdata;
  wire        m_tvalid;
  wire        m_tlast;
  reg         m_tready = 0;

  qec_mm2s_framer #(.BEATS(BEATS)) dut (
    .aclk(aclk), .aresetn(aresetn),
    .s_axis_tdata(s_tdata), .s_axis_tvalid(s_tvalid), .s_axis_tready(s_tready),
    .s_axis_tlast(s_tlast),
    .m_axis_tdata(m_tdata), .m_axis_tvalid(m_tvalid), .m_axis_tready(m_tready),
    .m_axis_tlast(m_tlast));

  initial forever #5 aclk = ~aclk;

  integer checks = 0, fails = 0, ntlast = 0;

  // stall counters, over all transfers
  integer st_vlow = 0;      // cycles with TVALID low
  integer st_vlow_rhi = 0;  // cycles with TVALID low and TREADY high
  integer st_rlow = 0;      // cycles with TREADY low and TVALID high (a beat waits)
  integer st_rlow_mid = 0;  // the same, at a mid-shot count
  integer st_mid_holds = 0; // TREADY-low holds of 2 or more cycles that start at a mid-shot count
  integer st_gaps = 0;      // TVALID-low stretches with TREADY high
  integer st_rand = 0;      // stall cycles inside the random section

  task automatic chk(input bit ok, input string what);
    checks++;
    if (!ok) begin
      fails++;
      if (fails <= 20) $display("FAIL %s", what);
    end
  endtask

  // bench-local xorshift32, fixed seed: the same sequence on every run
  reg [31:0] rng = 32'd12345;
  function automatic integer rnd(input integer n);  // uniform in 0 .. n-1
    rng = rng ^ (rng << 13);
    rng = rng ^ (rng >> 17);
    rng = rng ^ (rng << 5);
    return integer'(rng % 32'(n));
  endfunction

  function automatic bit is_mid(input integer c);
    return (BEATS >= 3) ? (c >= 1 && c <= BEATS - 2) : (BEATS == 2 && c == 1);
  endfunction

  // One clock cycle at beat i of a transfer of len beats. Drives TVALID = v and TREADY = r,
  // checks the pass-through and, while TVALID is high, the TLAST value. hs = handshake.
  task automatic cyc(input bit v, input bit r, input integer i, input integer len,
                     input integer tag, output bit hs);
    bit exp;
    s_tvalid = v;
    m_tready = r;
    s_tdata  = {tag[31:0], i[31:0]};
    s_tlast  = (i == len - 1);
    if (!v) st_vlow++;
    if (!v && r) st_vlow_rhi++;
    if (v && !r) begin
      st_rlow++;
      if (is_mid(i % BEATS)) st_rlow_mid++;
    end
    #1;
    chk(m_tvalid == s_tvalid && s_tready == m_tready && m_tdata == s_tdata,
        $sformatf("pass-through t%0d beat %0d", tag, i));
    if (v) begin
      // TLAST is checked on every cycle the beat is offered, so it must hold while TREADY is low
      exp = (i % BEATS == BEATS - 1) || (i == len - 1);
      chk(m_tlast == exp, $sformatf("BEATS %0d transfer %0d len %0d beat %0d tready %0d: tlast %0d expected %0d",
                                    BEATS, tag, len, i, r, m_tlast, exp));
    end
    hs = v && r;
    if (hs && m_tlast) ntlast++;
    @(posedge aclk);
    #1;
  endtask

  // One transfer of len beats.
  // stall:    random TVALID and TREADY per cycle, plus random TREADY-low holds of 2 to 6 cycles
  //           and random TVALID-low stretches of 1 to 5 cycles with TREADY high.
  // hold_pos: when >= 0, each beat at count hold_pos waits hold_n cycles with TVALID high, TREADY low.
  // gap_pos:  when >= 0, TVALID stays low for gap_n cycles with TREADY high before each beat at count gap_pos.
  task automatic xfer(input integer len, input integer tag, input bit stall,
                      input integer hold_pos, input integer hold_n,
                      input integer gap_pos, input integer gap_n);
    integer i, h, hn, gn;
    bit hs, v, r, offered;
    i = 0;
    while (i < len) begin
      gn = (i % BEATS == gap_pos) ? gap_n : 0;
      hn = (i % BEATS == hold_pos) ? hold_n : 0;
      if (stall && gn == 0 && rnd(8) == 0) gn = 1 + rnd(5);
      if (stall && hn == 0 && rnd(8) == 0) hn = 2 + rnd(5);
      if (gn > 0) st_gaps++;
      for (h = 0; h < gn; h++) begin
        cyc(0, 1, i, len, tag, hs);
        if (stall) st_rand++;
      end
      if (hn >= 2 && is_mid(i % BEATS)) st_mid_holds++;
      for (h = 0; h < hn; h++) begin
        cyc(1, 0, i, len, tag, hs);
        if (stall) st_rand++;
      end
      offered = (hn > 0);
      hs = 0;
      while (!hs) begin
        // once offered, TVALID stays high until the handshake
        v = offered ? 1'b1 : (stall ? (rnd(3) != 0) : 1'b1);
        r = stall ? (rnd(3) != 0) : 1'b1;
        if (stall && !(v && r)) st_rand++;
        cyc(v, r, i, len, tag, hs);
        if (v) offered = 1;
      end
      i++;
    end
    s_tvalid = 0;
    s_tlast  = 0;
  endtask

  integer k, n0, p, g, e;
  bit hs0;
  initial begin
    repeat (3) @(posedge aclk);
    #1 aresetn = 1;
    // (a) k shots in one transfer, no stalls: k TLASTs
    for (k = 1; k <= 5; k++) begin
      n0 = ntlast;
      xfer(k * BEATS, k, 0, -1, 0, -1, 0);
      chk(ntlast - n0 == k, $sformatf("k %0d shots gave %0d TLASTs", k, ntlast - n0));
    end
    // (c) TREADY low for 3 to 6 cycles with TVALID high at count p of every shot:
    //     count 0, every mid-shot count and the last count
    for (p = 0; p < BEATS; p++) begin
      n0 = ntlast;
      xfer(3 * BEATS, 500 + p, 0, p, 3 + p % 4, -1, 0);
      chk(ntlast - n0 == 3, $sformatf("TREADY hold at count %0d gave %0d TLASTs", p, ntlast - n0));
    end
    // TVALID low for 1, 2 and 3 cycles with TREADY high before count p of every shot
    for (p = 0; p < BEATS; p++) begin
      for (g = 1; g <= 3; g++) begin
        n0 = ntlast;
        xfer(3 * BEATS, 600 + 4 * p + g, 0, -1, 0, p, g);
        chk(ntlast - n0 == 3, $sformatf("TVALID gap of %0d at count %0d gave %0d TLASTs", g, p, ntlast - n0));
      end
    end
    // 64 shots with random stalls on both sides
    n0 = ntlast;
    xfer(64 * BEATS, 100, 1, -1, 0, -1, 0);
    chk(ntlast - n0 == 64, $sformatf("64 stalled shots gave %0d TLASTs", ntlast - n0));
    // (b) a transfer that ends mid-shot closes the short shot; the next transfer starts at 0.
    //     The short shot has e beats, so the input TLAST comes at count e - 1, for every e.
    //     Each beat at count e - 1, the input TLAST beat among them, waits 3 cycles with
    //     TREADY low, so an output TLAST that drops while TREADY is low fails at every BEATS of 2 or more.
    if (BEATS > 1) begin
      for (e = 1; e < BEATS; e++) begin
        n0 = ntlast;
        xfer(2 * BEATS + e, 200 + 2 * e, 1, e - 1, 3, -1, 0);
        chk(ntlast - n0 == 3, $sformatf("short transfer ending at count %0d gave %0d TLASTs", e - 1, ntlast - n0));
        n0 = ntlast;
        xfer(3 * BEATS, 201 + 2 * e, 1, -1, 0, -1, 0);
        chk(ntlast - n0 == 3, $sformatf("aligned after short ending at count %0d gave %0d TLASTs", e - 1, ntlast - n0));
      end
    end
    // reset in the middle of a shot returns the count to 0
    if (BEATS > 1) begin
      cyc(1, 1, 0, 2 * BEATS, 299, hs0);
      chk(hs0, "reset test: first beat handshake");
      s_tvalid = 0;
      aresetn = 0;
      @(posedge aclk);
      #1 aresetn = 1;
      n0 = ntlast;
      xfer(2 * BEATS, 300, 0, -1, 0, -1, 0);
      chk(ntlast - n0 == 2, $sformatf("after reset gave %0d TLASTs", ntlast - n0));
    end
    // TREADY low with TVALID high holds the count for BEATS + 3 cycles at count 0
    n0 = ntlast;
    xfer(BEATS, 400, 0, 0, BEATS + 3, -1, 0);
    chk(ntlast - n0 == 1, $sformatf("after held TREADY gave %0d TLASTs", ntlast - n0));
    // the stalls really happened
    chk(st_vlow_rhi > 0, "no TVALID-low cycle with TREADY high was applied");
    chk(st_rlow > 0, "no TREADY-low cycle with TVALID high was applied");
    chk(st_gaps > 0, "no TVALID gap was applied");
    chk(st_rand > 0, "the random section applied no stall");
    if (BEATS >= 2) begin
      chk(st_rlow_mid > 0, "no mid-shot TREADY-low cycle was applied");
      chk(st_mid_holds > 0, "no mid-shot TREADY-low hold was applied");
    end
    if (fails == 0)
      $display("PASS tb_qec_mm2s_framer BEATS=%0d checks=%0d tvalid_low=%0d tvalid_low_tready_high=%0d tready_low=%0d tready_low_mid=%0d mid_holds=%0d tvalid_gaps=%0d random_stalls=%0d",
               BEATS, checks, st_vlow, st_vlow_rhi, st_rlow, st_rlow_mid, st_mid_holds, st_gaps, st_rand);
    else
      $display("FAIL tb_qec_mm2s_framer BEATS=%0d fails=%0d checks=%0d tvalid_low=%0d tvalid_low_tready_high=%0d tready_low=%0d tready_low_mid=%0d mid_holds=%0d tvalid_gaps=%0d random_stalls=%0d",
               BEATS, fails, checks, st_vlow, st_vlow_rhi, st_rlow, st_rlow_mid, st_mid_holds, st_gaps, st_rand);
    $finish;
  end
endmodule
