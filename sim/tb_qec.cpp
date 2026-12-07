// tb_qec.cpp: Verilator testbench and shot runner for qec_top (SPEC sections 1, 2, 5, 6).
//
// The testbench is the AXI4-Lite host and both AXI4-Stream ends: it reads a .dets.b8 shot
// file (SPEC 6.2) and a decoding-graph file (SPEC 3.9), sends each shot on s_axis as BEATS
// 64-bit beats (SPEC 2.2), receives the RES_BEATS result beats on m_axis (SPEC 2.3), and
// checks every result against the graph (SPEC 3.6 invariant, always on).
//
// Usage: Vqec_top --dets F.b8 --graph G.edges --out PREFIX [--max-shots N] [--axi-stagger]
//                 [--trace F.fst]
//   writes PREFIX.res.bin, PREFIX.pred.01, PREFIX.corr.01 and PREFIX.json (SPEC 6.4).
//   --axi-stagger varies the host timing: AW before W, W before AW, late BREADY and late
//   RREADY, in rotation, and gaps of 0 to 3 cycles before each s_axis and m_axis beat.
//   --trace needs the trace build (make TRACE=1).
//   --batch N streams the whole file with BATCH_LEN = N, as the board does: producer and
//   consumer run in one cycle loop with random TVALID and TREADY stalls (seed --batch-seed,
//   default 1), shots overlap their decodes, and m_axis_tlast must come exactly on the last
//   beat of every N-th result. Without --batch: BATCH_LEN = 1, one shot in flight.
//   Verilator plusargs (+verilator+...) pass through.
//   +tb_hdr_xor=<hex> (self-test only): XOR every received header beat with <hex> before any
//   check, so a test can prove that the header and counter checks fire.
// Checks on every run (always on): the SPEC 3.6 invariant per shot, LEN_ERR = 0 and
// OVERFLOW = 0 per shot (SPEC 3.6, I5), the header fields per shot (SEQ = n mod 256,
// NUM_EVENTS = popcount of the shot, reserved bits 7:3 = 0, CYCLES = e1 - eL of SPEC 5.4,
// measured by a stream monitor), the SPEC 2.5 step 1 identity registers before the
// first shot, and the SPEC 1.4 counter consistency rules after the last result. On the Verilator
// stub (ID "QSTB") the registers it does not implement (NZDET, BEATS, SHOTS_IN, SHOTS_DONE,
// HIST) are not compared; every other check runs.
// Exit: 0 all good, 1 usage, 2 fatal (bad file, AXI timeout, protocol error, identity
//       mismatch), 3 at least one check failure (invariant, LEN_ERR or OVERFLOW header,
//       header field, counter consistency).
// PREFIX.json also carries "counters": the SPEC 1.1 counter registers read after the run.
#include <verilated.h>
#include "Vqec_top.h"
#if VM_TRACE
#include <verilated_fst_c.h>
#endif
#include "qec_regs.h"

#include <array>
#include <cerrno>
#include <cinttypes>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <fstream>
#include <iterator>
#include <sstream>
#include <string>
#include <vector>

