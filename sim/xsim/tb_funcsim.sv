// tb_funcsim.sv: XSim host for the post-route functional netlist of qec_top.
// Same shot runner as sim/tb_qec.cpp (SPEC sections 2 and 5), written in
// SystemVerilog so the Vivado netlist (UNISIM primitives) can be simulated.
//   xsim ... -testplusarg SHOTS=<file.b8> -testplusarg NDET=<n>
//            -testplusarg PREFIX=<out_prefix> [-testplusarg NSHOTS=<n>]
// NDET is NZDET (SPEC 0.2): Z detectors per shot, 4 for d = 3, ROUNDS = 1.
// Writes <prefix>.res.bin, <prefix>.pred.01, <prefix>.corr.01 and <prefix>.json (SPEC 6.4).
// run_funcsim.sh adds the JSON keys a testbench cannot compute (invariant_fail, dets_file,
// dets_sha256, res_sha256, time_pst).
`timescale 1ns / 1ps
module tb_funcsim;
  localparam int unsigned STALL_LIMIT = 200000;   // cycles without a handshake

  reg         aclk = 1'b0;
  reg         aresetn = 1'b0;
  reg  [11:0] awaddr = 0;
  reg         awvalid = 0;
  wire        awready;
  reg  [31:0] wdata = 0;
  reg  [3:0]  wstrb = 4'hF;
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
  reg  [63:0] s_tdata = 0;
  reg         s_tlast = 0;
  reg         s_tvalid = 0;
  wire        s_tready;
  wire [63:0] m_tdata;
  wire [7:0]  m_tkeep;
  wire        m_tlast;
  wire        m_tvalid;
  reg         m_tready = 0;
  wire        irq;
  longint     cyc = 0;

  always #3.3335 aclk = ~aclk;
  always @(posedge aclk) cyc <= cyc + 1;

  qec_top dut (
    .aclk(aclk), .aresetn(aresetn),
    .s_axi_awaddr(awaddr), .s_axi_awprot(3'b000), .s_axi_awvalid(awvalid), .s_axi_awready(awready),
    .s_axi_wdata(wdata), .s_axi_wstrb(wstrb), .s_axi_wvalid(wvalid), .s_axi_wready(wready),
    .s_axi_bresp(bresp), .s_axi_bvalid(bvalid), .s_axi_bready(bready),
    .s_axi_araddr(araddr), .s_axi_arprot(3'b000), .s_axi_arvalid(arvalid), .s_axi_arready(arready),
    .s_axi_rdata(rdata), .s_axi_rresp(rresp), .s_axi_rvalid(rvalid), .s_axi_rready(rready),
    .s_axis_tdata(s_tdata), .s_axis_tkeep(8'hFF), .s_axis_tlast(s_tlast),
    .s_axis_tvalid(s_tvalid), .s_axis_tready(s_tready),
    .m_axis_tdata(m_tdata), .m_axis_tkeep(m_tkeep), .m_axis_tlast(m_tlast),
    .m_axis_tvalid(m_tvalid), .m_axis_tready(m_tready),
    .irq(irq));

  // Shot data and build constants, set in the initial block below.
  byte unsigned dets[];      // every shot of the b8 file, back to back
  int           nbytes;      // bytes per shot, (NDET + 7) / 8
  int           in_beats;    // ceil_div(NDET, 64)
  int           nedge;       // NEDGE register (SPEC 3)
  bit           corr[];      // correction edges of the last recv_result
  bit [63:0]    hdr;         // header beat of the last recv_result
  int           fr;          // <prefix>.res.bin, every result beat as received

  // Inputs change at the falling edge; a handshake seen at a falling edge
  // completes at the next rising edge.
  task automatic axi_write(input logic [11:0] a, input logic [31:0] d);
    bit aw_hs, w_hs, b_hs;
    @(negedge aclk);
    awaddr = a; awvalid = 1; wdata = d; wvalid = 1; bready = 1;
    forever begin
      #0.1;
      aw_hs = awvalid && awready;
      w_hs  = wvalid && wready;
      b_hs  = bvalid && bready;
      if (b_hs && bresp != 2'b00) $fatal(1, "BRESP not OKAY");
      @(negedge aclk);
      if (aw_hs) awvalid = 0;
      if (w_hs)  wvalid = 0;
      if (b_hs)  break;
    end
    bready = 0;
  endtask

  task automatic axi_read(input logic [11:0] a, output logic [31:0] d);
    bit ar_hs, r_hs;
    @(negedge aclk);
    araddr = a; arvalid = 1; rready = 1;
    forever begin
      #0.1;
      ar_hs = arvalid && arready;
      r_hs  = rvalid && rready;
      if (r_hs) begin
        if (rresp != 2'b00) $fatal(1, "RRESP not OKAY");
        d = rdata;
      end
      @(negedge aclk);
      if (ar_hs) arvalid = 0;
      if (r_hs)  break;
    end
    rready = 0;
  endtask

  // Shot n as one packet (SPEC 0.6): byte p of the shot in TDATA[8*(p%8)+7 : 8*(p%8)]
  // of beat p / 8, zero padding, TLAST on the last beat only.
  task automatic send_shot(input int n);
    bit hs;
    int unsigned wait_n;
    for (int w = 0; w < in_beats; w++) begin
      @(negedge aclk);
      s_tdata = '0;
      for (int p = 8 * w; p < nbytes && p < 8 * w + 8; p++)
        s_tdata[8 * (p % 8) +: 8] = dets[n * nbytes + p];
      s_tlast = (w == in_beats - 1);
      s_tvalid = 1;
      wait_n = 0;
      forever begin
        #0.1;
        hs = s_tvalid && s_tready;
        if (hs) break;
        if (++wait_n > STALL_LIMIT) $fatal(1, "s_axis timeout at shot %0d beat %0d", n, w);
        @(negedge aclk);
      end
    end
    @(negedge aclk);
    s_tvalid = 0;
    s_tlast = 0;
  endtask

  // One result (SPEC 5.4, BATCH_LEN = 1): header beat, then ceil_div(NEDGE, 64) edge
  // beats, TLAST on the last beat only, TKEEP 8'hFF on every beat.
  task automatic recv_result(output bit pred, output int unsigned cycles);
    bit hs;
    int unsigned wait_n;
    int nbeats;
    bit [63:0] data;
    nbeats = 1 + (nedge + 63) / 64;
    for (int i = 0; i < nbeats; i++) begin
      @(negedge aclk);
      m_tready = 1;
      wait_n = 0;
      forever begin
        #0.1;
        hs = m_tvalid && m_tready;
        if (hs) break;
        if (++wait_n > STALL_LIMIT) $fatal(1, "m_axis timeout at result beat %0d", i);
        @(negedge aclk);
      end
      data = m_tdata;
      // SPEC 6.4: beat as 8 bytes, little-endian.
      for (int k = 0; k < 8; k++) $fwrite(fr, "%c", data[8 * k +: 8]);
      if (m_tkeep !== 8'hFF) $fatal(1, "m_axis TKEEP not 0xFF at beat %0d", i);
      if (m_tlast !== (i == nbeats - 1)) $fatal(1, "m_axis TLAST wrong at beat %0d", i);
      if (i == 0) hdr = data;
      else
        for (int b = 0; b < 64; b++) begin
          int e;
          e = 64 * (i - 1) + b;
          if (e < nedge) corr[e] = data[b];
          else if (data[b]) $fatal(1, "edge padding bit %0d set", e);
        end
    end
    @(negedge aclk);
    m_tready = 0;
    pred = hdr[0];
    cycles = hdr[63:32];
  endtask

  initial begin
    string shots_path, prefix, line, cyc_list;
    int fd, fp, fc, fj, c, ndet, nshots, avail, len_err, overflow;
    logic [31:0] id, r_d, r_rounds, r_nzdet, r_nedge, r_clk;
    bit pred;
    int unsigned cycles, cyc_max;
    longint unsigned cyc_sum;
    real cyc_mean;
    byte unsigned buf_q[$];
    if (!$value$plusargs("SHOTS=%s", shots_path)) $fatal(1, "missing +SHOTS");
    if (!$value$plusargs("NDET=%d", ndet))        $fatal(1, "missing +NDET");
    if (!$value$plusargs("PREFIX=%s", prefix))    $fatal(1, "missing +PREFIX");
    nbytes = (ndet + 7) / 8;
    in_beats = (ndet + 63) / 64;

    fd = $fopen(shots_path, "rb");
    if (fd == 0) $fatal(1, "cannot open %s", shots_path);
    // One $fgetc per statement: XSim 2025.2 reads 0 for every byte when the call sits in
    // the while condition, while ((c = $fgetc(fd)) != -1).
    forever begin
      c = $fgetc(fd);
      if (c == -1) break;
      buf_q.push_back(c[7:0]);
    end
    $fclose(fd);
    if (nbytes <= 0 || buf_q.size() % nbytes != 0)
      $fatal(1, "%s: bad .dets.b8 size %0d for NBYTES %0d", shots_path, buf_q.size(), nbytes);
    dets = new[buf_q.size()];
    foreach (buf_q[i]) dets[i] = buf_q[i];
    avail = buf_q.size() / nbytes;
    nshots = avail;
    if ($value$plusargs("NSHOTS=%d", nshots) && (nshots < 0 || nshots > avail))
      $fatal(1, "NSHOTS %0d out of range, file has %0d shots", nshots, avail);

    repeat (16) @(negedge aclk);
    aresetn = 1;
    repeat (4) @(negedge aclk);
    axi_read(12'h008, id);
    if (id == 32'h5145_4344) $display("ID 0x%08h ok", id);
    else                     $display("ID 0x%08h MISMATCH", id);
    axi_read(12'h010, r_d);
    axi_read(12'h014, r_rounds);
    axi_read(12'h018, r_nzdet);
    axi_read(12'h030, r_nedge);
    axi_read(12'h028, r_clk);
    if (r_nzdet != ndet)
      $fatal(1, "NDET %0d does not match build NZDET %0d (d%0d_r%0d)", ndet, r_nzdet, r_d, r_rounds);
    nedge = r_nedge;
    corr = new[nedge];

    // Start rule (SPEC 1.1, 1.2): BATCH_LEN = 1 while ENABLE = 0, then ENABLE once.
    axi_write(12'h020, 32'd1);
    axi_write(12'h000, 32'd1);

    fp = $fopen({prefix, ".pred.01"}, "w");
    fc = $fopen({prefix, ".corr.01"}, "w");
    fr = $fopen({prefix, ".res.bin"}, "wb");
    if (fp == 0 || fc == 0 || fr == 0) $fatal(1, "cannot write %s.*", prefix);
    cyc_list = "";
    cyc_max = 0;
    cyc_sum = 0;
    len_err = 0;
    overflow = 0;
    for (int n = 0; n < nshots; n++) begin
      send_shot(n);
      recv_result(pred, cycles);
      if (hdr[1]) begin $display("LEN_ERR shot %0d: header 0x%016h", n, hdr); len_err++; end
      if (hdr[2]) begin $display("OVERFLOW shot %0d: header 0x%016h", n, hdr); overflow++; end
      $fdisplay(fp, "%0d", pred);
      line = "";
      for (int e = 0; e < nedge; e++) line = {line, corr[e] ? "1" : "0"};
      $fdisplay(fc, "%s", line);
      cyc_list = {cyc_list, (n == 0) ? "" : ", ", $sformatf("%0d", cycles)};
      if (cycles > cyc_max) cyc_max = cycles;
      cyc_sum += cycles;
    end
    $fclose(fp);
    $fclose(fc);
    $fclose(fr);
    cyc_mean = (nshots == 0) ? 0.0 : real'(cyc_sum) / real'(nshots);
    axi_write(12'h000, 32'd0);

    fj = $fopen({prefix, ".json"}, "w");
    if (fj == 0) $fatal(1, "cannot write %s.json", prefix);
    // One literal format per call: XSim prints a concatenated format string as a number.
    $fwrite(fj, "{\"tool\": \"xsim_gate\", \"source\": \"xsim\", \"d\": %0d, \"rounds\": %0d, ",
            r_d, r_rounds);
    $fwrite(fj, "\"num_det\": %0d, \"num_edges\": %0d, \"shots\": %0d, \"id\": \"0x%08h\", ",
            ndet, nedge, nshots, id);
    $fwrite(fj, "\"clk_mhz\": %0d, \"cycles\": [%s], \"cycles_max\": %0d, \"cycles_mean\": %.3f, ",
            r_clk, cyc_list, cyc_max, cyc_mean);
    $fdisplay(fj, "\"len_err\": %0d, \"overflow\": %0d}", len_err, overflow);
    $fclose(fj);
    if (len_err != 0 || overflow != 0)
      $fatal(1, "%0d LEN_ERR and %0d OVERFLOW results", len_err, overflow);
    $display("SHOTS %0d done, %0d cycles simulated", nshots, cyc);
    $finish;
  end
endmodule
