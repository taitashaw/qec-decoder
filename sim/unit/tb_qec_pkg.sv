`include "tb_common.svh"
module tb_qec_pkg;
  import qec_pkg::*;
  int cnt, nb, nd, md, pe;
  initial begin
    $display("CONST D=%0d ROUNDS=%0d NZDET=%0d NEDGE=%0d BEATS=%0d RES_BEATS=%0d IDW=%0d MAXDEG=%0d ITER_MAX=%0d",
             D, ROUNDS, NZDET, NEDGE, BEATS, RES_BEATS, IDW, MAXDEG, ITER_MAX);
    for (int e = 0; e < NEDGE; e++) $display("E %0d %0d %0d %0d", e, edge_u(e), edge_v(e), edge_obs(e));
    // SPEC 0.2 / 5.1 derived constants, for every build
    `CHECK_EQ(CLK_MHZ, 150, "CLK_MHZ default")
    `CHECK_EQ(NZT, (ROUNDS == 1) ? 1 : ROUNDS + 1, "NZT")
    `CHECK_EQ(NZDET, NZT * NZ, "NZDET")
    `CHECK_EQ(NEDGE, edge_count(), "NEDGE equals edge_count")
    `CHECK_EQ(NEDGE, NZT*D*D + (NZT - 1)*NZ, "NEDGE SPEC 3.5")
    `CHECK_EQ(ITER_MAX, 2 * NEDGE, "ITER_MAX SPEC 4.4")
    `CHECK_EQ(ESTRIDE, D*D + NZ, "ESTRIDE")
    `CHECK_EQ(NBYTES, (NZDET + 7) / 8, "NBYTES")
    `CHECK_EQ(ROOT, MAXDEG, "ROOT")
    `CHECK_EQ(BND, -1, "BND")
    `CHECK_EQ(ID_VALUE, 32'h5145_4344, "ID_VALUE")
    `CHECK_EQ(VERSION_VALUE, 32'h0001_0000, "VERSION_VALUE")
    `CHECK_EQ($bits(qec_stats_t), 16*32 + 64 + 8*32, "qec_stats_t width")
    // every edge sits in its endpoints' port lists, ports ascending
    cnt = 0; nb = 0;
    for (int e = 0; e < NEDGE; e++) if (edge_v(e) == BND) nb++;
    // nd is read once per vertex: Verilator 5.020 runs a for loop whose condition calls a package
    // function past its end (seen: k < vert_deg(0) with vert_deg(0) = 2 kept looping).
    for (int x = 0; x < NZDET; x++) begin
      nd = vert_deg(x);
      for (int k = 0; k < nd; k++) begin
        `CHECK_EQ((edge_u(vert_edge(x, k)) == x) || (edge_v(vert_edge(x, k)) == x), 1'b1, "port edge touches vertex")
        if (k > 0) `CHECK_EQ(vert_edge(x, k) > vert_edge(x, k-1), 1'b1, "ports ascending")
        `CHECK_EQ(vert_port(x, vert_edge(x, k)), k, "vert_port inverse")
        cnt++;
      end
      `CHECK_EQ(vert_edge(x, nd), -1, "no port past the last")
      `CHECK_EQ(nd <= MAXDEG, 1'b1, "deg within MAXDEG")
      `CHECK_EQ((1 << PKW) > ROOT, 1'b1, "PKW holds ROOT")
    end
    `CHECK_EQ(cnt, 2*NEDGE - nb, "port count")
    // PORTS table (one pass, read by qec_core) equals the reference scans entry for entry
    md = 0;
    for (int x = 0; x < NZDET; x++) begin
      nd = vert_deg(x);
      if (nd > md) md = nd;
      `CHECK_EQ(int'(PORTS.deg[x]), nd, "PORTS.deg = vert_deg")
      for (int k = 0; k < MAXDEG; k++) begin
        pe = (k < int'(PORTS.deg[x])) ? int'(PORTS.pedge[x][k]) : -1;
        `CHECK_EQ(pe, vert_edge(x, k), "PORTS.pedge = vert_edge")
      end
    end
    `CHECK_EQ(MAXDEG, md, "MAXDEG = max of vert_deg")
    for (int e = 0; e < NEDGE; e++) begin
      `CHECK_EQ(int'(PORTS.up[e]), vert_port(edge_u(e), e), "PORTS.up = vert_port(edge_u)")
      if (edge_v(e) != BND) begin
        `CHECK_EQ(int'(PORTS.vp[e]), vert_port(edge_v(e), e), "PORTS.vp = vert_port(edge_v)")
      end else begin
        `CHECK_EQ(int'(PORTS.vp[e]), 0, "PORTS.vp = 0 on a boundary edge")
      end
    end
    `CHECK_EQ(sat_add32(32'hFFFF_FFFE, 32'd5), 32'hFFFF_FFFF, "sat_add32 saturates")
    `CHECK_EQ(sat_add32(32'hFFFF_FFFE, 32'd1), 32'hFFFF_FFFF, "sat_add32 exact max")
    `CHECK_EQ(sat_add32(32'd7, 32'd5), 32'd12, "sat_add32 plain")
    `CHECK_EQ(sat_add64(64'hFFFF_FFFF_FFFF_FFF0, 64'h20), 64'hFFFF_FFFF_FFFF_FFFF, "sat_add64 saturates")
    `CHECK_EQ(sat_add64(64'h0000_0000_FFFF_FFFF, 64'h1), 64'h0000_0001_0000_0000, "sat_add64 carries past 32")
    if (D == 3 && ROUNDS == 1) begin
      int eu[9] = '{1, 1, 3, 0, 1, 2, 0, 2, 2};
      int ev[9] = '{-1, -1, -1, 1, 2, 3, -1, -1, -1};
      bit eo[9] = '{1, 1, 1, 0, 0, 0, 0, 0, 0};
      `CHECK_EQ(NZ, 4, "NZ") `CHECK_EQ(NZDET, 4, "NZDET") `CHECK_EQ(NEDGE, 9, "NEDGE")
      `CHECK_EQ(BEATS, 1, "BEATS") `CHECK_EQ(RES_BEATS, 2, "RES_BEATS") `CHECK_EQ(IDW, 3, "IDW")
      `CHECK_EQ(MAXDEG, 4, "MAXDEG") `CHECK_EQ(PKW, 3, "PKW") `CHECK_EQ(ITER_MAX, 18, "ITER_MAX")
      `CHECK_EQ(NBYTES, 1, "NBYTES") `CHECK_EQ(ESTRIDE, 13, "ESTRIDE")
      for (int e = 0; e < 9; e++) begin
        `CHECK_EQ(edge_u(e), eu[e], "edge_u d3") `CHECK_EQ(edge_v(e), ev[e], "edge_v d3") `CHECK_EQ(edge_obs(e), eo[e], "edge_obs d3")
      end
      `CHECK_EQ(vert_deg(0), 2, "deg Z0") `CHECK_EQ(vert_deg(1), 4, "deg Z1")
      `CHECK_EQ(vert_edge(1, 0), 0, "Z1 port0") `CHECK_EQ(vert_edge(1, 1), 1, "Z1 port1")
      `CHECK_EQ(vert_edge(1, 2), 3, "Z1 port2") `CHECK_EQ(vert_edge(1, 3), 4, "Z1 port3")
      `CHECK_EQ(vert_edge(3, 0), 2, "Z3 port0") `CHECK_EQ(vert_edge(3, 1), 5, "Z3 port1") `CHECK_EQ(vert_edge(3, 2), -1, "Z3 port2 none")
      `CHECK_EQ(vert_port(3, 4), -1, "vert_port of an edge not at the vertex")
    end
    if (D == 5 && ROUNDS == 5) begin
      `CHECK_EQ(NZT, 6, "NZT") `CHECK_EQ(NZDET, 72, "NZDET") `CHECK_EQ(BEATS, 2, "BEATS")
      `CHECK_EQ(IDW, 7, "IDW") `CHECK_EQ(MAXDEG, 6, "MAXDEG")
      `CHECK_EQ(NEDGE, 210, "NEDGE") `CHECK_EQ(ITER_MAX, 420, "ITER_MAX") `CHECK_EQ(NBYTES, 9, "NBYTES")
    end
    if (D == 11 && ROUNDS == 1) begin
      `CHECK_EQ(NZDET, 60, "NZDET") `CHECK_EQ(NEDGE, 121, "NEDGE") `CHECK_EQ(RES_BEATS, 3, "RES_BEATS") `CHECK_EQ(IDW, 6, "IDW")
      `CHECK_EQ(NBYTES, 8, "NBYTES") `CHECK_EQ(ITER_MAX, 242, "ITER_MAX")
    end
    if (D == 11 && ROUNDS == 11) begin
      `CHECK_EQ(NZDET, 720, "NZDET") `CHECK_EQ(BEATS, 12, "BEATS") `CHECK_EQ(IDW, 10, "IDW")
      `CHECK_EQ(NEDGE, 2112, "NEDGE") `CHECK_EQ(RES_BEATS, 34, "RES_BEATS") `CHECK_EQ(ITER_MAX, 4224, "ITER_MAX")
      `CHECK_EQ(NBYTES, 90, "NBYTES") `CHECK_EQ(MAXDEG, 6, "MAXDEG")
    end
    `TB_PASS("tb_qec_pkg")
  end
endmodule
