// qec_edge: one decoding-graph edge. Holds s[e] (support in half edges), gives full(e), and holds the
// correction bit c[e]. Written from SPEC.md only (SPEC 4.3, 4.4 step 4, 4.6).
//
// BND = 1: the upper endpoint is the boundary vertex B. Its cid is the constant 0 and act(B) = 0
// (SPEC 4.1, 4.4), so the v_* inputs are ignored here even though qec_core also ties them to 0.
// The parameter name BND (fixed by the plan interface) hides qec_pkg::BND (-1, the graph file marker),
// which this module does not use.
/* verilator lint_off VARHIDDEN */
module qec_edge import qec_pkg::*; #(parameter bit BND = 1'b0) (
  input  logic clk, rst_n, load, grow, peel,
  input  logic u_odd, v_odd,                  // act of the endpoint's cluster (odd and cid != 0)
  input  logic [IDW-1:0] u_cid, v_cid,        // BND = 1: v_cid tied 0 (boundary ID)
  input  logic u_child, v_child,              // that endpoint's peel parent edge is this edge
  input  logic u_st_odd, v_st_odd,            // that endpoint's subtree parity st (SPEC 4.6)
  output logic full, output logic corr);
/* verilator lint_on VARHIDDEN */

  logic [1:0]     s;                          // 0, 1 or 2 half edges (SPEC 4.3)
  logic [IDW-1:0] v_id;
  logic           v_act, v_peel;
  logic [2:0]     s_sum;
  logic [1:0]     s_next;

  assign v_id   = BND ? '0 : v_cid;
  assign v_act  = BND ? 1'b0 : v_odd;
  assign v_peel = BND ? 1'b0 : (v_child & v_st_odd);

  assign full = (s == 2'd2);

  // SPEC 4.4 step 4: s = min(2, s + act(u) + act(v)) when s < 2 and cid(u) != cid(v), else keep s.
  assign s_sum  = {1'b0, s} + {2'b0, u_odd} + {2'b0, v_act};
  assign s_next = (full || u_cid == v_id) ? s : ((s_sum >= 3'd2) ? 2'd2 : s_sum[1:0]);

  always_ff @(posedge clk) begin
    if (!rst_n || load) begin
      s    <= 2'd0;
      corr <= 1'b0;
    end else begin
      if (grow) s <= s_next;
      // SPEC 4.6: c[pe(x)] = st(x); an edge that is not full is never a tree edge.
      if (peel) corr <= full & ((u_child & u_st_odd) | v_peel);
    end
  end
endmodule
