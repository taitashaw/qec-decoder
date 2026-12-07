// qec_pe: one processing element per real vertex (SPEC 4.5, 4.6). Written from SPEC.md only.
//
// The PE holds the vertex state m (syndrome bit), cid, parent port, st_odd and odd. Port k is the
// k-th incident edge of the vertex in increasing edge index (plan reading S3-c), so "lowest port"
// is "lowest edge index". A boundary port shows cid 0, odd 0 and st_odd 0 (the vertex B, SPEC 4.1).
//
// load:  m = m_in, cid = key = ID, parent = ROOT, st_odd = odd = m_in.
// merge: one hop per cycle, from the current registers of this PE and its neighbours:
//   cid    = min(cid, cid of every full port)                      (S4-c)
//   parent = the full port that gave a strictly lower cid, lowest port on a tie; else unchanged
//   st_odd = m xor (xor of st_odd over full ports whose vertex has its parent on that edge)  (S4-d)
//   odd    = st_odd for a root, else the odd of the parent port (0 when the parent is B)
// The same flood from a fresh load is the SPEC 4.6 peel tree rebuild: the root key reaches x first at
// cycle dist(x), and the strict compare keeps the lowest port, that is the lowest edge index.
// busy = 1 when the next merge value of cid, parent, st_odd or odd differs from the current value.
module qec_pe import qec_pkg::*; #(parameter int ID = 1) (
  input  logic clk, rst_n, load, merge, m_in,
  input  logic [MAXDEG-1:0] nb_full,               // port k edge is full (unused ports: 0)
  input  logic [MAXDEG-1:0][IDW-1:0] nb_cid,       // boundary port: 0
  input  logic [MAXDEG-1:0] nb_odd,                // boundary port: 0
  input  logic [MAXDEG-1:0] nb_child,              // the vertex on port k has its parent on this edge
  input  logic [MAXDEG-1:0] nb_st_odd,             // boundary port: 0
  output logic [IDW-1:0] cid, output logic [PKW-1:0] parent,   // parent == ROOT means root
  output logic [MAXDEG-1:0] par_onehot,            // bit k = parent is port k
  output logic odd, st_odd, busy);

  localparam logic [IDW-1:0] KEY  = IDW'(ID);
  localparam logic [PKW-1:0] PROOT = PKW'(ROOT);

  logic m;
  logic [IDW-1:0] best_cid;
  logic [PKW-1:0] best_port, parent_nx;
  logic st_odd_nx, odd_nx;

  always_comb begin
    best_cid  = cid;
    best_port = parent;
    for (int k = 0; k < MAXDEG; k++)
      if (nb_full[k] && (nb_cid[k] < best_cid)) begin best_cid = nb_cid[k]; best_port = PKW'(k); end  // tie compare (S4-c), A2.9 mutant tie_lt_le
    parent_nx = best_port;
    st_odd_nx = m ^ (^(nb_full & nb_child & nb_st_odd));
    odd_nx    = (parent == PROOT) ? st_odd : |(par_onehot & nb_odd);
    busy      = (best_cid != cid) || (parent_nx != parent) || (st_odd_nx != st_odd) || (odd_nx != odd);
  end

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      m <= 1'b0; cid <= KEY; parent <= PROOT; st_odd <= 1'b0; odd <= 1'b0;
    end else if (load) begin
      m <= m_in; cid <= KEY; parent <= PROOT; st_odd <= m_in; odd <= m_in;
    end else if (merge) begin
      cid <= best_cid; parent <= parent_nx; st_odd <= st_odd_nx; odd <= odd_nx;
    end
  end

  always_comb
    for (int k = 0; k < MAXDEG; k++) par_onehot[k] = (parent == PKW'(k));

endmodule
