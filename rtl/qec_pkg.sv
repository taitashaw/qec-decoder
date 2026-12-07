// qec_pkg: build parameters, derived sizes (SPEC 0.2, 5.1) and the decoding graph (SPEC 3).
// Written from SPEC.md only.
package qec_pkg;
`ifdef QEC_D
  parameter int D       = `QEC_D;
`else
  parameter int D       = 3;     // odd, 3 to 11, 13 stretch (SPEC 0.2)
`endif
`ifdef QEC_ROUNDS
  parameter int ROUNDS  = `QEC_ROUNDS;
`else
  parameter int ROUNDS  = 1;     // 1 or D (SPEC 0.2)
`endif
`ifdef QEC_CLK_MHZ
  parameter int CLK_MHZ = `QEC_CLK_MHZ;
`else
  parameter int CLK_MHZ = 150;   // reported in register CLK_MHZ
`endif

  // derived, as in SPEC 0.2 and 5.1 (names and values fixed by SPEC 5.1):
  localparam int HZ     = (D - 1) / 2;
  localparam int NZ     = (D*D - 1) / 2;
  localparam int NM     = D*D - 1;
  // N_DET, NBYTES and OBS_LAT are SPEC 5.1 names and sizes that no RTL expression reads (the host and
  // the testbench use N_DET and NBYTES; the observable register is the one stage OBS_LAT names).
  /* verilator lint_off UNUSEDPARAM */
  localparam int N_DET  = ROUNDS * NM;
  /* verilator lint_on UNUSEDPARAM */
  localparam int NZT    = (ROUNDS == 1) ? 1 : ROUNDS + 1;
  localparam int NZDET  = NZT * NZ;
  localparam int BEATS  = (NZDET + 63) / 64;
  /* verilator lint_off UNUSEDPARAM */
  localparam int NBYTES = (NZDET + 7) / 8;
  /* verilator lint_on UNUSEDPARAM */
  // graph sizes, as in SPEC 0.2 (3.5 owns the formula):
  localparam int ESTRIDE   = D*D + NZ;
  localparam int NEDGE     = NZT*D*D + (NZT - 1)*NZ;
  localparam int EBEATS    = (NEDGE + 63) / 64;
  localparam int RES_BEATS = 1 + EBEATS;
  // watchdog, as in SPEC 4.4. The only limit that may set OVERFLOW (res_overflow).
  localparam int ITER_MAX  = 2 * NEDGE;

  // Boundary marker returned by edge_v for a boundary edge (the graph file's v = -1, SPEC 3.9).
  localparam int BND = -1;

  // Register values (SPEC 1.1).
  localparam logic [31:0] ID_VALUE      = 32'h5145_4344;   // "QECD"
  localparam logic [31:0] VERSION_VALUE = 32'h0001_0000;

  // ---------------------------------------------------------------------------------------------
  // Decoding graph (SPEC 3.3 to 3.5). Edge e: t = e / ESTRIDE, r = e % ESTRIDE.
  // r < D*D: space edge of data qubit q = r in layer t. Otherwise: time edge zi = r - D*D.
  // ---------------------------------------------------------------------------------------------

  function automatic int edge_count();
    return NZT*D*D + (NZT - 1)*NZ;   // SPEC 3.5
  endfunction

  // zi of candidate c (0 or 1) of data qubit q (SPEC 3.3), or -1 when the Z filter
  // 1 <= b <= D - 1 drops it. (i + j) has the same parity as (i - j) and is never negative.
  function automatic int space_zi(int q, int c);
    int i, j, a, b;
    i = q % D;
    j = q / D;
    if ((i + j) % 2 == 0) begin
      a = (c == 0) ? i : i + 1;
      b = (c == 0) ? j : j + 1;
    end else begin
      a = (c == 0) ? i + 1 : i;
      b = (c == 0) ? j : j + 1;
    end
    if (b < 1 || b > D - 1) return -1;
    return a*HZ + (b - 1) / 2;
  endfunction

  // Lower endpoint: the detector with the smaller zd (the only detector of a boundary edge).
  function automatic int edge_u(int e);
    int t, r, z0, z1;
    t = e / ESTRIDE;
    r = e % ESTRIDE;
    if (r >= D*D) return t*NZ + (r - D*D);             // time edge (t, zi), SPEC 3.4
    z0 = space_zi(r, 0);
    z1 = space_zi(r, 1);
    if (z0 < 0) return t*NZ + z1;
    if (z1 < 0) return t*NZ + z0;
    return t*NZ + ((z0 < z1) ? z0 : z1);
  endfunction

  // Upper endpoint: the detector with the larger zd, or BND for a boundary edge
  // (BND_S when edge_obs(e) = 1, BND_N when 0, SPEC 3.2).
  function automatic int edge_v(int e);
    int t, r, z0, z1;
    t = e / ESTRIDE;
    r = e % ESTRIDE;
    if (r >= D*D) return (t + 1)*NZ + (r - D*D);       // time edge (t, zi), SPEC 3.4
    z0 = space_zi(r, 0);
    z1 = space_zi(r, 1);
    if (z0 < 0 || z1 < 0) return BND;
    return t*NZ + ((z0 > z1) ? z0 : z1);
  endfunction

  // obs(e) = 1 exactly on space edges with q < D (data row j = 0), SPEC 3.3.
  function automatic bit edge_obs(int e);
    int r;
    r = e % ESTRIDE;
    return (r < D) ? 1'b1 : 1'b0;
  endfunction

  function automatic bit edge_at(int e, int v);
    return (edge_u(e) == v) || (edge_v(e) == v);
  endfunction

  // Reference port functions: vert_deg, vert_edge and vert_port each scan all NEDGE edges. The
  // RTL never calls them (qec_core reads the PORTS table below); tb_qec_pkg checks PORTS against
  // them entry for entry.
  // Number of edges incident to real vertex v (the boundary is not a vertex here).
  function automatic int vert_deg(int v);
    int n;
    n = 0;
    for (int e = 0; e < NEDGE; e++) if (edge_at(e, v)) n++;
    return n;
  endfunction

  // Edge index on port k of vertex v (ports in increasing edge index, plan reading B3.A.1 S3-c),
  // or -1 when k >= vert_deg(v). Single exit: no return inside the loop.
  function automatic int vert_edge(int v, int k);
    int n, r;
    n = 0;
    r = -1;
    for (int e = 0; e < NEDGE; e++)
      if (r < 0 && edge_at(e, v)) begin
        if (n == k) r = e;
        n++;
      end
    return r;
  endfunction

  // Port k of vertex v with vert_edge(v, k) == e, or -1 when e does not touch v.
  function automatic int vert_port(int v, int e);
    int n;
    n = 0;
    for (int f = 0; f < NEDGE; f++) if (f < e && edge_at(f, v)) n++;
    if (e < 0 || e >= NEDGE) n = -1;
    else if (!edge_at(e, v)) n = -1;
    return n;
  endfunction

  // Most ports on one vertex: one pass over the edges counts each vertex's degree, O(NEDGE + NZDET).
  function automatic int max_deg();
    int deg [NZDET];
    int m, w;
    for (int v = 0; v < NZDET; v++) deg[v] = 0;
    for (int e = 0; e < NEDGE; e++) begin
      deg[edge_u(e)] = deg[edge_u(e)] + 1;
      w = edge_v(e);
      if (w != BND) deg[w] = deg[w] + 1;
    end
    m = 0;
    for (int v = 0; v < NZDET; v++) if (deg[v] > m) m = deg[v];
    return m;
  endfunction

  // RTL sizes and latencies (additions allowed by SPEC 5.1).
  localparam int IDW     = $clog2(NZDET + 1);   // cluster ID width: keys 0 (boundary) to NZDET
  localparam int MAXDEG  = max_deg();           // most ports on one vertex
  localparam int PKW     = $clog2(MAXDEG + 1);  // port index width, holds ROOT
  localparam int ROOT    = MAXDEG;              // parent value meaning "no parent port"
  localparam int EIW     = $clog2(NEDGE);       // edge index width (0 to NEDGE - 1)

  // Port tables, filled by one pass over the edges in increasing index (port_tables, O(NEDGE)).
  // Port k of vertex v is its k-th incident edge in increasing edge index, as vert_edge gives.
  //   deg[v]     ports in use on vertex v (vert_deg)
  //   pedge[v][k] edge on port k of v when k < deg[v] (vert_edge), else 0
  //   up[e]      port of e at edge_u(e) (vert_port(edge_u(e), e))
  //   vp[e]      port of e at edge_v(e) (vert_port(edge_v(e), e)), 0 for a boundary edge
  // A packed struct, so the table is a plain constant in every tool (Verilator 5.020 does not
  // evaluate writes into a 2-D unpacked array inside a constant function).
  typedef struct packed {
    logic [NZDET-1:0][PKW-1:0]             deg;
    logic [NZDET-1:0][MAXDEG-1:0][EIW-1:0] pedge;
    logic [NEDGE-1:0][PKW-1:0]             up;
    logic [NEDGE-1:0][PKW-1:0]             vp;
  } port_tab_t;

  function automatic port_tab_t port_tables();
    port_tab_t t;
    int n [NZDET];
    int u, w;
    // zero field by field: one '0 of the whole struct is a replication wider than Verilator's 8k-bit
    // WIDTHCONCAT limit at D >= 7
    for (int v = 0; v < NZDET; v++) begin
      n[v] = 0;
      t.deg[v] = '0;
      for (int k = 0; k < MAXDEG; k++) t.pedge[v][k] = '0;
    end
    for (int e = 0; e < NEDGE; e++) begin
      t.up[e] = '0;
      t.vp[e] = '0;
    end
    for (int e = 0; e < NEDGE; e++) begin
      u = edge_u(e);
      t.pedge[u][n[u]] = EIW'(e);
      t.up[e]          = PKW'(n[u]);
      n[u]             = n[u] + 1;
      w = edge_v(e);
      if (w != BND) begin
        t.pedge[w][n[w]] = EIW'(e);
        t.vp[e]          = PKW'(n[w]);
        n[w]             = n[w] + 1;
      end
    end
    for (int v = 0; v < NZDET; v++) t.deg[v] = PKW'(n[v]);
    return t;
  endfunction

  localparam port_tab_t PORTS = port_tables();
  localparam int RED_LAT = 2;                   // register stages of the busy and odd OR trees
  /* verilator lint_off UNUSEDPARAM */
  localparam int OBS_LAT = 1;                   // register stage of the observable XOR tree
  /* verilator lint_on UNUSEDPARAM */

  // Saturating adds (SPEC 0.1: counters saturate, never wrap).
  function automatic logic [31:0] sat_add32(logic [31:0] a, logic [31:0] b);
    logic [32:0] s;
    s = {1'b0, a} + {1'b0, b};
    return s[32] ? 32'hFFFF_FFFF : s[31:0];
  endfunction

  function automatic logic [63:0] sat_add64(logic [63:0] a, logic [63:0] b);
    logic [64:0] s;
    s = {1'b0, a} + {1'b0, b};
    return s[64] ? 64'hFFFF_FFFF_FFFF_FFFF : s[63:0];
  endfunction

  // Statistics block state: latency histogram (SPEC 1.3) and the counters of SPEC 1.1.
  typedef struct packed {
    logic [15:0][31:0] hist;
    logic [63:0]       cycles_sum;
    logic [31:0]       cycles_max;
    logic [31:0]       cycles_last;
    logic [31:0]       events_total;
    logic [31:0]       pred_ones;
    logic [31:0]       overflows;
    logic [31:0]       len_errs;
    logic [31:0]       shots_done;
    logic [31:0]       shots_in;
  } qec_stats_t;
endpackage
