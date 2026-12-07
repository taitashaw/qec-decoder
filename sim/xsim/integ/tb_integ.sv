// tb_integ.sv: integrated data path of the ZCU104 block design, the stream path of its cells (XSim).
//   axi_dma_0 MM2S (model) -> mm2s_framer (boards/zcu104/hdl/qec_mm2s_framer.v)
//   -> qec (rtl/qec_axi.v: AXI-Lite registers, s_axis in, m_axis out, irq)
//   -> axi_dma_0 S2MM (model, result sink)
// Instance names follow the block design cells of boards/zcu104/build_bd.tcl (mm2s_framer, qec).
// The host part programs qec over AXI-Lite in the order of sw/qec_host.py run_file (SPEC 2.5).
//
// One MM2S transfer carries K shots, K * BEATS beats, with TLAST only on its last beat (axi_dma_0
// Simple mode, SPEC 1.5), and TVALID gaps between beats. The S2MM sink is armed for
// K * RES_BEATS beats, ends the transfer at TLAST or at that length, and drives a fixed TREADY
// pattern (back-pressure). BATCH_LEN = K, as qec_host.py writes it, so m_axis TLAST is on the
// last beat of result K only (SPEC 5.4).
//
// One difference from qec_host.py: the ENABLE write is CTRL = 0x5 (ENABLE and IRQ_EN) instead of
// 0x1, so the irq row shows STATUS.BATCH_DONE (irq = CTRL.IRQ_EN & STATUS.BATCH_DONE, SPEC 5.4).
//
// Parameters (xelab -generic_top):
//   USE_FRAMER  1: board path. 0: negative control, the MM2S stream goes straight into qec s_axis.
//   K           shots in the one MM2S transfer.
// FR_BEATS is the framer BEATS = ceil_div(NZDET, 64), as build_bd.tcl sets it; checked against
// 0x01C. It comes from the xvlog define INTEG_FR_BEATS (default 1), not from -generic_top: a
// generic_top value that differs from the default renames the XSim top scope (for example
// /\tb_integ(FR_BEATS=2) ), and the wave row paths need /tb_integ.
// Plusargs: SHOTS=<file.dets.b8> NDET=<NZDET> PREFIX=<out prefix>
// Writes <prefix>.res.bin (every S2MM beat, 8 bytes little-endian), <prefix>.pred.01 and
// <prefix>.corr.01 (SPEC 6.4). Prints EVENT <name> <time_ps> lines for the wave views, then
//   USE_FRAMER 1: one "INTEG TB OK ..." line, or INTEG FAIL lines and $fatal
//   USE_FRAMER 0: one "INTEG CONTROL no framer: ..." line
`timescale 1ns / 1ps
`ifndef INTEG_FR_BEATS
`define INTEG_FR_BEATS 1
`endif
module tb_integ;
  parameter int USE_FRAMER = 1;
  parameter int FR_BEATS   = `INTEG_FR_BEATS;
  parameter int K          = 4;

  localparam int unsigned STALL_LIMIT = 200000;  // cycles without a handshake (AXI-Lite, MM2S)
  localparam int unsigned TIMEOUT_CYC = 20000;   // S2MM wait, as the host's DMA timeout
  localparam bit [6:0]    RDY_PAT     = 7'b0110111; // S2MM TREADY per cycle, bit cyc % 7

  // Register offsets (SPEC 1.1, sw/qec_regs.py)
  localparam logic [11:0] CTRL = 12'h000, STATUS = 12'h004, ID = 12'h008, VERSION = 12'h00C;
  localparam logic [11:0] R_D = 12'h010, R_ROUNDS = 12'h014, R_NZDET = 12'h018, R_BEATS = 12'h01C;
  localparam logic [11:0] BATCH_LEN = 12'h020, HIST_SHIFT = 12'h024, CLK_MHZ = 12'h028;
  localparam logic [11:0] RES_BEATS = 12'h02C, NEDGE = 12'h030;
  localparam logic [11:0] SHOTS_IN = 12'h040, SHOTS_DONE = 12'h044, LEN_ERRS = 12'h048;
  localparam logic [11:0] OVERFLOWS = 12'h04C, PRED_ONES = 12'h050, EVENTS_TOTAL = 12'h054;
  localparam logic [11:0] CYCLES_LAST = 12'h058, CYCLES_MAX = 12'h05C;
  localparam logic [11:0] CYCLES_SUM_LO = 12'h060, CYCLES_SUM_HI = 12'h064, HIST0 = 12'h080;
  localparam logic [31:0] CTRL_ENABLE = 32'd1, CTRL_CLEAR = 32'd2, CTRL_IRQ_EN = 32'd4;
  localparam int          HIST_SHIFT_VAL = 4;    // qec_host.py default --hist-shift

  reg         aclk = 1'b0;
  reg         aresetn = 1'b0;
  // AXI-Lite master (PS M_AXI_HPM0_FPD through the SmartConnect on the board)
  reg  [11:0] awaddr = 0;
  reg         awvalid = 0;
  wire        awready;
  reg  [31:0] wdata = 0;
  reg         wvalid = 0;
  wire        wready;
  wire [1:0]  bresp;
  wire        bvalid;
  reg         bready = 0;
  reg  [11:0] araddr = 0;
  reg         arvalid = 0;
  wire        arready;
  wire [31:0] rdata;
  wire [1:0]  rresp;
  wire        rvalid;
  reg         rready = 0;
  // axi_dma_0 M_AXIS_MM2S (DMA model output)
  reg  [63:0] mm2s_tdata = 0;
  reg         mm2s_tvalid = 0;
  reg         mm2s_tlast = 0;
  wire        mm2s_tready;
  // qec s_axis: framer output, or the MM2S stream itself in the control
  wire [63:0] qs_tdata;
  wire        qs_tvalid, qs_tlast, qs_tready;
  // qec m_axis into axi_dma_0 S_AXIS_S2MM (sink model)
  wire [63:0] s2mm_tdata;
  wire [7:0]  s2mm_tkeep;
  wire        s2mm_tlast, s2mm_tvalid;
  reg         s2mm_tready = 0;
  wire        irq;
  longint     cyc = 0;

  always #3.3335 aclk = ~aclk;                     // 150 MHz, as tb_funcsim.sv
  always @(posedge aclk) cyc <= cyc + 1;

  generate
    if (USE_FRAMER != 0) begin : g_fr
      qec_mm2s_framer #(.BEATS(FR_BEATS)) mm2s_framer (
        .aclk(aclk), .aresetn(aresetn),
        .s_axis_tdata(mm2s_tdata), .s_axis_tvalid(mm2s_tvalid), .s_axis_tready(mm2s_tready),
        .s_axis_tlast(mm2s_tlast),
        .m_axis_tdata(qs_tdata), .m_axis_tvalid(qs_tvalid), .m_axis_tready(qs_tready),
        .m_axis_tlast(qs_tlast));
    end else begin : g_bypass
      assign qs_tdata    = mm2s_tdata;
      assign qs_tvalid   = mm2s_tvalid;
      assign qs_tlast    = mm2s_tlast;
      assign mm2s_tready = qs_tready;
    end
  endgenerate

  // The framer has no TKEEP, so the block design ties qec s_axis_tkeep high.
  qec_axi qec (
    .aclk(aclk), .aresetn(aresetn),
    .s_axi_awaddr(awaddr), .s_axi_awprot(3'b000), .s_axi_awvalid(awvalid), .s_axi_awready(awready),
    .s_axi_wdata(wdata), .s_axi_wstrb(4'hF), .s_axi_wvalid(wvalid), .s_axi_wready(wready),
    .s_axi_bresp(bresp), .s_axi_bvalid(bvalid), .s_axi_bready(bready),
    .s_axi_araddr(araddr), .s_axi_arprot(3'b000), .s_axi_arvalid(arvalid), .s_axi_arready(arready),
    .s_axi_rdata(rdata), .s_axi_rresp(rresp), .s_axi_rvalid(rvalid), .s_axi_rready(rready),
    .s_axis_tdata(qs_tdata), .s_axis_tkeep(8'hFF), .s_axis_tlast(qs_tlast),
    .s_axis_tvalid(qs_tvalid), .s_axis_tready(qs_tready),
    .m_axis_tdata(s2mm_tdata), .m_axis_tkeep(s2mm_tkeep), .m_axis_tlast(s2mm_tlast),
    .m_axis_tvalid(s2mm_tvalid), .m_axis_tready(s2mm_tready),
    .irq(irq));

  // ------------------------------------------------------------ wave monitor rows
  // Read-only copies of qec_top state, so the wave views have short stable paths.
  wire [31:0] mon_shots_in    = qec.u_top.stats.shots_in;
  wire [31:0] mon_shots_done  = qec.u_top.stats.shots_done;
  wire        mon_ctrl_enable = qec.u_top.ctrl_enable;
  wire        mon_batch_done  = qec.u_top.status_batch_done;
  wire        mon_err_seen    = qec.u_top.status_err_seen;
  wire        mon_shot_held   = qec.u_top.shot_valid;    // input register holds a shot
  wire        mon_len_err_in  = qec.u_top.shot_len_err;  // LEN_ERR of the held shot
  // Handshake pulses, registered. At every rising edge of aclk each row samples TVALID && TREADY
  // && TLAST of its stream, the same sample the counters below take. So a row goes to 1 at the
  // rising edge that accepts a beat with TLAST and stays 1 for that one clock cycle, until the
  // next rising edge (6.668 ns in the VCD). An accepting edge in the next cycle too keeps it at 1.
  // The row never changes between rising edges. No combinational AND: the framer TLAST rises at
  // the edge that accepts a shot's first beat and the MM2S model drops TVALID at the next falling
  // edge, so with BEATS > 1 and a TVALID gap after that beat the AND is 1 for half a cycle that no
  // rising edge samples.
  logic       mon_dma_tlast_hs  = 1'b0;  // DMA TLAST accepted (by the framer, or qec in the control)
  logic       mon_qec_tlast_hs  = 1'b0;  // shot end accepted by qec s_axis
  logic       mon_s2mm_tlast_hs = 1'b0;  // TLAST beat accepted by S2MM
  always @(posedge aclk) begin
    mon_dma_tlast_hs  <= mm2s_tvalid && mm2s_tready && mm2s_tlast;
    mon_qec_tlast_hs  <= qs_tvalid && qs_tready && qs_tlast;
    mon_s2mm_tlast_hs <= s2mm_tvalid && s2mm_tready && s2mm_tlast;
  end

  int          rb = 2;               // RES_BEATS, read from 0x02C during the identity step
  logic [15:0] mon_dma_beat   = 0;   // index of the MM2S beat on the bus (beats accepted so far)
  logic [15:0] mon_dma_tlasts = 0;   // MM2S beats accepted with TLAST = 1
  logic [15:0] mon_qec_pkts   = 0;   // packets qec s_axis accepted (TLAST handshakes after the framer)
  logic [15:0] mon_qec_beat   = 0;   // beats qec s_axis accepted
  int          tlast_pos_bad  = 0;   // qec s_axis beats whose TLAST is not (beat % BEATS = BEATS - 1)
  logic [15:0] mon_res_num    = 0;   // result number of the S2MM beat on the bus
  logic [7:0]  mon_res_beat   = 0;   // beat of that result on the bus (0 = header)
  logic [7:0]  mon_hdr_seq    = 0;   // SEQ field of the last header beat accepted by S2MM
  logic        mon_hdr_len_err = 0;  // LEN_ERR field of the last header beat accepted by S2MM
  logic        mon_hdr_pred    = 0;  // PRED_OBS0 field of that header
  logic [15:0] mon_hdr_events  = 0;  // NUM_EVENTS field of that header
  logic [31:0] mon_hdr_cycles  = 0;  // CYCLES field of that header

  // ------------------------------------------------------------ event times for the wave views
  longint t_mm2s_first = -1, t_mm2s_last = -1, t_out_first = -1, t_out_last = -1, t_irq = -1;
  int     n_irq_rise = 0;
  function automatic longint now_ps();
    return longint'($realtime * 1000.0 + 0.5);
  endfunction
  task automatic ev(input string name, input longint tps);
    $display("EVENT %s %0d", name, tps);
  endtask

  // ------------------------------------------------------------ S2MM sink (axi_dma_0 S2MM model)
  bit          s2mm_armed = 0;
  bit          s2mm_done = 0;
  int          s2mm_want = 0;        // beats armed (S2MM length / 8)
  logic [63:0] s2mm_data[$];
  bit          s2mm_lastq[$];
  bit          tkeep_bad = 0;
  bit          mm2s_done = 0;

  always @(negedge aclk)
    s2mm_tready <= s2mm_armed && !s2mm_done && RDY_PAT[int'(cyc % 7)];

  always @(posedge aclk) begin
    if (mm2s_tvalid && mm2s_tready) begin
      if (t_mm2s_first < 0) begin t_mm2s_first = now_ps(); ev("mm2s_first", t_mm2s_first); end
      if (mm2s_tlast) begin t_mm2s_last = now_ps(); ev("mm2s_last", t_mm2s_last); end
      mon_dma_beat <= mon_dma_beat + 16'd1;
      if (mm2s_tlast) mon_dma_tlasts <= mon_dma_tlasts + 16'd1;
    end
    if (qs_tvalid && qs_tready && qs_tlast) begin
      ev($sformatf("qec_tlast_%0d", mon_qec_pkts), now_ps());
      mon_qec_pkts <= mon_qec_pkts + 16'd1;
    end
    if (qs_tvalid && qs_tready) begin
      // board path: a shot end on beat BEATS - 1 of every shot, and on no other beat (SPEC 2.2)
      if (qs_tlast != ((int'(mon_qec_beat) % FR_BEATS) == FR_BEATS - 1)) tlast_pos_bad++;
      mon_qec_beat <= mon_qec_beat + 16'd1;
    end
    if (s2mm_tvalid && s2mm_tready) begin
      if (t_out_first < 0) begin t_out_first = now_ps(); ev("out_first", t_out_first); end
      if (mon_res_beat == 8'd0) begin
        ev($sformatf("hdr_%0d", mon_res_num), now_ps());
        mon_hdr_seq     <= s2mm_tdata[31:24];
        mon_hdr_len_err <= s2mm_tdata[1];
        mon_hdr_pred    <= s2mm_tdata[0];
        mon_hdr_events  <= s2mm_tdata[23:8];
        mon_hdr_cycles  <= s2mm_tdata[63:32];
      end
      if (int'(mon_res_beat) == rb - 1) begin
        mon_res_beat <= 8'd0;
        mon_res_num  <= mon_res_num + 16'd1;
      end else begin
        mon_res_beat <= mon_res_beat + 8'd1;
      end
      s2mm_data.push_back(s2mm_tdata);
      s2mm_lastq.push_back(s2mm_tlast);
      if (s2mm_tkeep !== 8'hFF) tkeep_bad = 1;
      if (s2mm_tlast || s2mm_data.size() >= s2mm_want) begin
        s2mm_done = 1;
        t_out_last = now_ps();
        ev("out_last", t_out_last);
      end
    end
  end

  always @(posedge irq) begin
    n_irq_rise++;
    if (t_irq < 0) begin t_irq = now_ps(); ev("irq_rise", t_irq); end
  end

  // ------------------------------------------------------------ AXI-Lite master (as tb_funcsim.sv)
  // Inputs change at the falling edge; a handshake seen at a falling edge completes at the next
  // rising edge.
  task automatic axi_write(input logic [11:0] a, input logic [31:0] d);
    bit aw_hs, w_hs, b_hs;
    int unsigned wait_n;
    @(negedge aclk);
    awaddr = a; awvalid = 1; wdata = d; wvalid = 1; bready = 1;
    wait_n = 0;
    forever begin
      #0.1;
      aw_hs = awvalid && awready;
      w_hs  = wvalid && wready;
      b_hs  = bvalid && bready;
      if (b_hs && bresp != 2'b00) $fatal(1, "BRESP not OKAY");
      if (++wait_n > STALL_LIMIT) $fatal(1, "AXI-Lite write 0x%03h timeout", a);
      @(negedge aclk);
      if (aw_hs) awvalid = 0;
      if (w_hs)  wvalid = 0;
      if (b_hs)  break;
    end
    bready = 0;
  endtask

  task automatic axi_read(input logic [11:0] a, output logic [31:0] d);
    bit ar_hs, r_hs;
    int unsigned wait_n;
    @(negedge aclk);
    araddr = a; arvalid = 1; rready = 1;
    wait_n = 0;
    forever begin
      #0.1;
      ar_hs = arvalid && arready;
      r_hs  = rvalid && rready;
      if (r_hs) begin
        if (rresp != 2'b00) $fatal(1, "RRESP not OKAY");
        d = rdata;
      end
      if (++wait_n > STALL_LIMIT) $fatal(1, "AXI-Lite read 0x%03h timeout", a);
      @(negedge aclk);
      if (ar_hs) arvalid = 0;
      if (r_hs)  break;
    end
    rready = 0;
  endtask

  // qec_host.py write_ctrl: CLEAR only with ENABLE = 0 before and in the write (SPEC 1.2).
  task automatic write_ctrl(input logic [31:0] v);
    logic [31:0] c;
    if (v & CTRL_CLEAR) begin
      axi_read(CTRL, c);
      if ((v & CTRL_ENABLE) || (c & CTRL_ENABLE))
        $fatal(1, "CTRL write 0x%0h: CLEAR only while ENABLE = 0 (SPEC 1.2)", v);
    end
    axi_write(CTRL, v);
  endtask

  // qec_host.py _wait_idle: poll STATUS until BUSY = 0.
  task automatic wait_idle();
    logic [31:0] s;
    int n;
    n = 0;
    do begin
      axi_read(STATUS, s);
      if (++n > 10000) $fatal(1, "STATUS.BUSY still 1 after %0d reads", n);
    end while (s[0]);
  endtask

  // ------------------------------------------------------------ MM2S (axi_dma_0 MM2S model)
  byte unsigned dets[];      // every shot of the b8 file, back to back
  int           nbytes;      // bytes per shot, (NDET + 7) / 8

  // TVALID low for gap_before(w) cycles before beat w.
  function automatic int gap_before(input int w);
    case (w % 5)
      1:       return 2;
      3:       return 3;
      4:       return 1;
      default: return 0;
    endcase
  endfunction

  // One Simple-mode transfer of nb beats: the shots packed by the byte copy rule of SPEC 2.2
  // (qec_stream.pack_shots), TLAST on beat nb - 1 only.
  task automatic mm2s_send(input int nb);
    bit hs;
    int unsigned wait_n;
    int n, b;
    for (int w = 0; w < nb; w++) begin
      @(negedge aclk);
      if (gap_before(w) > 0) begin
        mm2s_tvalid = 0; mm2s_tlast = 0; mm2s_tdata = '0;
        repeat (gap_before(w)) @(negedge aclk);
      end
      n = w / FR_BEATS;
      b = w % FR_BEATS;
      mm2s_tdata = '0;
      for (int p = 8 * b; p < nbytes && p < 8 * b + 8; p++)
        mm2s_tdata[8 * (p % 8) +: 8] = dets[n * nbytes + p];
      mm2s_tlast  = (w == nb - 1);
      mm2s_tvalid = 1;
      wait_n = 0;
      forever begin
        #0.1;
        hs = mm2s_tvalid && mm2s_tready;
        if (hs) break;
        if (++wait_n > STALL_LIMIT) $fatal(1, "MM2S timeout at beat %0d", w);
        @(negedge aclk);
      end
    end
    @(negedge aclk);
    mm2s_tvalid = 0;
    mm2s_tlast  = 0;
    mm2s_tdata  = '0;
    mm2s_done   = 1;
  endtask

  // ------------------------------------------------------------ checks
  int nfail = 0;
  task automatic fail(input string msg);
    nfail++;
    $display("INTEG FAIL: %s", msg);
  endtask

  function automatic int popcount_shot(input int n, input int ndet);
    int c;
    c = 0;
    for (int zd = 0; zd < ndet; zd++) c += dets[n * nbytes + zd / 8][zd % 8];
    return c;
  endfunction

  initial begin
    string shots_path, prefix, line;
    int fd, fp, fc, fr, c, ndet, avail, wait_n, nres, nres_full, sum_pred, sum_events, hist_sum;
    int hist_top, max_bin;
    logic [31:0] id, ver, r_d, r_rounds, r_nzdet, r_beats, r_rbeats, r_nedge, r_clk, v, st;
    logic [31:0] c_shots_in, c_shots_done, c_len_errs, c_overflows, c_pred_ones, c_events_total;
    logic [31:0] c_cycles_last, c_cycles_max, c_cycles_sum_lo, c_cycles_sum_hi;
    logic [31:0] hist [16];
    longint unsigned cyc_sum, cnt_sum;
    int unsigned cyc_max, cyc_last;
    bit          pred [];
    int unsigned cycles [];
    bit          corr [][];
    bit          tlast_ok, defect;
    logic [63:0] h;
    byte unsigned buf_q[$];

    if (!$value$plusargs("SHOTS=%s", shots_path)) $fatal(1, "missing +SHOTS");
    if (!$value$plusargs("NDET=%d", ndet))        $fatal(1, "missing +NDET");
    if (!$value$plusargs("PREFIX=%s", prefix))    $fatal(1, "missing +PREFIX");
    nbytes = (ndet + 7) / 8;

    fd = $fopen(shots_path, "rb");
    if (fd == 0) $fatal(1, "cannot open %s", shots_path);
    // One $fgetc per statement (XSim 2025.2, see tb_funcsim.sv).
    forever begin
      c = $fgetc(fd);
      if (c == -1) break;
      buf_q.push_back(c[7:0]);
    end
    $fclose(fd);
    if (nbytes <= 0 || buf_q.size() % nbytes != 0)
      $fatal(1, "%s: bad .dets.b8 size %0d for NBYTES %0d", shots_path, buf_q.size(), nbytes);
    avail = buf_q.size() / nbytes;
    if (avail < K) $fatal(1, "%s has %0d shots, K is %0d", shots_path, avail, K);
    dets = new[buf_q.size()];
    foreach (buf_q[i]) dets[i] = buf_q[i];

    repeat (16) @(negedge aclk);
    aresetn = 1;
    ev("aresetn_rise", now_ps());
    repeat (4) @(negedge aclk);

    // 2. identity (qec_host.py check_identity, then D and ROUNDS again)
    axi_read(ID, id);
    axi_read(VERSION, ver);
    axi_read(R_D, r_d);
    axi_read(R_ROUNDS, r_rounds);
    axi_read(R_NZDET, r_nzdet);
    axi_read(R_BEATS, r_beats);
    axi_read(RES_BEATS, r_rbeats);
    axi_read(NEDGE, r_nedge);
    axi_read(CLK_MHZ, r_clk);
    axi_read(R_D, v);
    axi_read(R_ROUNDS, v);
    $display("IDENTITY ID 0x%08h VERSION 0x%08h d%0d_r%0d NZDET %0d BEATS %0d RES_BEATS %0d NEDGE %0d CLK_MHZ %0d",
             id, ver, r_d, r_rounds, r_nzdet, r_beats, r_rbeats, r_nedge, r_clk);
    if (id != 32'h5145_4344)     $fatal(1, "ID 0x%08h", id);
    if (ver != 32'h0001_0000)    $fatal(1, "VERSION 0x%08h", ver);
    if (r_nzdet != ndet)         $fatal(1, "NDET %0d does not match NZDET %0d", ndet, r_nzdet);
    if (r_beats != (ndet + 63) / 64) $fatal(1, "BEATS %0d expected %0d", r_beats, (ndet + 63) / 64);
    if (r_beats != FR_BEATS)     $fatal(1, "register BEATS %0d does not match framer BEATS %0d", r_beats, FR_BEATS);
    if (r_rbeats != 1 + (r_nedge + 63) / 64) $fatal(1, "RES_BEATS %0d NEDGE %0d", r_rbeats, r_nedge);
    rb = r_rbeats;
    pred   = new[K];
    cycles = new[K];
    corr   = new[K];
    foreach (corr[i]) corr[i] = new[r_nedge];

    // 4. stop, clear, set the histogram width
    write_ctrl(32'd0);
    wait_idle();
    axi_write(HIST_SHIFT, HIST_SHIFT_VAL);
    write_ctrl(CTRL_CLEAR);
    axi_write(STATUS, 32'h6);                        // W1C BATCH_DONE and ERR_SEEN

    // 5. one batch of K shots: BATCH_LEN, ENABLE, arm S2MM, start MM2S, wait for both
    write_ctrl(32'd0);
    wait_idle();
    axi_write(BATCH_LEN, K);
    ev("enable_wr", now_ps());
    write_ctrl(CTRL_ENABLE | CTRL_IRQ_EN);
    s2mm_want  = K * rb;
    s2mm_armed = 1;
    fork
      mm2s_send(K * FR_BEATS);
    join_none
    wait_n = 0;
    while (!(mm2s_done && s2mm_done) && wait_n < TIMEOUT_CYC) begin
      @(negedge aclk);
      wait_n++;
    end
    @(negedge aclk);
    s2mm_armed = 0;

    // 6. counters
    ev("ctrl_off", now_ps());
    write_ctrl(32'd0);
    wait_idle();
    axi_read(SHOTS_IN, c_shots_in);
    axi_read(SHOTS_DONE, c_shots_done);
    axi_read(LEN_ERRS, c_len_errs);
    axi_read(OVERFLOWS, c_overflows);
    axi_read(PRED_ONES, c_pred_ones);
    axi_read(EVENTS_TOTAL, c_events_total);
    axi_read(CYCLES_LAST, c_cycles_last);
    axi_read(CYCLES_MAX, c_cycles_max);
    axi_read(CYCLES_SUM_LO, c_cycles_sum_lo);
    axi_read(CYCLES_SUM_HI, c_cycles_sum_hi);
    for (int k = 0; k < 16; k++) axi_read(HIST0 + 12'(4 * k), hist[k]);
    axi_read(STATUS, st);
    $display("COUNTERS SHOTS_IN %0d SHOTS_DONE %0d LEN_ERRS %0d OVERFLOWS %0d PRED_ONES %0d EVENTS_TOTAL %0d",
             c_shots_in, c_shots_done, c_len_errs, c_overflows, c_pred_ones,
             c_events_total);
    $display("COUNTERS CYCLES_LAST %0d CYCLES_MAX %0d CYCLES_SUM %0d STATUS 0x%0h",
             c_cycles_last, c_cycles_max, {c_cycles_sum_hi, c_cycles_sum_lo}, st);

    // Results as S2MM received them.
    nres_full = s2mm_data.size() / rb;
    nres = (s2mm_data.size() + rb - 1) / rb;
    sum_pred = 0;
    sum_events = 0;
    cyc_sum = 0;
    cyc_max = 0;
    cyc_last = 0;
    for (int n = 0; n < nres_full && n < K; n++) begin
      h = s2mm_data[n * rb];
      pred[n]   = h[0];
      cycles[n] = h[63:32];
      $display("RESULT %0d header 0x%016h PRED_OBS0 %0d LEN_ERR %0d OVERFLOW %0d NUM_EVENTS %0d SEQ %0d CYCLES %0d",
               n, h, h[0], h[1], h[2], h[23:8], h[31:24], h[63:32]);
      for (int i = 1; i < rb; i++)
        for (int bt = 0; bt < 64; bt++) begin
          int e;
          e = 64 * (i - 1) + bt;
          if (e < r_nedge) corr[n][e] = s2mm_data[n * rb + i][bt];
          else if (s2mm_data[n * rb + i][bt] && USE_FRAMER != 0)
            fail($sformatf("result %0d: edge padding bit %0d set", n, e));
        end
      sum_pred   += h[0];
      sum_events += h[23:8];
      cyc_sum    += h[63:32];
      if (h[63:32] > cyc_max) cyc_max = h[63:32];
      cyc_last = h[63:32];
    end
    tlast_ok = 1;
    foreach (s2mm_lastq[j]) if (s2mm_lastq[j] != (j == K * rb - 1)) tlast_ok = 0;

    // <prefix>.res.bin, .pred.01, .corr.01 (SPEC 6.4)
    fp = $fopen({prefix, ".pred.01"}, "w");
    fc = $fopen({prefix, ".corr.01"}, "w");
    fr = $fopen({prefix, ".res.bin"}, "wb");
    if (fp == 0 || fc == 0 || fr == 0) $fatal(1, "cannot write %s.*", prefix);
    foreach (s2mm_data[j])
      for (int k = 0; k < 8; k++) $fwrite(fr, "%c", s2mm_data[j][8 * k +: 8]);
    for (int n = 0; n < nres_full && n < K; n++) begin
      $fdisplay(fp, "%0d", pred[n]);
      line = "";
      for (int e = 0; e < r_nedge; e++) line = {line, corr[n][e] ? "1" : "0"};
      $fdisplay(fc, "%s", line);
    end
    $fclose(fp);
    $fclose(fc);
    $fclose(fr);

    if (USE_FRAMER == 0) begin
      // Negative control: report what qec_top did with one K-shot packet.
      h = (s2mm_data.size() > 0) ? s2mm_data[0] : 64'd0;
      defect = (nres_full < K) || (c_len_errs != 0);
      $display("INTEG CONTROL no framer: one MM2S transfer of %0d shots (%0d beats, DMA TLAST on beat %0d only) reached qec_top as %0d packet(s); %0d result(s) of %0d, first header 0x%016h (LEN_ERR %0d, NUM_EVENTS %0d, SEQ %0d); S2MM got %0d of %0d bytes, TLAST seen %0d, mm2s_done %0d, waited %0d cycles; SHOTS_IN %0d SHOTS_DONE %0d LEN_ERRS %0d STATUS.ERR_SEEN %0d; defect shown %0d",
               K, K * FR_BEATS, K * FR_BEATS - 1, mon_qec_pkts, nres, K, h, h[1], h[23:8], h[31:24],
               s2mm_data.size() * 8, K * rb * 8, (s2mm_lastq.size() > 0) ? s2mm_lastq[$] : 0,
               mm2s_done, wait_n, c_shots_in, c_shots_done, c_len_errs, st[2], defect);
      $finish;
    end

    // Board path checks.
    if (!mm2s_done) fail("MM2S transfer did not finish");
    if (!s2mm_done) fail($sformatf("S2MM not done after %0d cycles", wait_n));
    if (s2mm_data.size() != K * rb)
      fail($sformatf("S2MM got %0d bytes, expected %0d", s2mm_data.size() * 8, K * rb * 8));
    if (mon_dma_tlasts != 1) fail($sformatf("DMA TLAST count %0d, expected 1", mon_dma_tlasts));
    if (mon_dma_beat != K * FR_BEATS) fail($sformatf("MM2S beats %0d, expected %0d", mon_dma_beat, K * FR_BEATS));
    if (mon_qec_pkts != K) fail($sformatf("qec s_axis packets %0d, expected %0d", mon_qec_pkts, K));
    if (mon_qec_beat != K * FR_BEATS) fail($sformatf("qec s_axis beats %0d, expected %0d", mon_qec_beat, K * FR_BEATS));
    if (tlast_pos_bad != 0)
      fail($sformatf("%0d qec s_axis beat(s) with TLAST off beat BEATS - 1 of a shot", tlast_pos_bad));
    if (!tlast_ok) fail("m_axis TLAST not on the last beat of result K only (SPEC 5.4, BATCH_LEN = K)");
    if (tkeep_bad) fail("m_axis TKEEP not 0xFF");
    for (int n = 0; n < nres_full && n < K; n++) begin
      h = s2mm_data[n * rb];
      if (h[31:24] != 8'(n))  fail($sformatf("result %0d: SEQ %0d", n, h[31:24]));
      if (h[1])               fail($sformatf("result %0d: LEN_ERR", n));
      if (h[2])               fail($sformatf("result %0d: OVERFLOW", n));
      if (h[7:3] != 0)        fail($sformatf("result %0d: reserved bits 0x%0h", n, h[7:3]));
      if (h[23:8] != popcount_shot(n, ndet))
        fail($sformatf("result %0d: NUM_EVENTS %0d, popcount %0d", n, h[23:8], popcount_shot(n, ndet)));
    end
    if (n_irq_rise != 1) fail($sformatf("irq rose %0d times, expected 1", n_irq_rise));
    if (t_irq != t_out_last) fail($sformatf("irq rose at %0d ps, S2MM TLAST beat at %0d ps", t_irq, t_out_last));
    if (irq !== 1'b0) fail("irq still 1 after CTRL = 0");
    if (s2mm_tvalid !== 1'b0) fail("m_axis TVALID 1 after the batch: an extra result");
    if (st[0] || !st[1] || st[2]) fail($sformatf("STATUS 0x%0h after the batch, expected 0x2", st));
    // SPEC 1.4 consistency
    hist_sum = 0;
    hist_top = 0;
    foreach (hist[k]) begin
      hist_sum += hist[k];
      if (hist[k] != 0) hist_top = k;
    end
    max_bin = ((cyc_max >> HIST_SHIFT_VAL) > 15) ? 15 : int'(cyc_max >> HIST_SHIFT_VAL);
    cnt_sum = {c_cycles_sum_hi, c_cycles_sum_lo};
    if (c_shots_in != K || c_shots_done != K)
      fail($sformatf("SHOTS_IN %0d SHOTS_DONE %0d, expected %0d", c_shots_in, c_shots_done, K));
    if (c_len_errs != 0)  fail($sformatf("LEN_ERRS %0d", c_len_errs));
    if (c_overflows != 0) fail($sformatf("OVERFLOWS %0d", c_overflows));
    if (c_pred_ones != sum_pred)      fail("PRED_ONES differs from the headers");
    if (c_events_total != sum_events) fail("EVENTS_TOTAL differs from the headers");
    if (c_cycles_last != cyc_last)    fail("CYCLES_LAST differs from the last header");
    if (c_cycles_max != cyc_max)      fail("CYCLES_MAX differs from the headers");
    if (cnt_sum != cyc_sum)                fail("CYCLES_SUM differs from the headers");
    if (hist_sum != K)                     fail($sformatf("HIST sum %0d", hist_sum));
    if (hist_top != max_bin || hist[max_bin] == 0) fail("CYCLES_MAX bin rule (SPEC 1.4)");

    if (nfail != 0) $fatal(1, "INTEG FAIL: %0d check(s) failed", nfail);
    $display("INTEG TB OK d%0d_r%0d: K %0d shots in one MM2S transfer of %0d beats, DMA TLAST %0d time(s), qec_top saw %0d packets of %0d beat(s) (TLAST on beat %0d of each shot); %0d results of %0d beats, SEQ 0 to %0d, LEN_ERR 0, OVERFLOW 0, m_axis TLAST on the last beat of result %0d only; irq rose once at the S2MM TLAST beat (%0d ps); counters SHOTS_IN %0d SHOTS_DONE %0d consistent",
             r_d, r_rounds, K, K * FR_BEATS, mon_dma_tlasts, mon_qec_pkts, FR_BEATS, FR_BEATS - 1, nres_full, rb, K - 1, K, t_irq,
             c_shots_in, c_shots_done);
    $finish;
  end
endmodule
