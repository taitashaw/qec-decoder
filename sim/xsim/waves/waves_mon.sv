// waves_mon.sv: WAVES-ONLY event probe for the XSim wave views (sim/xsim/waves).
//
// It is elaborated as a second top-level module next to the unchanged
// sim/xsim/tb_funcsim.sv. It only READS testbench signals through hierarchical
// references and prints one "EVENT <name> <time_ps>" line per event. It drives
// nothing, so the DUT, the testbench and the shot run are exactly those of
// tb_funcsim alone. Every signal it reads is a testbench net on a qec_top port, so
// the same file serves the gate and the RTL snapshot.
//
// Handshake events (valid && ready) are reported at the rising aclk edge where the
// handshake completes, with the values sampled just before that edge (the testbench
// changes its inputs at the falling edge). Level events are reported when the signal
// rises.
//   aresetn_rise  aresetn goes high
//   first_in      first s_axis handshake
//   last_in       first s_axis handshake with tlast
//   first_out     first m_axis handshake
//   irq_rise      irq goes high; "none" at the end of the run if it never did
`timescale 1ps / 1ps   // $time below is then exact in ps
module waves_mon;
  bit seen_rst = 0, seen_first_in = 0, seen_last_in = 0, seen_first_out = 0, seen_irq = 0;

  task automatic ev(input string name);
    $display("EVENT %s %0d", name, $time);
  endtask

  always @(posedge tb_funcsim.aclk) begin
    if (tb_funcsim.s_tvalid && tb_funcsim.s_tready) begin
      if (!seen_first_in) begin seen_first_in = 1; ev("first_in"); end
      if (tb_funcsim.s_tlast && !seen_last_in) begin seen_last_in = 1; ev("last_in"); end
    end
    if (tb_funcsim.m_tvalid && tb_funcsim.m_tready && !seen_first_out) begin
      seen_first_out = 1; ev("first_out");
    end
  end

  always @(posedge tb_funcsim.aresetn) if (!seen_rst) begin seen_rst = 1; ev("aresetn_rise"); end
  always @(posedge tb_funcsim.irq) if (!seen_irq) begin seen_irq = 1; ev("irq_rise"); end

  final if (!seen_irq) $display("EVENT irq_rise none");
endmodule
