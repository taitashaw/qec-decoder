// qec_core: the decoder core (SPEC 4, ports SPEC 5.3). Written from SPEC.md only.
// Wiring only: one qec_pe per real vertex (g_pe[v], key v + 1), one qec_edge per graph edge
// (g_edge[e]), the busy and odd OR trees (qec_reduce), the FSM (qec_ctrl), the syndrome copy and
// the observable register. No algorithm logic lives here.
//
// Port k of vertex v is its k-th incident edge in increasing edge index (vert_edge, vert_port),
// read from the qec_pkg PORTS table, which one pass over the edges fills.
// A port with no edge shows nothing (nb_* = 0). A boundary port shows the vertex B: full from the
// edge, cid 0, odd 0, st_odd 0, child 0 (SPEC 4.1, 4.5).
//
// syn is copied at the shot handshake. The PEs load it on load, and again on rebuild (SPEC 4.6
// peel-tree rebuild: cid = key, parent = root, st_odd = m); the edges load only on load, so they
// keep their growth through the rebuild.
// peel1: edges latch c[e]. peel2: res_obs0 latches the XOR of obs(e) over c (OBS_LAT = 1).
// OVERFLOW = 1: the edges skip the peel and keep c = 0 from the load, so res_edges = 0 and
// res_obs0 = 0 (SPEC 4.7). res_edges and res_obs0 hold until the next shot loads.
module qec_core import qec_pkg::*; (
  input  logic             clk, rst_n,
  input  logic [NZDET-1:0] syn,
  input  logic             syn_valid,
  output logic             syn_ready,
  output logic             res_valid,
  input  logic             res_ready,
  output logic             res_obs0,
  output logic [NEDGE-1:0] res_edges,
  output logic             res_overflow,
  output logic [15:0]      res_grow_steps     // NITER of SPEC 4.4, debug only; qec_top leaves it open
);
  // OBS_MASK[e] = obs(e) (SPEC 3.3)
  function automatic logic [NEDGE-1:0] obs_mask();
    obs_mask = '0;
    for (int e = 0; e < NEDGE; e++) obs_mask[e] = edge_obs(e);
  endfunction
  localparam logic [NEDGE-1:0] OBS_MASK = obs_mask();

  logic load, grow, merge, rebuild, peel1, peel2, busy_any, odd_any, pe_load, peel;
  logic [NZDET-1:0] syn_q;
  logic [NZDET-1:0] pe_odd, pe_st, pe_busy;
  logic [IDW-1:0]    pe_cid   [NZDET];
  logic [MAXDEG-1:0] pe_par1h [NZDET];
  /* verilator lint_off UNUSEDSIGNAL */
  logic [PKW-1:0]    pe_parent [NZDET];       // the PE's parent port; the edges use pe_par1h
  /* verilator lint_on UNUSEDSIGNAL */
  logic [NEDGE-1:0]  e_full;

  always_ff @(posedge clk)
    if (syn_valid && syn_ready) syn_q <= syn;

  assign pe_load = load | rebuild;
  assign peel    = peel1 & ~res_overflow;

  for (genvar v = 0; v < NZDET; v++) begin : g_pe
    logic [MAXDEG-1:0]           nb_full, nb_odd, nb_child, nb_st_odd;
    logic [MAXDEG-1:0][IDW-1:0]  nb_cid;
    for (genvar k = 0; k < MAXDEG; k++) begin : g_port
      localparam int E = (k < int'(PORTS.deg[v])) ? int'(PORTS.pedge[v][k]) : -1;   // vert_edge(v, k)
      if (E < 0) begin : g_none
        assign nb_full[k] = 1'b0;  assign nb_cid[k]   = '0;   assign nb_odd[k] = 1'b0;
        assign nb_child[k] = 1'b0; assign nb_st_odd[k] = 1'b0;
      end else begin : g_edge_port
        localparam int W = (edge_u(E) == v) ? edge_v(E) : edge_u(E);   // the other endpoint
        assign nb_full[k] = e_full[E];
        if (W == BND) begin : g_bnd
          assign nb_cid[k] = '0;  assign nb_odd[k] = 1'b0; assign nb_child[k] = 1'b0;
          assign nb_st_odd[k] = 1'b0;
        end else begin : g_vert
          // port of E at W: W is edge_v(E) when v is edge_u(E), else edge_u(E)
          localparam int WP = (edge_u(E) == v) ? int'(PORTS.vp[E]) : int'(PORTS.up[E]);
          assign nb_cid[k]    = pe_cid[W];
          assign nb_odd[k]    = pe_odd[W];
          assign nb_child[k]  = pe_par1h[W][WP];
          assign nb_st_odd[k] = pe_st[W];
        end
      end
    end
    qec_pe #(.ID(v + 1)) u_pe (
      .clk, .rst_n, .load(pe_load), .merge, .m_in(syn_q[v]),
      .nb_full, .nb_cid, .nb_odd, .nb_child, .nb_st_odd,
      .cid(pe_cid[v]), .parent(pe_parent[v]), .par_onehot(pe_par1h[v]),
      .odd(pe_odd[v]), .st_odd(pe_st[v]), .busy(pe_busy[v]));
  end

  for (genvar e = 0; e < NEDGE; e++) begin : g_edge
    localparam int U  = edge_u(e);
    localparam int V  = edge_v(e);
    localparam int UP = int'(PORTS.up[e]);   // vert_port(U, e)
    if (V == BND) begin : g_bnd
      qec_edge #(.BND(1'b1)) u_edge (
        .clk, .rst_n, .load, .grow, .peel,
        .u_odd(pe_odd[U]), .v_odd(1'b0), .u_cid(pe_cid[U]), .v_cid('0),
        .u_child(pe_par1h[U][UP]), .v_child(1'b0), .u_st_odd(pe_st[U]), .v_st_odd(1'b0),
        .full(e_full[e]), .corr(res_edges[e]));
    end else begin : g_vert
      localparam int VP = int'(PORTS.vp[e]);   // vert_port(V, e)
      qec_edge #(.BND(1'b0)) u_edge (
        .clk, .rst_n, .load, .grow, .peel,
        .u_odd(pe_odd[U]), .v_odd(pe_odd[V]), .u_cid(pe_cid[U]), .v_cid(pe_cid[V]),
        .u_child(pe_par1h[U][UP]), .v_child(pe_par1h[V][VP]),
        .u_st_odd(pe_st[U]), .v_st_odd(pe_st[V]),
        .full(e_full[e]), .corr(res_edges[e]));
    end
  end

  qec_reduce #(.N(NZDET)) u_busy (.clk, .in(pe_busy), .out(busy_any));
  qec_reduce #(.N(NZDET)) u_odd  (.clk, .in(pe_odd),  .out(odd_any));

  qec_ctrl u_ctrl (
    .clk, .rst_n, .syn_valid, .syn_ready,
    .load, .grow, .merge, .rebuild, .peel1, .peel2,
    .busy_any, .odd_any, .res_valid, .res_ready, .res_overflow,
    .grow_steps(res_grow_steps));

  always_ff @(posedge clk)
    if (!rst_n)     res_obs0 <= 1'b0;
    else if (peel2) res_obs0 <= ^(res_edges & OBS_MASK);
endmodule