namespace {

constexpr uint64_t HALF_PS = 3333;              // half period in ps (about 150 MHz)
constexpr uint64_t STREAM_LIMIT = 1000000ULL;   // cycles per shot transfer before giving up

Vqec_top* top = nullptr;
bool stagger = false;
unsigned stagger_n = 0;   // AXI4-Lite rotation
unsigned stream_n = 0;    // AXI4-Stream rotation
uint64_t cyc = 0;
uint64_t sim_ps = 0;
uint64_t hdr_xor = 0;     // +tb_hdr_xor= self-test mask, 0 in normal runs

// Stream monitor (SPEC 5.4 CYCLES = e1 - eL). Edge numbers are the value of cyc after the
// rising edge. eval_low samples the settled signals that the next rising edge (cyc + 1) sees.
std::vector<uint64_t> mon_el;     // per input shot: edge of its TLAST beat handshake
std::vector<uint64_t> mon_e1;     // per result: first edge with m_axis_tvalid = 1 on its header
int mon_res_beats = 0;            // RES_BEATS once known; 0 leaves the monitor off
int mon_out_beat = 0;
bool mon_hdr_seen = false;

void monitor() {
  if (mon_res_beats == 0) return;
  if (top->s_axis_tvalid && top->s_axis_tready && top->s_axis_tlast) mon_el.push_back(cyc + 1);
  if (top->m_axis_tvalid && mon_out_beat == 0 && !mon_hdr_seen) {
    mon_e1.push_back(cyc + 1);
    mon_hdr_seen = true;
  }
  if (top->m_axis_tvalid && top->m_axis_tready && ++mon_out_beat == mon_res_beats) {
    mon_out_beat = 0;
    mon_hdr_seen = false;
  }
}
#if VM_TRACE
VerilatedFstC* tfp = nullptr;
bool trace_on = false;
#endif

void dump() {
#if VM_TRACE
  if (tfp && trace_on) tfp->dump(sim_ps);
#endif
}

// Low phase: inputs set by the host settle, combinational outputs update.
void eval_low() {
  top->aclk = 0;
  top->eval();
  monitor();
  dump();
  sim_ps += HALF_PS;
}

// Rising edge.
void eval_high() {
  top->aclk = 1;
  top->eval();
  dump();
  sim_ps += HALF_PS;
  ++cyc;
}

void idle_cycles(int n) {
  for (int i = 0; i < n; ++i) {
    eval_low();
    eval_high();
  }
}

[[noreturn]] void fatal(const char* msg) {
  std::fprintf(stderr, "tb_qec: FATAL: %s (cycle %" PRIu64 ")\n", msg, cyc);
#if VM_TRACE
  if (tfp) tfp->close();
#endif
  std::exit(2);
}

[[noreturn]] void fatal(const std::string& msg) { fatal(msg.c_str()); }

void axi_write(uint32_t addr, uint32_t data) {
  // stagger mode m: 0 together, 1 AW first (W 2 cycles later), 2 W first (AW 3 later),
  // 3 together with BREADY raised 2 cycles after BVALID
  const unsigned m = stagger ? (stagger_n++ % 4) : 0;
  const int aw_delay = (m == 2) ? 3 : 0;
  const int w_delay = (m == 1) ? 2 : 0;
  int b_wait = (m == 3) ? 2 : 0;
  top->s_axi_awaddr = addr & 0xFFF;
  top->s_axi_awprot = 0;
  top->s_axi_awvalid = 0;
  top->s_axi_wdata = data;
  top->s_axi_wstrb = 0xF;
  top->s_axi_wvalid = 0;
  top->s_axi_bready = (b_wait == 0);
  bool b_done = false, aw_sent = false, w_sent = false;
  for (int guard = 0; !b_done; ++guard) {
    if (guard > 1000) fatal("AXI write timed out");
    if (!aw_sent && guard >= aw_delay) top->s_axi_awvalid = 1;
    if (!w_sent && guard >= w_delay) top->s_axi_wvalid = 1;
    if (top->s_axi_bvalid && !top->s_axi_bready && b_wait-- <= 0) top->s_axi_bready = 1;
    eval_low();
    const bool aw_hs = top->s_axi_awvalid && top->s_axi_awready;
    const bool w_hs = top->s_axi_wvalid && top->s_axi_wready;
    const bool b_hs = top->s_axi_bvalid && top->s_axi_bready;
    if (b_hs && top->s_axi_bresp != 0) fatal("BRESP not OKAY");
    eval_high();
    if (aw_hs) { top->s_axi_awvalid = 0; aw_sent = true; }
    if (w_hs) { top->s_axi_wvalid = 0; w_sent = true; }
    if (b_hs) b_done = true;
  }
  top->s_axi_bready = 0;
}

uint32_t axi_read(uint32_t addr) {
  // stagger: every other read raises RREADY 1 to 3 cycles after RVALID
  int r_wait = 0;
  if (stagger) {
    const unsigned k = stagger_n++;
    r_wait = static_cast<int>((k % 2) * (1 + (k / 2) % 3));
  }
  top->s_axi_araddr = addr & 0xFFF;
  top->s_axi_arprot = 0;
  top->s_axi_arvalid = 1;
  top->s_axi_rready = (r_wait == 0);
  uint32_t data = 0;
  bool r_done = false;
  for (int guard = 0; !r_done; ++guard) {
    if (guard > 1000) fatal("AXI read timed out");
    if (top->s_axi_rvalid && !top->s_axi_rready && r_wait-- <= 0) top->s_axi_rready = 1;
    eval_low();
    const bool ar_hs = top->s_axi_arvalid && top->s_axi_arready;
    const bool r_hs = top->s_axi_rvalid && top->s_axi_rready;
    if (r_hs) {
      if (top->s_axi_rresp != 0) fatal("RRESP not OKAY");
      data = top->s_axi_rdata;
    }
    eval_high();
    if (ar_hs) top->s_axi_arvalid = 0;
    if (r_hs) r_done = true;
  }
  top->s_axi_rready = 0;
  return data;
}

// ------------------------------------------------------------------------- files

struct Graph {
  int d, rounds, ndet, nedge;
  std::vector<std::array<int, 3>> e;   // {u, v, obs}; v = -1 is the boundary
};

// SPEC 3.9: line 1 "QECGRAPH v1 <D> <R> <NZDET> <NEDGE>", then NEDGE lines "<u> <v> <obs>".
Graph read_graph(const std::string& path) {
  std::ifstream in(path);
  if (!in) fatal(path + ": cannot open graph");
  Graph g{};
  std::string line, magic, ver;
  if (!std::getline(in, line)) fatal(path + ": empty graph file");
  {
    std::istringstream ss(line);
    std::string extra;
    if (!(ss >> magic >> ver >> g.d >> g.rounds >> g.ndet >> g.nedge) || (ss >> extra) ||
        magic != "QECGRAPH" || ver != "v1" || g.ndet <= 0 || g.nedge <= 0)
      fatal(path + ": bad graph header");
  }
  for (int i = 0; i < g.nedge; ++i) {
    std::array<int, 3> t{};
    std::string extra;
    if (!std::getline(in, line)) fatal(path + ": graph has fewer than NEDGE edge lines");
    std::istringstream ss(line);
    if (!(ss >> t[0] >> t[1] >> t[2]) || (ss >> extra) || t[0] < 0 || t[0] >= g.ndet ||
        t[1] < -1 || t[1] >= g.ndet || t[2] < 0 || t[2] > 1)
      fatal(path + ": bad graph line " + std::to_string(i + 2));
    g.e.push_back(t);
  }
  while (std::getline(in, line))
    if (line.find_first_not_of(" \t\r") != std::string::npos)
      fatal(path + ": graph has more than NEDGE edge lines");
  return g;
}

std::vector<uint8_t> read_file(const std::string& path) {
  std::ifstream in(path, std::ios::binary);
  if (!in) fatal(path + ": cannot open");
  return std::vector<uint8_t>(std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>());
}

// SPEC 6.2: NBYTES = ceil(ndet / 8) bytes per shot, Z detector zd at byte zd/8, bit zd%8.
std::vector<std::vector<uint8_t>> read_b8(const std::string& path, int ndet) {
  const size_t k = static_cast<size_t>((ndet + 7) / 8);
  const std::vector<uint8_t> raw = read_file(path);
  if (raw.size() % k != 0)
    fatal(path + ": bad .dets.b8 size " + std::to_string(raw.size()) + " for NBYTES " +
          std::to_string(k));
  std::vector<std::vector<uint8_t>> shots(raw.size() / k);
  for (size_t n = 0; n < shots.size(); ++n)
    shots[n].assign(raw.begin() + static_cast<long>(n * k), raw.begin() + static_cast<long>((n + 1) * k));
  return shots;
}

// ------------------------------------------------------------------------- streams

// Gap before a stream beat in --axi-stagger mode: 0 to 3 cycles, in rotation.
int stream_gap() { return stagger ? static_cast<int>(stream_n++ % 4) : 0; }

// SPEC 2.2: byte p of the shot is TDATA[8*(p%8)+7 : 8*(p%8)] of beat p/8, zero padded,
// TLAST on the last beat. Returns the cycle of the first s_axis handshake.
uint64_t send_shot(const std::vector<uint8_t>& dets) {
  const size_t nb = (dets.size() + 7) / 8;
  uint64_t first = 0;
  const uint64_t start = cyc;
  for (size_t w = 0; w < nb; ++w) {
    uint64_t data = 0;
    for (size_t p = 8 * w; p < dets.size() && p < 8 * w + 8; ++p)
      data |= static_cast<uint64_t>(dets[p]) << (8 * (p % 8));
    top->s_axis_tvalid = 0;
    idle_cycles(stream_gap());
    top->s_axis_tdata = data;
    top->s_axis_tkeep = 0xFF;
    top->s_axis_tlast = (w == nb - 1);
    top->s_axis_tvalid = 1;
    for (;;) {
      if (cyc - start > STREAM_LIMIT) fatal("s_axis timeout");
      eval_low();
      const bool hs = top->s_axis_tvalid && top->s_axis_tready;
      eval_high();
      if (hs) break;
    }
    if (w == 0) first = cyc;
  }
  top->s_axis_tvalid = 0;
  top->s_axis_tlast = 0;
  return first;
}

struct ShotResult {
  uint64_t header;
  std::vector<uint8_t> corr;   // corr[e] in {0, 1}, e in SPEC 3.5 edge order
  uint8_t pred;                // header bit 0, PRED_OBS0
  uint64_t last_cycle;         // cycle of the last m_axis handshake of this result
};

// One result from its RES_BEATS received beats; last_cycle is the current cycle.
ShotResult parse_result(const std::vector<uint64_t>& beats, int nedge) {
  const int res_beats = 1 + (nedge + 63) / 64;
  ShotResult r{};
  r.header = beats[0] ^ hdr_xor;
  r.pred = static_cast<uint8_t>(r.header & 1u);
  r.last_cycle = cyc;
  r.corr.assign(static_cast<size_t>(nedge), 0);
  for (int e = 0; e < 64 * (res_beats - 1); ++e) {
    const uint8_t bit = static_cast<uint8_t>((beats[1 + e / 64] >> (e % 64)) & 1u);
    if (e < nedge) r.corr[static_cast<size_t>(e)] = bit;
    else if (bit) fatal("m_axis edge bit " + std::to_string(e) + " set, NEDGE is " +
                        std::to_string(nedge));
  }
  return r;
}

// SPEC 2.3: one header beat, then ceil(nedge/64) edge beats, TLAST on the last
// (BATCH_LEN = 1).
ShotResult recv_result(int nedge) {
  const int res_beats = 1 + (nedge + 63) / 64;
  std::vector<uint64_t> beats;
  const uint64_t start = cyc;
  for (int i = 0;; ++i) {
    top->m_axis_tready = 0;
    idle_cycles(stream_gap());
    top->m_axis_tready = 1;
    uint64_t data = 0;
    bool last = false;
    unsigned keep = 0;
    for (;;) {
      if (cyc - start > STREAM_LIMIT) fatal("result timeout");
      eval_low();
      const bool hs = top->m_axis_tvalid && top->m_axis_tready;
      if (hs) {
        data = top->m_axis_tdata;
        last = top->m_axis_tlast;
        keep = top->m_axis_tkeep;
      }
      eval_high();
      if (hs) break;
    }
    top->m_axis_tready = 0;
    if (keep != 0xFF) fatal("m_axis TKEEP not 0xFF at beat " + std::to_string(i));
    beats.push_back(data);
    if (last) {
      if (i != res_beats - 1)
        fatal("m_axis TLAST at beat " + std::to_string(i) + ", expected " +
              std::to_string(res_beats - 1));
      break;
    }
  }
  return parse_result(beats, nedge);
}

// ------------------------------------------------------------------------- batch mode

// xorshift64 for the batch-mode stalls
uint64_t rng_state = 1;
uint64_t rnd() {
  rng_state ^= rng_state << 13;
  rng_state ^= rng_state >> 7;
  rng_state ^= rng_state << 17;
  return rng_state;
}

// Board-style streaming (SPEC 2.5 with BATCH_LEN = batch): every shot of the file in one cycle
// loop, producer and consumer interleaved with random stalls. TLAST must be 1 exactly on the
// last beat of result k when (k + 1) % batch == 0. Returns the results in order; first[n] is
// the cycle of shot n's first s_axis handshake.
std::vector<ShotResult> stream_batch(const std::vector<std::vector<uint8_t>>& shots, int nedge,
                                     unsigned batch, std::vector<uint64_t>& first) {
  const int res_beats = 1 + (nedge + 63) / 64;
  std::vector<ShotResult> out;
  std::vector<uint64_t> beats;
  size_t sn = 0, sw = 0;
  bool s_valid = false;
  uint64_t last_progress = cyc;
  first.assign(shots.size(), 0);
  while (out.size() < shots.size()) {
    if (cyc - last_progress > STREAM_LIMIT) fatal("batch stream timeout");
    if (!s_valid && sn < shots.size() && rnd() % 4 != 0) {
      const std::vector<uint8_t>& dets = shots[sn];
      const size_t nb = (dets.size() + 7) / 8;
      uint64_t data = 0;
      for (size_t p = 8 * sw; p < dets.size() && p < 8 * sw + 8; ++p)
        data |= static_cast<uint64_t>(dets[p]) << (8 * (p % 8));
      top->s_axis_tdata = data;
      top->s_axis_tkeep = 0xFF;
      top->s_axis_tlast = (sw == nb - 1);
      s_valid = true;
    }
    top->s_axis_tvalid = s_valid;
    top->m_axis_tready = (rnd() % 3 != 0);
    eval_low();
    const bool ihs = top->s_axis_tvalid && top->s_axis_tready;
    const bool ohs = top->m_axis_tvalid && top->m_axis_tready;
    const uint64_t odata = top->m_axis_tdata;
    const bool olast = top->m_axis_tlast;
    const unsigned okeep = top->m_axis_tkeep;
    eval_high();
    if (ihs) {
      if (sw == 0) first[sn] = cyc;
      s_valid = false;
      if (++sw == (shots[sn].size() + 7) / 8) {
        sw = 0;
        ++sn;
      }
      last_progress = cyc;
    }
    if (ohs) {
      if (okeep != 0xFF) fatal("m_axis TKEEP not 0xFF");
      beats.push_back(odata);
      const size_t k = out.size();
      const bool last_beat = static_cast<int>(beats.size()) == res_beats;
      const bool want = last_beat && (k + 1) % batch == 0;
      if (olast != want)
        fatal("m_axis TLAST " + std::to_string(olast) + " on result " + std::to_string(k) +
              " beat " + std::to_string(beats.size() - 1) + ", expected " + std::to_string(want) +
              " (BATCH_LEN " + std::to_string(batch) + ")");
      if (last_beat) {
        out.push_back(parse_result(beats, nedge));
        beats.clear();
      }
      last_progress = cyc;
    }
  }
  top->s_axis_tvalid = 0;
  top->s_axis_tlast = 0;
  top->m_axis_tready = 0;
  return out;
}

// ------------------------------------------------------------------------- invariant

std::string bits_of(const std::vector<uint8_t>& v) {
  std::string s;
  for (uint8_t b : v) s += b ? '1' : '0';
  return s;
}

// SPEC 3.6: the syndrome of corr equals the shot, and PRED_OBS0 is the XOR of obs over corr.
// Returns "" or the exact strings of model/invariant.py check_shot.
std::string check_invariant(const Graph& g, const std::vector<uint8_t>& dets, const ShotResult& r) {
  std::vector<uint8_t> want(static_cast<size_t>(g.ndet)), syn(static_cast<size_t>(g.ndet), 0);
  for (int zd = 0; zd < g.ndet; ++zd)
    want[static_cast<size_t>(zd)] = (dets[static_cast<size_t>(zd / 8)] >> (zd % 8)) & 1u;
  int obs = 0;
  for (int e = 0; e < g.nedge; ++e) {
    if (!r.corr[static_cast<size_t>(e)]) continue;
    const std::array<int, 3>& t = g.e[static_cast<size_t>(e)];
    syn[static_cast<size_t>(t[0])] ^= 1u;
    if (t[1] >= 0) syn[static_cast<size_t>(t[1])] ^= 1u;
    obs ^= t[2];
  }
  if (syn != want) return "syndrome mismatch: dets " + bits_of(want) + " corr " + bits_of(syn);
  if (r.pred != obs)
    return "observable mismatch: pred " + std::to_string(r.pred) + " corr " + std::to_string(obs);
  return "";
}

// ------------------------------------------------------------------------- counters

// SPEC 1.4: after S results (ENABLE = 0, BUSY = 0, no CLEAR), every counter equals the
// matching figure over the S result headers. HIST is compared bin by bin against the SPEC 1.3
// binning of the header CYCLES fields, which implies the HIST sum and CYCLES_MAX bin rules.
// A 32-bit counter whose expected value would saturate is not compared (SPEC 1.4 precondition).
// stub: skip the registers the Verilator stub does not implement. Returns one line per mismatch.
std::vector<std::string> check_counters(const std::vector<uint64_t>& headers, bool stub) {
  std::vector<std::string> bad;
  auto cmp = [&bad](const char* name, uint64_t got, uint64_t want) {
    if (got != want)
      bad.push_back(std::string(name) + " " + std::to_string(got) + " expected " + std::to_string(want));
  };
  auto cmp32 = [&cmp](const char* name, uint32_t off, uint64_t want) {
    if (want <= 0xFFFFFFFFull) cmp(name, axi_read(off), want);
  };
  const uint32_t hist_shift = axi_read(A_HIST_SHIFT) & 0x1Fu;
  uint64_t pred = 0, lerr = 0, ovf = 0, events = 0, cmax = 0, csum = 0;
  uint64_t hist[HIST_BINS] = {};
  for (uint64_t h : headers) {
    const uint64_t c = h >> 32;
    pred += h & 1u;
    lerr += (h >> 1) & 1u;
    ovf += (h >> 2) & 1u;
    events += (h >> 8) & 0xFFFFu;
    cmax = c > cmax ? c : cmax;
    csum = (csum > ~0ull - c) ? ~0ull : csum + c;   // CYCLES_SUM saturates at 2^64 - 1
    const uint64_t bin = c >> hist_shift, top_bin = HIST_BINS - 1;
    ++hist[bin < top_bin ? bin : top_bin];
  }
  const uint64_t s = headers.size();
  if (!stub) {
    cmp32("SHOTS_IN", A_SHOTS_IN, s);
    cmp32("SHOTS_DONE", A_SHOTS_DONE, s);
  }
  cmp32("LEN_ERRS", A_LEN_ERRS, lerr);
  cmp32("OVERFLOWS", A_OVERFLOWS, ovf);
  cmp32("PRED_ONES", A_PRED_ONES, pred);
  cmp32("EVENTS_TOTAL", A_EVENTS_TOTAL, events);
  if (s > 0) cmp32("CYCLES_LAST", A_CYCLES_LAST, headers.back() >> 32);
  cmp32("CYCLES_MAX", A_CYCLES_MAX, cmax);
  const uint64_t lo = axi_read(A_CYCLES_SUM_LO), hi = axi_read(A_CYCLES_SUM_HI);
  cmp("CYCLES_SUM", (hi << 32) | lo, csum);
  if (!stub)
    for (int k = 0; k < HIST_BINS; ++k) {
      const std::string name = "HIST[" + std::to_string(k) + "]";
      if (hist[k] <= 0xFFFFFFFFull)
        cmp(name.c_str(), axi_read(A_HIST0 + 4u * static_cast<uint32_t>(k)), hist[k]);
    }
  return bad;
}

// ------------------------------------------------------------------------- sha256 (FIPS 180-4)

struct Sha256 {
  uint32_t h[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                   0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
  uint8_t buf[64] = {};
  size_t used = 0;
  uint64_t total = 0;

  static uint32_t rotr(uint32_t x, int n) { return (x >> n) | (x << (32 - n)); }

  void block(const uint8_t* p) {
    static const uint32_t K[64] = {
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4,
        0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe,
        0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f,
        0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7,
        0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc,
        0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
        0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116,
        0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7,
        0xc67178f2};
    uint32_t w[64];
    for (int i = 0; i < 16; ++i)
      w[i] = (uint32_t(p[4 * i]) << 24) | (uint32_t(p[4 * i + 1]) << 16) |
             (uint32_t(p[4 * i + 2]) << 8) | uint32_t(p[4 * i + 3]);
    for (int i = 16; i < 64; ++i) {
      const uint32_t s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >> 3);
      const uint32_t s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >> 10);
      w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    uint32_t a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
    for (int i = 0; i < 64; ++i) {
      const uint32_t t1 = hh + (rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25)) + ((e & f) ^ (~e & g)) +
                          K[i] + w[i];
      const uint32_t t2 = (rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c));
      hh = g; g = f; f = e; e = d + t1; d = c; c = b; b = a; a = t1 + t2;
    }
    h[0] += a; h[1] += b; h[2] += c; h[3] += d; h[4] += e; h[5] += f; h[6] += g; h[7] += hh;
  }

  void update(const uint8_t* p, size_t n) {
    total += n;
    while (n > 0) {
      const size_t take = (64 - used < n) ? 64 - used : n;
      std::memcpy(buf + used, p, take);
      used += take; p += take; n -= take;
      if (used == 64) { block(buf); used = 0; }
    }
  }

  std::string hex() {
    const uint64_t bits = total * 8;
    const uint8_t one = 0x80, zero = 0;
    update(&one, 1);
    while (used != 56) update(&zero, 1);
    uint8_t len[8];
    for (int i = 0; i < 8; ++i) len[i] = static_cast<uint8_t>(bits >> (56 - 8 * i));
    update(len, 8);
    char out[65];
    for (int i = 0; i < 8; ++i) std::snprintf(out + 8 * i, 9, "%08x", h[i]);
    return std::string(out, 64);
  }
};

