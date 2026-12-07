// qec_reduce: two-stage pipelined OR tree (RED_LAT = 2).
// Stage 1 registers the OR of each group of 64 inputs. Stage 2 registers the OR of the
// group results (at most 64 groups, so N up to 4096). out at edge c+2 is the OR of in
// sampled at edge c.
module qec_reduce #(parameter int N = 4) (
  input  logic         clk,
  input  logic [N-1:0] in,
  output logic         out
);
  localparam int G = (N + 63) / 64;
  logic [G-1:0] grp;

  if (N > 4096) begin : g_too_wide
    $error("qec_reduce: N = %0d exceeds 4096", N);
  end

  for (genvar g = 0; g < G; g++) begin : g_grp
    localparam int LO = g * 64;
    localparam int HI = (LO + 63 < N) ? LO + 63 : N - 1;
    always_ff @(posedge clk) grp[g] <= |in[HI:LO];
  end

  always_ff @(posedge clk) out <= |grp;
endmodule
