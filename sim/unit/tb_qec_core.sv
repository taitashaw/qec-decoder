`include "tb_common.svh"
// tb_qec_core: the whole decoder core (PE array, edges, reductions, FSM, observable register).
// Hand cases use the d = 3 graph of SPEC 3.7 and the exact values of SPEC 4.10. Sweeps check
// invariant I1 (the syndrome of the correction equals the input), I5 (no overflow), I6
// (PRED_OBS0 = obs of the correction) and the distance property (every single-edge fault is
// corrected without logical error), all computed here from the qec_pkg graph functions.
// Inputs change 1 time unit after an edge (Verilator runs '<=' in an initial block as '=', a race
// at the edge). lat = result handshake edge minus syn handshake edge (7 for an empty shot).
// Exact latencies with grow steps (worked by hand from the qec_ctrl, qec_pe and qec_reduce update
// rules): every merge-type state decides RED_LAT + 1 edges after the first edge with the array
// settled; a shot with grow steps adds the SPEC 4.6 rebuild and its flood. t01 and t02: 23, t04: 25.
// After the syn handshake the testbench drives a different vector on syn: the core must decode
// the copy it took at the handshake.
module tb_qec_core;
  import qec_pkg::*;
  localparam int TMO = 100000;               // cycles a decode may take before the run fails
  logic clk = 0; always #5 clk = ~clk;
  logic rst_n = 0, syn_valid = 0, res_ready = 0;
  logic [NZDET-1:0] syn = '0;
  logic syn_ready, res_valid, res_obs0, res_overflow;
  logic [NEDGE-1:0] res_edges;
  logic [15:0] res_grow_steps;
  int cyc = 0, t0 = 0, t_res = 0, lat;
  qec_core dut (.*);
  always @(posedge clk) begin
    cyc++;
    if (syn_valid && syn_ready) t0 = cyc;
    if (res_valid && res_ready) t_res = cyc;
  end

  task automatic decode(input logic [NZDET-1:0] s);
    int n;
    @(posedge clk); #1 syn = s; syn_valid = 1;
    while (!syn_ready) begin @(posedge clk); #1; end
    @(posedge clk); #1 syn_valid = 0; syn = ~s; res_ready = 1;   // syn handshake at that edge
    n = 0;
    while (!res_valid) begin
      @(posedge clk); #1; n++;
      if (n > TMO) begin $display("FAIL timeout: the core hung on syn 0x%0h", s); $fatal(1); end
    end
    @(posedge clk); #1 res_ready = 0;                             // result handshake at that edge
    lat = t_res - t0;
  endtask

  function automatic logic [NZDET-1:0] syn_of(input logic [NEDGE-1:0] c);
    syn_of = '0;
    for (int e = 0; e < NEDGE; e++) if (c[e]) begin
      int u, v;
      u = edge_u(e); v = edge_v(e);
      syn_of[u] = ~syn_of[u]; if (v != BND) syn_of[v] = ~syn_of[v];
    end
  endfunction
  function automatic logic obs_of(input logic [NEDGE-1:0] c);
    obs_of = 0; for (int e = 0; e < NEDGE; e++) if (c[e]) obs_of ^= edge_obs(e);
  endfunction

  // SPEC 4.10, D = 3 mode A: c as integer, PRED_OBS0 and NITER for syn = 0 to 15.
  int unsigned a_c[16]   = '{0, 64, 1, 8, 128, 192, 16, 193, 4, 68, 5, 12, 32, 96, 133, 40};
  bit          a_obs[16] = '{0, 0, 1, 0, 0, 0, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0};
  int unsigned a_it[16]  = '{0, 2, 2, 1, 2, 2, 1, 2, 2, 2, 2, 2, 1, 2, 2, 1};
  // SPEC 4.10, D = 3 mode B: defects as a zd vector, corrected edges, PRED_OBS0, NITER.
  logic [15:0] b_syn[5] = '{16'h0022, 16'h0020, 16'h000F, 16'h2000, 16'h2002};
  logic [63:0] b_c[5]   = '{64'h1 << 10, 64'h1 << 13, 64'h28, 64'h1 << 39, (64'h1 << 39) | 64'h1};
  bit          b_obs[5] = '{0, 1, 0, 1, 0};
  int unsigned b_it[5]  = '{1, 2, 1, 2, 2};

  logic [NEDGE-1:0] one;
  int t05;
  initial begin
    repeat (3) @(posedge clk); #1 rst_n = 1;
    if (D == 3 && ROUNDS == 1) begin
      decode(NZDET'(4'b0000)); `CHECK_EQ(res_edges, NEDGE'(9'h000), "t00 corr") `CHECK_EQ(res_obs0, 1'b0, "t00 obs")
      `CHECK_EQ(res_grow_steps, 16'd0, "t00 steps") `CHECK_EQ(lat, 7, "t00 core latency = 7")
      decode(NZDET'(4'b0110)); `CHECK_EQ(res_edges, NEDGE'(9'h010), "t01 bulk q4: edge 4") `CHECK_EQ(res_obs0, 1'b0, "t01 obs")
      `CHECK_EQ(res_grow_steps, 16'd1, "t01 one step") `CHECK_EQ(lat, 23, "t01 core latency (1 step + rebuild)")
      decode(NZDET'(4'b1000)); `CHECK_EQ(res_edges, NEDGE'(9'h004), "t02 boundary q2: edge 2") `CHECK_EQ(res_obs0, 1'b1, "t02 obs")
      `CHECK_EQ(res_grow_steps, 16'd2, "t02 two steps") `CHECK_EQ(lat, 23, "t02 core latency (2 steps + rebuild)")
      decode(NZDET'(4'b0010)); `CHECK_EQ(res_edges, NEDGE'(9'h001), "t04 lone Z1: tie to edge 0 (SPEC 4.10)")
      `CHECK_EQ(res_obs0, 1'b1, "t04 obs") `CHECK_EQ(res_grow_steps, 16'd2, "t04 two steps")
      `CHECK_EQ(lat, 25, "t04 core latency (2 steps + rebuild, depth 2)")
      for (int s = 0; s < 16; s++) begin
        decode(NZDET'(4'(s)));
        `CHECK_EQ(res_edges, NEDGE'(9'(a_c[s])), $sformatf("SPEC 4.10 mode A syn %0d: corrected edges", s))
        `CHECK_EQ(res_obs0, a_obs[s], $sformatf("SPEC 4.10 mode A syn %0d: PRED_OBS0", s))
        `CHECK_EQ(res_grow_steps, 16'(a_it[s]), $sformatf("SPEC 4.10 mode A syn %0d: NITER", s))
      end
    end
    if (D == 3 && ROUNDS == 3) begin
      decode(NZDET'(16'h0110));                                     // zd 4 and 8: measurement error on Z0, round 1
      t05 = -1; for (int e = 0; e < NEDGE; e++) if (edge_u(e) == 4 && edge_v(e) == 8) t05 = e;
      `CHECK_EQ(t05 >= 0, 1'b1, "time edge 4-8 exists")
      one = '0; one[t05] = 1'b1;
      `CHECK_EQ(res_edges, one, "t05 corr = time edge 4-8") `CHECK_EQ(res_obs0, 1'b0, "t05 obs")
      `CHECK_EQ(res_grow_steps, 16'd1, "t05 one step")
      for (int i = 0; i < 5; i++) begin
        decode(NZDET'(b_syn[i]));
        `CHECK_EQ(res_edges, NEDGE'(b_c[i]), $sformatf("SPEC 4.10 mode B row %0d: corrected edges", i))
        `CHECK_EQ(res_obs0, b_obs[i], $sformatf("SPEC 4.10 mode B row %0d: PRED_OBS0", i))
        `CHECK_EQ(res_grow_steps, 16'(b_it[i]), $sformatf("SPEC 4.10 mode B row %0d: NITER", i))
      end
    end
    // d5_r1 defects {0, 1, 2, 7}: the d = 5 case that tells the rebuilt peel tree (SPEC 4.6)
    // from leftover merge parents (SPEC 4.12), which no d = 3 syndrome does. Expected values from
    // model/qec_model.py decode: c = {5, 17, 20, 21}, PRED_OBS0 = 0, NITER = 4.
    if (D == 5 && ROUNDS == 1) begin
      decode(NZDET'(12'h087));
      `CHECK_EQ(res_edges, NEDGE'(25'h0320020), "d5 {0,1,2,7}: c = {5, 17, 20, 21}")
      `CHECK_EQ(res_obs0, 1'b0, "d5 {0,1,2,7}: obs 0") `CHECK_EQ(res_overflow, 1'b0, "d5 {0,1,2,7}: no overflow")
    end
    // every single-edge fault is corrected without logical error (distance >= 3)
    for (int e = 0; e < NEDGE; e++) begin
      one = '0; one[e] = 1'b1; decode(syn_of(one));
      `CHECK_EQ(syn_of(res_edges), syn_of(one), "invariant, single fault")
      `CHECK_EQ(res_obs0, edge_obs(e), "single fault: no logical error")
      `CHECK_EQ(res_obs0, obs_of(res_edges), "PRED_OBS0 = obs of corr")
      `CHECK_EQ(res_overflow, 1'b0, "single fault: no overflow")
    end
    // every syndrome when NZDET <= 16: invariant, no overflow
    if (NZDET <= 16) for (int s = 0; s < (1 << NZDET); s++) begin
      decode(NZDET'(s));
      `CHECK_EQ(syn_of(res_edges), NZDET'(s), "invariant, all syndromes")
      `CHECK_EQ(res_overflow, 1'b0, "no overflow") `CHECK_EQ(res_obs0, obs_of(res_edges), "obs of corr")
    end
    `TB_PASS("tb_qec_core")
  end
endmodule