// ------------------------------------------------------------------------- output

std::string json_str(const std::string& s) {
  std::string o = "\"";
  for (char c : s) {
    if (c == '"' || c == '\\') { o += '\\'; o += c; }
    else if (static_cast<unsigned char>(c) < 0x20) {
      char b[8];
      std::snprintf(b, sizeof b, "\\u%04x", c);
      o += b;
    } else o += c;
  }
  return o + "\"";
}

std::string json_list(const std::vector<uint64_t>& v) {
  std::string s = "[";
  for (size_t i = 0; i < v.size(); ++i) s += (i ? ", " : "") + std::to_string(v[i]);
  return s + "]";
}

FILE* open_out(const std::string& path, const char* mode) {
  FILE* f = std::fopen(path.c_str(), mode);
  if (!f) fatal("cannot open " + path);
  return f;
}

std::string time_pst() {
  const std::time_t t = std::time(nullptr) - 8 * 3600;
  std::tm tm{};
  gmtime_r(&t, &tm);
  char b[32];
  std::strftime(b, sizeof b, "%Y-%m-%d %H:%M PST", &tm);
  return b;
}

[[noreturn]] void usage() {
  std::fprintf(stderr,
               "usage: Vqec_top --dets F.b8 --graph G.edges --out PREFIX [--max-shots N] "
               "[--axi-stagger] [--batch N [--batch-seed S]] [--trace F.fst]\n");
  std::exit(1);
}

}  // namespace

