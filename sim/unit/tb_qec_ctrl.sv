`include "tb_common.svh"
// tb_qec_ctrl: the qec_core decode FSM. t0 is the syn handshake edge; edges are numbered
// with t0 = eL+1 (eL as in SPEC 5.4). busy_any and odd_any stand in for the qec_reduce outputs. Inputs change
// 1 time unit after an edge (Verilator runs '<=' in an initial block as '=', a race at the edge).
// OVERFLOW comes only from the SPEC 4.4 watchdog ITER_MAX = 2*NEDGE (18 at D = 3, ROUNDS = 1).
// After a growth loop with at least one grow step the FSM pulses rebuild and waits for the
// SPEC 4.6 peel-tree flood to settle before the peel.
module tb_qec_ctrl;
  import qec_pkg::*;
  logic clk = 0; always #5 clk = ~clk;
  logic rst_n = 0, syn_valid = 0, res_ready = 0, busy_any = 0, odd_any = 0;
  logic syn_ready, load, grow, merge, rebuild, peel1, peel2, res_valid, res_overflow;
  logic [15:0] grow_steps;
  int cyc = 0, t0, t_load, t_peel1, t_res, t_grow, t_rebuild, t_free;
  int n_grow, n_merge, n_rebuild, n_peel1, n_peel2;
  int n_merge_g, n_merge_r;                  // merge edges after a grow (S_MERGE), after rebuild (S_REFLOOD)
  logic busy_q = 0;
  qec_ctrl dut (.*);
  always @(posedge clk) begin
    cyc++;
    if (syn_valid && syn_ready) t0 = cyc;
    if (load) t_load = cyc;
    if (merge) begin
      n_merge++;
      if (n_rebuild > 0) n_merge_r++; else if (n_grow > 0) n_merge_g++;
    end
    if (grow) begin t_grow = cyc; n_grow++; end
    if (rebuild) begin t_rebuild = cyc; n_rebuild++; end
    if (peel1) begin t_peel1 = cyc; n_peel1++; end
    if (peel2) n_peel2++;
    if (busy_q && !busy_any) t_free = cyc;      // first edge that samples busy_any = 0 again
    busy_q = busy_any;
    if (res_valid && res_ready) t_res = cyc;
    if (rst_n && ($countones({load, grow, merge, rebuild, peel1, peel2}) > 1)) begin
      $display("FAIL more than one phase strobe at edge %0d", cyc); $fatal(1);
    end
  end
  initial begin #20000 $display("FAIL timeout: the FSM hung"); $fatal(1); end   // whole run: about 330 edges
  task automatic run_shot();
    n_grow = 0; n_merge = 0; n_rebuild = 0; n_peel1 = 0; n_peel2 = 0; n_merge_g = 0; n_merge_r = 0;
    @(posedge clk); #1 syn_valid = 1;
    while (!syn_ready) begin @(posedge clk); #1; end
    @(posedge clk); #1 syn_valid = 0; res_ready = 1;      // syn handshake at that edge
    while (!res_valid) begin @(posedge clk); #1; end
    @(posedge clk); #1 res_ready = 0;                     // result handshake at that edge
  endtask
  initial begin
    repeat (3) @(posedge clk); #1 rst_n = 1; @(posedge clk); #1
    `CHECK_EQ(syn_ready, 1'b1, "idle: syn_ready") `CHECK_EQ(res_valid, 1'b0, "idle: no result")
    `CHECK_EQ(ITER_MAX, 18, "ITER_MAX at D = 3, ROUNDS = 1")

    // empty shot: odd_any = 0, busy_any = 0. No grow step, so no rebuild (the empty-shot timeline holds).
    run_shot();
    `CHECK_EQ(t_load - t0, 1, "S_LOAD one edge after the syn handshake")
    `CHECK_EQ(n_merge, RED_LAT + 1, "S_SETTLE waits RED_LAT edges, then decides")
    `CHECK_EQ(n_merge_g + n_merge_r, 0, "empty shot: no S_MERGE or S_REFLOOD")
    `CHECK_EQ(t_peel1 - t0, 5, "S_PEEL1 at eL+6")
    `CHECK_EQ(t_res - t0, 7, "result handshake at eL+8")
    `CHECK_EQ(n_grow, 0, "no grow") `CHECK_EQ(n_rebuild, 0, "no grow step: no rebuild")
    `CHECK_EQ(n_peel1, 1, "one peel1") `CHECK_EQ(n_peel2, 1, "one peel2")
    `CHECK_EQ(res_overflow, 1'b0, "no overflow") `CHECK_EQ(grow_steps, 16'd0, "0 steps")

    // SPEC 4.4 watchdog: odd never clears, so OVERFLOW after exactly ITER_MAX grow steps
    odd_any = 1; busy_any = 0; run_shot();
    `CHECK_EQ(n_grow, ITER_MAX, "exactly ITER_MAX grow pulses") `CHECK_EQ(grow_steps, 16'(ITER_MAX), "NITER = ITER_MAX")
    `CHECK_EQ(res_overflow, 1'b1, "overflow when a step is needed at NITER = ITER_MAX")
    `CHECK_EQ(n_rebuild, 0, "overflow: no peel tree (SPEC 4.6)")
    `CHECK_EQ(t_peel1 - t_grow, RED_LAT + 2, "watchdog decides RED_LAT + 1 edges after the last grow")
    `CHECK_EQ(t_peel1 - t0, 5 + 4 * ITER_MAX, "4 edges per grow step with no merge")
    `CHECK_EQ(n_merge, ITER_MAX * (RED_LAT + 1) + RED_LAT + 1, "watchdog: merge high in S_SETTLE and every S_MERGE")
    `CHECK_EQ(n_merge_g, ITER_MAX * (RED_LAT + 1), "watchdog: merge high RED_LAT + 1 edges after each grow")

    // a merge that does not settle keeps the FSM waiting: no limit sets OVERFLOW (SPEC 5.3)
    odd_any = 1; busy_any = 1;
    fork
      run_shot();
      begin
        repeat (60) @(posedge clk); #1
        `CHECK_EQ(merge, 1'b1, "still merging") `CHECK_EQ(res_valid, 1'b0, "no result while busy")
        `CHECK_EQ(syn_ready, 1'b0, "not idle while busy")
        `CHECK_EQ(n_grow, 0, "no grow while busy") `CHECK_EQ(n_peel1, 0, "no peel while busy")
        busy_any = 0; odd_any = 0;
      end
    join
    `CHECK_EQ(t_peel1 - t_free, 1, "decides at the first edge with busy_any = 0")
    `CHECK_EQ(res_overflow, 1'b0, "load clears overflow") `CHECK_EQ(grow_steps, 16'd0, "load clears grow_steps")
    `CHECK_EQ(n_rebuild, 0, "no grow step: no rebuild")

    // one grow step, then settled and even. odd_any = 1 during the rebuild flood is not a grow request.
    busy_any = 0; odd_any = 1;
    fork
      run_shot();
      begin
        wait (grow); @(posedge clk); #1 odd_any = 0;
        wait (rebuild); @(posedge clk); #1 odd_any = 1;
        wait (peel1); @(posedge clk); #1 odd_any = 0;
      end
    join
    `CHECK_EQ(n_grow, 1, "one grow step") `CHECK_EQ(grow_steps, 16'd1, "grow_steps 1")
    `CHECK_EQ(res_overflow, 1'b0, "no overflow") `CHECK_EQ(n_rebuild, 1, "one rebuild after growth")
    `CHECK_EQ(t_rebuild - t_grow, RED_LAT + 2, "rebuild after the last merge settles")
    `CHECK_EQ(t_peel1 - t_rebuild, RED_LAT + 2, "peel after the rebuild flood settles")
    `CHECK_EQ(t_peel1 - t0, 13, "one step: 4 edges for grow and merge, 4 for the rebuild flood")
    `CHECK_EQ(n_merge, 3 * (RED_LAT + 1), "one step: merge high in S_SETTLE, S_MERGE and S_REFLOOD")
    `CHECK_EQ(n_merge_g, RED_LAT + 1, "one step: merge high in S_MERGE after the grow")
    `CHECK_EQ(n_merge_r, RED_LAT + 1, "one step: merge high in S_REFLOOD (SPEC 4.6 flood)")

    // the rebuild flood waits for busy_any like a merge
    busy_any = 0; odd_any = 1;
    fork
      run_shot();
      begin
        wait (grow); @(posedge clk); #1 odd_any = 0;
        wait (rebuild); @(posedge clk); #1 busy_any = 1;
        repeat (7) @(posedge clk); #1 busy_any = 0;
      end
    join
    `CHECK_EQ(n_grow, 1, "one grow step") `CHECK_EQ(n_rebuild, 1, "one rebuild")
    `CHECK_EQ(t_peel1 - t_free, 1, "rebuild flood ends at the first edge with busy_any = 0")
    `CHECK_EQ(t_peel1 - t_rebuild > RED_LAT + 2, 1'b1, "rebuild flood waited")
    `CHECK_EQ(n_merge_r, t_peel1 - t_rebuild - 1, "merge high on every edge of the rebuild flood")

    // res_valid holds without res_ready; syn_ready low while not idle
    odd_any = 0; @(posedge clk); #1 syn_valid = 1; @(posedge clk); #1 syn_valid = 0;
    repeat (12) @(posedge clk); #1 `CHECK_EQ(res_valid, 1'b1, "held") `CHECK_EQ(syn_ready, 1'b0, "busy")
    @(posedge clk); #1 res_ready = 1; @(posedge clk); #1 res_ready = 0;      // result handshake at that edge
    `CHECK_EQ(res_valid, 1'b0, "result taken") `CHECK_EQ(syn_ready, 1'b1, "idle again")
    `TB_PASS("tb_qec_ctrl")
  end
endmodule
