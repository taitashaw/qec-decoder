// qec_ctrl: the qec_core decode FSM. Written from SPEC.md only.
// Sequences one shot: load, the SPEC 4.4 growth loop (merge until settled, stop test, watchdog,
// grow), the SPEC 4.6 peel-tree rebuild, the two peel cycles and the result handshake.
// busy_any and odd_any come from qec_reduce, RED_LAT edges old. After entering a merge-type state
// the FSM waits RED_LAT edges, so its first decision (RED_LAT + 1 edges after entry) sees the
// array state right after entry. It then decides on every edge until busy_any = 0.
// res_overflow is set only by the SPEC 4.4 step (3) watchdog: a grow step is needed and
// NITER == ITER_MAX. No other limit sets it (SPEC 5.3). A merge that never settles keeps the
// FSM waiting.
module qec_ctrl import qec_pkg::*; (
  input  logic        clk, rst_n,
  input  logic        syn_valid,
  output logic        syn_ready,
  output logic        load, grow, merge, rebuild, peel1, peel2,
  input  logic        busy_any, odd_any,       // qec_reduce outputs, RED_LAT edges old
  output logic        res_valid,
  input  logic        res_ready,
  output logic        res_overflow,
  output logic [15:0] grow_steps               // NITER of SPEC 4.4, debug only
);
  typedef enum logic [3:0] {
    S_IDLE,      // wait for a shot
    S_LOAD,      // 1 cycle: PEs and edges load the syndrome
    S_SETTLE,    // merge after load, then the first stop test
    S_GROW,      // 1 cycle: SPEC 4.4 step (4)
    S_MERGE,     // merge after a grow step, then the stop test
    S_REBUILD,   // 1 cycle: PEs reset cid to key and parent to root (SPEC 4.6)
    S_REFLOOD,   // peel-tree flood and st convergecast until settled
    S_PEEL1,
    S_PEEL2,
    S_DONE       // result valid until res_ready
  } state_t;

  localparam int WW = $clog2(RED_LAT + 1);

  if (ITER_MAX > 16'hFFFF) begin : g_steps_width
    $error("qec_ctrl: grow_steps cannot hold ITER_MAX = %0d", ITER_MAX);
  end

  state_t        state;
  logic [WW-1:0] wait_cnt;
  logic          decide;

  assign decide = (wait_cnt == '0);

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      state        <= S_IDLE;
      wait_cnt     <= '0;
      grow_steps   <= '0;
      res_overflow <= 1'b0;
    end else begin
      if (wait_cnt != '0) wait_cnt <= wait_cnt - 1'b1;
      unique case (state)
        S_IDLE: if (syn_valid) state <= S_LOAD;
        S_LOAD: begin
          grow_steps   <= '0;
          res_overflow <= 1'b0;
          wait_cnt     <= WW'(RED_LAT);
          state        <= S_SETTLE;
        end
        S_SETTLE, S_MERGE: if (decide && !busy_any) begin
          if (!odd_any) begin
            // stop test passed. With no grow step no edge is full: the load state is the tree.
            state <= (grow_steps == '0) ? S_PEEL1 : S_REBUILD;
          end else if (grow_steps == 16'(ITER_MAX)) begin
            res_overflow <= 1'b1;                 // SPEC 4.4 step (3); no peel tree (SPEC 4.6)
            state        <= S_PEEL1;
          end else begin
            state <= S_GROW;
          end
        end
        S_GROW: begin
          grow_steps <= grow_steps + 16'd1;
          wait_cnt   <= WW'(RED_LAT);
          state      <= S_MERGE;
        end
        S_REBUILD: begin
          wait_cnt <= WW'(RED_LAT);
          state    <= S_REFLOOD;
        end
        S_REFLOOD: if (decide && !busy_any) state <= S_PEEL1;
        S_PEEL1:   state <= S_PEEL2;
        S_PEEL2:   state <= S_DONE;
        S_DONE:    if (res_ready) state <= S_IDLE;
        default:   state <= S_IDLE;
      endcase
    end
  end

  assign syn_ready = (state == S_IDLE);
  assign load      = (state == S_LOAD);
  assign grow      = (state == S_GROW);
  assign merge     = (state == S_SETTLE) || (state == S_MERGE) || (state == S_REFLOOD);
  assign rebuild   = (state == S_REBUILD);
  assign peel1     = (state == S_PEEL1);
  assign peel2     = (state == S_PEEL2);
  assign res_valid = (state == S_DONE);
endmodule
