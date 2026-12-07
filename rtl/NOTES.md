# rtl/ notes

## Independence

Written from SPEC.md only. Nothing under model/ or tools/ was read. The Helios RTL was not opened.

Besides SPEC.md, the RTL used the naming list and the RTL interface notes of the unpublished development
plan, the simulation harness (sim/Makefile, sim/tests/test_rtl_units.py, run as commands) and the data files
sim/graphs/*.edges for the cross-check test.

Comments in rtl/*.sv and rtl/qec_axi.v stay byte for byte as built, because the build summaries record the
sha256 of every RTL file. Some of them name items of the unpublished development plan. "plan reading S3-c"
and "plan reading B3.A.1 S3-c" mean reading S3-c in "SPEC readings the test values depend on" below.
"plan B3.A item 3" and "the plan interface" mean the RTL interface notes of that plan; each comment states
the content itself. "controller ruling 2", "ruling 2" and "controller ruling 17" are numbered design
decisions of that plan: decision 2 is that the counters update at the last beat of a result (SPEC 1.1), and
decision 17 is that res_grow_steps is a debug output only (the NITER open question of SPEC 4). "A2.9 mutant tie_lt_le" is the mutation run of sim/mutation/run_mutant.sh.

## File list

Package first, then leaves before users:

    rtl/qec_pkg.sv rtl/qec_reduce.sv rtl/qec_edge.sv rtl/qec_pe.sv rtl/qec_ctrl.sv rtl/qec_core.sv
    rtl/qec_axil.sv rtl/qec_stats.sv rtl/qec_axis_in.sv rtl/qec_axis_out.sv rtl/qec_top.sv

rtl/qec_axi.v (Verilog-2001 block-design shell) is a separate file for the block design and is read by Vivado
and lint only.

## SPEC readings the test values depend on

SPEC wins. Before a test that depends on a reading is written, the reading is checked against SPEC 3 and 4.
Any change is recorded here in the same commit as the test.

- S3-a. Code capacity (ROUNDS = 1): the graph has NZ vertices (layer t = 0 only) and one edge per data qubit,
  edge e = data qubit q = j*D + i, parallel boundary edges kept, so NEDGE = D*D.
  Checked against SPEC 3.2, 3.3, 3.5: holds.
- S3-b. Phenomenological (ROUNDS = D): vertices are all Z detectors, NZT = ROUNDS + 1 layers of NZ.
  Checked against SPEC 0.2, 3.2: holds. Every layer t in [0, NZT - 1] has D*D space edges and
  layers 0 to NZT - 2 have NZ time edges each: NEDGE = NZT*D*D + (NZT - 1)*NZ (SPEC 3.5).
- S3-c. Edge endpoints are written (u, v) with u < v, or (u, BND) for a boundary edge, BND = -1. Vertex v's incident
  edges are numbered by port k = 0, 1, ... in increasing edge index.
  Checked against SPEC 3.2, 3.5, 3.9: holds. BND = -1 is the graph file marker; the side is fixed by
  obs (BND_S when obs = 1, BND_N when obs = 0). SPEC 4.1 merges both sides into one vertex B with key 0.
  The port numbering is an RTL choice (SPEC does not name ports).
- S4-a. Vertex IDs are zd + 1. The boundary is one virtual vertex with ID 0. It is never odd and is the root of
  any cluster that reaches it. (Equals SPEC 4.1 key(v).)
- S4-b. Growth per edge is 0, 1 or 2 half edges. One grow step adds 1 for each endpoint whose cluster is odd, only
  when the two endpoints have different cluster IDs, and saturates at 2. Full means growth = 2.
  Checked against SPEC 4.3, 4.4 step 4: holds, where "odd" is act(C) = par(C) and not bnd(C), and
  act(B) = 0. qec_edge takes that act bit on u_odd and v_odd; a BND = 1 edge uses cid 0 and act 0 for B.
- S4-c. Merge: each cycle a vertex takes the minimum cluster ID over itself and its full neighbours. Its parent
  becomes the port that gave that minimum, lowest port on a tie, and changes only when the ID strictly falls.
  Correction: merge-time parents must not decide the peel. The
  peel tree is rebuilt per SPEC 4.6 from the final full edges (reset cid to key, flood one hop per cycle,
  lowest edge index wins) before the peel.
- S4-d. Parity: st_odd = m xor (xor of st_odd over full neighbours whose parent is this vertex). A root's odd is
  its st_odd. A non-root's odd is its parent's odd. A vertex whose parent is the boundary has odd = 0.
  Same correction as S4-c for the tree the peel uses.
- S4-e. Peel: an edge is in the correction when it is full, it is the parent edge of one endpoint (the child),
  and that child's st_odd is 1.
  Checked against SPEC 4.6: holds (c[pe(x)] = st(x), non-tree and non-full edges 0), with "parent
  edge" meaning the rebuilt peel tree of S4-c. qec_edge clears corr on load and rewrites it on peel.
- S4-f. PRED_OBS0 = xor over corrected edges of edge_obs(e).
- S4-g. Replaced (SPEC 4.4): OVERFLOW = 1 only when the SPEC 4.4 watchdog fires, that is when a grow
  step is needed after ITER_MAX = 2*NEDGE grow steps. The limits of an earlier draft, GROW_LIMIT =
  2*(D + 1) and MERGE_LIMIT = NZDET + 8, are not in qec_pkg; no other limit may set res_overflow.
- S4-h. When LEN_ERR = 1 or OVERFLOW = 1, the edge vector is all 0 and PRED_OBS0 = 0. NUM_EVENTS is 0 for LEN_ERR
  and kept for OVERFLOW (SPEC 5.4).

## qec_pkg

- SPEC 5.1 names and values: D, ROUNDS, CLK_MHZ, HZ, NZ, NM, N_DET, NZT, NZDET, BEATS, NBYTES, ESTRIDE, NEDGE,
  EBEATS, RES_BEATS, ITER_MAX. NEDGE uses the SPEC 3.5 formula; edge_count() returns the same value and the
  unit test checks both.
- RTL additions: BND = -1, IDW = $clog2(NZDET + 1), MAXDEG = max_deg(), PKW = $clog2(MAXDEG + 1),
  ROOT = MAXDEG, EIW = $clog2(NEDGE), port_tab_t, PORTS = port_tables(), RED_LAT = 2, OBS_LAT = 1,
  ID_VALUE, VERSION_VALUE, qec_stats_t.
- Graph functions transcribe SPEC 3.3 to 3.5. space_zi uses (i + j) % 2 for the SPEC's (i - j) % 2: same parity,
  never negative.
- Port tables (an elaboration-time fix). qec_core used to call vert_edge and vert_port per
  port and per edge, and each scans all NEDGE edges, so elaboration grew as NV*MAXDEG*NEDGE + NEDGE^2:
  verilator --lint-only of qec_core took 49.4 s at d7_r7 and 206.3 s at d9_r9, and did not finish in 420 s
  at d11_r11. Now max_deg and port_tables each make one pass over the edges in increasing index. PORTS (a
  packed struct port_tab_t) holds deg[v], pedge[v][k], up[e] and vp[e], and qec_core reads it. The values
  are the ones vert_deg, vert_edge and vert_port give (tb_qec_pkg checks every entry), so the netlist is the
  same. A packed struct, because Verilator 5.020 does not evaluate writes into a 2-D unpacked array in a
  constant function ("Array select LHS isn't simple variable"). The fields are zeroed one by one, because one
  '0 of the whole struct is a replication above Verilator's 8k-bit WIDTHCONCAT limit at D >= 7.
  vert_deg, vert_edge and vert_port stay in qec_pkg as the reference the unit test checks against; no RTL
  calls them.

## Simulator findings

- Verilator 5.020: a for loop whose condition calls a package function (`for (k = 0; k < vert_deg(x); k++)`)
  ran past its end in a --binary --timing testbench (vert_deg(0) = 2, the loop kept going). The same call in a
  statement gives the right value. Read the function into a variable before the loop.
- Verilator 5.020: a testbench task with a `ref logic` argument does not elaborate ("Too many arguments in
  function call"), and `<=` inside a task called from an initial block runs as `=` (INITIALDLY). tb_qec_edge
  uses a macro that drives control pulses on the falling clock edge instead.

## qec_ctrl

- States: S_IDLE, S_LOAD, S_SETTLE, S_GROW, S_MERGE, S_REBUILD, S_REFLOOD, S_PEEL1, S_PEEL2, S_DONE
  (4-bit enum). Strobes load, grow, merge, rebuild, peel1, peel2 are decoded from the state, one at a time.
- Merge-type states (S_SETTLE, S_MERGE, S_REFLOOD) load a wait counter with RED_LAT on entry and decide
  only when it is 0, then on every edge until busy_any = 0.
- OVERFLOW: set only when a grow step is needed (busy_any = 0, odd_any = 1) and grow_steps == ITER_MAX
  (SPEC 4.4 step (3)). No GROW_LIMIT or MERGE_LIMIT is used. A merge
  that never settles keeps the FSM in S_SETTLE or S_MERGE; the testbench timeout catches such a hang.
- Peel tree (SPEC 4.6): after a growth loop with at least one grow step and
  OVERFLOW = 0, the FSM pulses rebuild for one cycle (the PEs reset cid to key, parent to root and
  st_odd to m; edges keep their growth), then holds merge in S_REFLOOD until busy_any = 0, then peels.
  odd_any is not read in S_REFLOOD. With no grow step no edge is full, so the load state already is the
  peel tree and the rebuild is skipped. The empty-shot timeline (CYCLES = 9) holds; each
  shot with grow steps pays RED_LAT + 2 = 4 more cycles plus the rebuild flood time.
- grow_steps (NITER) is 16 bits; an elaboration check fails the build
  if ITER_MAX does not fit.

## qec_core

- Port list of SPEC 5.3 (`res_edges`) plus the debug output `res_grow_steps` [15:0]
  (NITER, SPEC 4 open question).
- Wiring only: g_pe[v] (qec_pe, key v + 1), g_edge[e] (qec_edge, BND = 1 for a boundary edge), two qec_reduce
  (busy, odd), qec_ctrl, the syndrome copy and the observable register.
- syn is copied at the syn handshake (syn_valid is a one-cycle pulse, SPEC 5.3). The PEs load the copy on
  `load` and again on `rebuild` (SPEC 4.6 peel-tree reset: cid = key, parent = root, st_odd = odd = m); the
  edges load only on `load`, so they keep their growth. The PE needs no rebuild port.
- OVERFLOW = 1: the edges skip the peel, so res_edges stays 0 from the load and res_obs0 latches 0 (SPEC 4.7).
- Measured and hand-checked core latency (syn handshake to result handshake) at D = 3, ROUNDS = 1: 7 for an
  empty shot, 23 for syn 0110 and 1000, 25 for syn 0010. The earlier latency budgets (20 and 28) predate
  the rebuild flood; the testbench pins the exact values instead.

## qec_top

- Ports exactly SPEC 5.2. Wiring only, plus the 64-bit free-running `cyc_now` (0 in reset) and the shot
  metadata register {len_err, events, stamp}, captured at the qec_axis_in to qec_core shot handshake and
  read by qec_axis_out at the result handshake (the core holds one shot, so the next capture comes later).
- Chain: qec_axis_in (input holding register) -> qec_core -> qec_axis_out (output holding register): up to
  three shots in flight, results in input order. A LEN_ERR shot reaches the core as an all-zero syndrome.
- qec_stats takes in_tlast_hs (SHOTS_IN) and the hdr_* fields at last_hs (every other
  counter). qec_axil: busy = in.busy | !core.syn_ready | out.busy; batch_done_set = last_hs & m_axis_tlast
  (SPEC 1.1: BATCH_DONE only at a TLAST last beat); err_seen_set = err_hs. clear_pulse goes to qec_stats,
  qec_axis_in and qec_axis_out. res_grow_steps is left open (debug only).
- qec_pkg: N_DET, NBYTES and OBS_LAT carry lint_off UNUSEDPARAM pragmas. They are SPEC 5.1 names no RTL
  expression reads, and `make lint` of the full top must give no warning.
- Measured: an empty shot has CYCLES = 9 at d = 3, ROUNDS = 1 and at d = 11, ROUNDS = 11 (tb_qec_top).