int main(int argc, char** argv) {
  Verilated::commandArgs(argc, argv);
  std::string dets_path, graph_path, prefix, trace_path;
  long long max_shots = -1;
  long long batch = 0;
  for (int i = 1; i < argc; ++i) {
    const std::string a = argv[i];
    const bool has_val = i + 1 < argc;
    if (a == "--dets" && has_val) {
      dets_path = argv[++i];
    } else if (a == "--graph" && has_val) {
      graph_path = argv[++i];
    } else if (a == "--out" && has_val) {
      prefix = argv[++i];
    } else if (a == "--max-shots" && has_val) {
      const char* s = argv[++i];
      char* end = nullptr;
      errno = 0;
      max_shots = std::strtoll(s, &end, 10);
      if (errno != 0 || end == s || *end != '\0' || max_shots < 0) usage();
    } else if (a == "--batch" && has_val) {
      const char* s = argv[++i];
      char* end = nullptr;
      errno = 0;
      batch = std::strtoll(s, &end, 10);
      if (errno != 0 || end == s || *end != '\0' || batch < 1 || batch > 0xFFFF) usage();
    } else if (a == "--batch-seed" && has_val) {
      const char* s = argv[++i];
      char* end = nullptr;
      errno = 0;
      rng_state = std::strtoull(s, &end, 10);
      if (errno != 0 || end == s || *end != '\0' || rng_state == 0) usage();
    } else if (a == "--axi-stagger") {
      stagger = true;
    } else if (a == "--trace" && has_val) {
      trace_path = argv[++i];
    } else if (a.rfind("+tb_hdr_xor=", 0) == 0) {
      const char* s = a.c_str() + std::strlen("+tb_hdr_xor=");
      char* end = nullptr;
      errno = 0;
      hdr_xor = std::strtoull(s, &end, 16);
      if (errno != 0 || end == s || *end != '\0') usage();
    } else if (!a.empty() && a[0] == '+') {
      // Verilator runtime option, already handled by commandArgs
    } else {
      usage();
    }
  }
  if (dets_path.empty() || graph_path.empty() || prefix.empty()) usage();
#if !VM_TRACE
  if (!trace_path.empty()) {
    std::fprintf(stderr, "tb_qec: built without trace support; use the trace build (make TRACE=1)\n");
    return 1;
  }
#endif

  const Graph g = read_graph(graph_path);
  std::vector<std::vector<uint8_t>> shots = read_b8(dets_path, g.ndet);
  if (max_shots >= 0 && static_cast<size_t>(max_shots) < shots.size())
    shots.resize(static_cast<size_t>(max_shots));

  top = new Vqec_top;
#if VM_TRACE
  if (!trace_path.empty()) {
    Verilated::traceEverOn(true);
    tfp = new VerilatedFstC;
    top->trace(tfp, 99);
    tfp->open(trace_path.c_str());
    trace_on = true;
  }
#endif

  // reset (synchronous, active low)
  top->aclk = 0;
  top->aresetn = 0;
  top->s_axi_awvalid = 0;
  top->s_axi_wvalid = 0;
  top->s_axi_bready = 0;
  top->s_axi_arvalid = 0;
  top->s_axi_rready = 0;
  top->s_axis_tvalid = 0;
  top->s_axis_tlast = 0;
  top->s_axis_tkeep = 0xFF;
  top->s_axis_tdata = 0;
  top->m_axis_tready = 0;
  idle_cycles(16);
  top->aresetn = 1;
  idle_cycles(4);

  const uint32_t id = axi_read(A_ID);
  std::printf("ID 0x%08x\n", id);
  const uint32_t bd = axi_read(A_D), br = axi_read(A_ROUNDS);
  if (bd != static_cast<uint32_t>(g.d) || br != static_cast<uint32_t>(g.rounds))
    fatal("graph d" + std::to_string(g.d) + "_r" + std::to_string(g.rounds) +
          " does not match build d" + std::to_string(bd) + "_r" + std::to_string(br));
  const uint32_t bnedge = axi_read(A_NEDGE), bres = axi_read(A_RES_BEATS);
  const uint32_t res_beats = 1u + static_cast<uint32_t>((g.nedge + 63) / 64);
  if (bnedge != static_cast<uint32_t>(g.nedge) || bres != res_beats)
    fatal("graph NEDGE " + std::to_string(g.nedge) + " RES_BEATS " + std::to_string(res_beats) +
          " does not match build NEDGE " + std::to_string(bnedge) + " RES_BEATS " +
          std::to_string(bres));
  // SPEC 2.5 step 1 also names NZDET and BEATS. The Verilator stub reads both as 0.
  const bool stub = (id == ID_STUB);
  if (!stub) {
    const uint32_t bnz = axi_read(A_NZDET), bbeats = axi_read(A_BEATS);
    const uint32_t beats_in = static_cast<uint32_t>((g.ndet + 63) / 64);
    if (bnz != static_cast<uint32_t>(g.ndet) || bbeats != beats_in)
      fatal("graph NZDET " + std::to_string(g.ndet) + " BEATS " + std::to_string(beats_in) +
            " does not match build NZDET " + std::to_string(bnz) + " BEATS " + std::to_string(bbeats));
  } else {
    std::printf("tb_qec: stub build (ID 0x%08x): NZDET, BEATS, SHOTS_IN, SHOTS_DONE and HIST "
                "not compared\n", id);
  }
  const uint32_t clk_mhz = axi_read(A_CLK_MHZ);

  // Start rule (SPEC 1.1, 1.2): BATCH_LEN while ENABLE = 0, then ENABLE once.
  const unsigned batch_len = batch > 0 ? static_cast<unsigned>(batch) : 1u;
  axi_write(A_BATCH_LEN, batch_len);
  mon_res_beats = static_cast<int>(res_beats);
  axi_write(A_CTRL, CTRL_ENABLE);
  std::vector<ShotResult> results;
  std::vector<uint64_t> firsts;
  if (batch > 0) {
    results = stream_batch(shots, g.nedge, batch_len, firsts);
  } else {
    for (size_t n = 0; n < shots.size(); ++n) {
      firsts.push_back(send_shot(shots[n]));
      results.push_back(recv_result(g.nedge));
    }
  }
  if (mon_el.size() < results.size() || mon_e1.size() < results.size())
    fatal("stream monitor saw " + std::to_string(mon_el.size()) + " input TLASTs and " +
          std::to_string(mon_e1.size()) + " headers for " + std::to_string(results.size()) +
          " results");

  FILE* fres = open_out(prefix + ".res.bin", "wb");
  FILE* fpred = open_out(prefix + ".pred.01", "w");
  FILE* fcorr = open_out(prefix + ".corr.01", "w");
  Sha256 res_sha;
  std::vector<uint64_t> cycles, tb_cycles, headers;
  uint64_t inv_fail = 0, len_err = 0, overflow = 0, hdr_fail = 0;
  for (size_t n = 0; n < shots.size(); ++n) {
    const uint64_t first = firsts[n];
    const ShotResult& r = results[n];
    // .res.bin: the received beats, little-endian (edge padding bits were checked to be 0).
    std::vector<uint64_t> beats(res_beats, 0);
    beats[0] = r.header;
    for (int e = 0; e < g.nedge; ++e)
      if (r.corr[static_cast<size_t>(e)]) beats[1 + e / 64] |= 1ULL << (e % 64);
    for (uint64_t b : beats) {
      uint8_t le[8];
      for (int k = 0; k < 8; ++k) le[k] = static_cast<uint8_t>(b >> (8 * k));
      std::fwrite(le, 1, 8, fres);
      res_sha.update(le, 8);
    }
    std::fprintf(fpred, "%u\n", r.pred);
    std::string line = bits_of(r.corr);
    line += '\n';
    std::fputs(line.c_str(), fcorr);
    headers.push_back(r.header);
    cycles.push_back(r.header >> 32);
    tb_cycles.push_back(r.last_cycle - first + 1);
    // SPEC 3.6: LEN_ERR or OVERFLOW is a logical error. The testbench never sends a wrong
    // length and OVERFLOW never fires (I5), so either flag fails the run, even on a zero shot.
    if ((r.header >> 1) & 1u) {
      std::fprintf(stderr, "tb_qec: LEN_ERR shot %zu: header 0x%016" PRIx64 "\n", n, r.header);
      ++len_err;
    }
    if ((r.header >> 2) & 1u) {
      std::fprintf(stderr, "tb_qec: OVERFLOW shot %zu: header 0x%016" PRIx64 "\n", n, r.header);
      ++overflow;
    }
    // SPEC 5.4 header fields (the stub does not implement SEQ, NUM_EVENTS or CYCLES)
    if (!stub) {
      uint64_t pop = 0;
      for (int zd = 0; zd < g.ndet; ++zd)
        pop += (shots[n][static_cast<size_t>(zd / 8)] >> (zd % 8)) & 1u;
      const uint64_t dl = mon_e1[n] - mon_el[n];
      const uint64_t want_cyc = dl > 0xFFFFFFFFull ? 0xFFFFFFFFull : dl;
      const struct { const char* name; uint64_t got, want; } f[] = {
          {"SEQ", (r.header >> 24) & 0xFFu, n % 256},
          {"NUM_EVENTS", (r.header >> 8) & 0xFFFFu, pop},
          {"reserved[7:3]", (r.header >> 3) & 0x1Fu, 0},
          {"CYCLES", r.header >> 32, want_cyc}};
      for (const auto& x : f)
        if (x.got != x.want) {
          std::fprintf(stderr, "tb_qec: HEADER shot %zu: %s %" PRIu64 " expected %" PRIu64 "\n",
                       n, x.name, x.got, x.want);
          ++hdr_fail;
          break;
        }
    }
    const std::string why = check_invariant(g, shots[n], r);
    if (!why.empty()) {
      std::fprintf(stderr, "tb_qec: INVARIANT shot %zu: %s\n", n, why.c_str());
      ++inv_fail;
    }
  }

  // Stop rule (SPEC 2.5 step 5): ENABLE = 0, wait for BUSY = 0, then read the counters.
  axi_write(A_CTRL, 0);
  const uint64_t stop = cyc;
  while (axi_read(A_STATUS) & STATUS_BUSY)
    if (cyc - stop > STREAM_LIMIT) fatal("STATUS.BUSY did not clear");
  const std::vector<std::string> counter_bad = check_counters(headers, stub);
  std::string counters_json = "{";
  {
    const struct { const char* name; uint32_t off; } regs[] = {
        {"SHOTS_IN", A_SHOTS_IN}, {"SHOTS_DONE", A_SHOTS_DONE}, {"LEN_ERRS", A_LEN_ERRS},
        {"OVERFLOWS", A_OVERFLOWS}, {"PRED_ONES", A_PRED_ONES}, {"EVENTS_TOTAL", A_EVENTS_TOTAL},
        {"CYCLES_LAST", A_CYCLES_LAST}, {"CYCLES_MAX", A_CYCLES_MAX},
        {"CYCLES_SUM_LO", A_CYCLES_SUM_LO}, {"CYCLES_SUM_HI", A_CYCLES_SUM_HI}};
    for (const auto& x : regs) {
      if (counters_json.size() > 1) counters_json += ", ";
      counters_json += "\"" + std::string(x.name) + "\": " + std::to_string(axi_read(x.off));
    }
    counters_json += "}";
  }
  for (const std::string& m : counter_bad) std::fprintf(stderr, "tb_qec: COUNTER %s\n", m.c_str());
  idle_cycles(4);
  if (std::fclose(fres) != 0 || std::fclose(fpred) != 0 || std::fclose(fcorr) != 0)
    fatal("write error on " + prefix + " outputs");

  Sha256 dets_sha;
  const std::vector<uint8_t> raw = read_file(dets_path);
  dets_sha.update(raw.data(), raw.size());
  uint64_t cmax = 0, csum = 0;
  for (uint64_t c : cycles) { cmax = c > cmax ? c : cmax; csum += c; }
  const double cmean = cycles.empty() ? 0.0 : static_cast<double>(csum) / static_cast<double>(cycles.size());
  char idhex[16];
  std::snprintf(idhex, sizeof idhex, "0x%08x", id);
  char meanbuf[32];
  std::snprintf(meanbuf, sizeof meanbuf, "%.3f", cmean);

  FILE* fj = open_out(prefix + ".json", "w");
  std::fprintf(fj,
               "{\"tool\": \"tb_qec\", \"source\": \"verilator\", \"d\": %d, \"rounds\": %d, "
               "\"num_det\": %d, \"num_edges\": %d, \"shots\": %zu, \"id\": \"%s\", "
               "\"clk_mhz\": %u, \"cycles\": %s, \"cycles_max\": %" PRIu64 ", "
               "\"cycles_mean\": %s, \"tb_cycles\": %s, \"invariant_fail\": %" PRIu64 ", "
               "\"len_err\": %" PRIu64 ", \"overflow\": %" PRIu64 ", \"dets_file\": %s, "
               "\"dets_sha256\": \"%s\", \"res_sha256\": \"%s\", \"time_pst\": \"%s\", "
               "\"batch\": %u, \"header_fail\": %" PRIu64 ", \"counters\": %s}\n",
               g.d, g.rounds, g.ndet, g.nedge, shots.size(), idhex, clk_mhz,
               json_list(cycles).c_str(), cmax, meanbuf, json_list(tb_cycles).c_str(), inv_fail,
               len_err, overflow, json_str(dets_path).c_str(), dets_sha.hex().c_str(),
               res_sha.hex().c_str(), time_pst().c_str(), batch_len, hdr_fail,
               counters_json.c_str());
  if (std::fclose(fj) != 0) fatal("write error on " + prefix + ".json");

  top->final();
#if VM_TRACE
  if (tfp) {
    tfp->close();
    delete tfp;
  }
#endif
  delete top;
  if (hdr_fail) std::printf("%" PRIu64 " header field failure(s)\n", hdr_fail);
  std::printf("done %zu shot(s), %" PRIu64 " invariant failure(s), %" PRIu64 " LEN_ERR, %" PRIu64
              " OVERFLOW, %zu counter mismatch(es), %" PRIu64 " cycles simulated\n",
              shots.size(), inv_fail, len_err, overflow, counter_bad.size(), cyc);
  return (inv_fail || len_err || overflow || hdr_fail || !counter_bad.empty()) ? 3 : 0;
}
