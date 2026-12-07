# view_gate.tcl: XSim wave view of the post-route netlist of qec_top, d = 3, MODE cc
# (build/ooc/d3_r1/qec_top_funcsim.v, Vivado write_verilog -mode funcsim, no timing) driven by the
# unchanged shot host sim/xsim/tb_funcsim.sv, one shot (NSHOTS=1, see build_waves.sh).
#
# GUI:   open_waves.sh gate   (xsim --gui gate_d3_cc.wdb -tclbatch view_gate.tcl)
# batch: build_waves.sh run gate   (WAVES_MODE=log: logs only these rows, runs the shot)
#        build_waves.sh probe gate (WAVES_MODE=check: every row path must exist)
#        build_waves.sh wcfg gate  (WAVES_MODE=build: writes view_gate_<part>.wcfg)
#
# Rows are the 25 qec_top ports below; their names survive in the netlist. Internal state has no
# group here: the netlist splits the decoder registers into LUT and FDRE nets with generated
# names, so the decoder core group is in view_rtl.tcl only.
#
# Group colours avoid the XSim value-state colours (red X, orange U, blue Z, grey, yellow cursor).
set here [file normalize [file dirname [info script]]]
set view gate
source $here/waves_common.tcl

set D /tb_funcsim/dut
set groups [list \
  [list "0 clock and reset" #00FF00 [list \
     [list aclk          ""  $D/aclk] \
     [list aresetn       ""  $D/aresetn]]] \
  [list "1 AXI-Lite" #FF55FF [list \
     [list s_axi_awaddr  hex $D/s_axi_awaddr] \
     [list s_axi_awvalid ""  $D/s_axi_awvalid] \
     [list s_axi_awready ""  $D/s_axi_awready] \
     [list s_axi_wdata   hex $D/s_axi_wdata] \
     [list s_axi_wvalid  ""  $D/s_axi_wvalid] \
     [list s_axi_wready  ""  $D/s_axi_wready] \
     [list s_axi_bvalid  ""  $D/s_axi_bvalid] \
     [list s_axi_bready  ""  $D/s_axi_bready] \
     [list s_axi_araddr  hex $D/s_axi_araddr] \
     [list s_axi_arvalid ""  $D/s_axi_arvalid] \
     [list s_axi_arready ""  $D/s_axi_arready] \
     [list s_axi_rdata   hex $D/s_axi_rdata] \
     [list s_axi_rvalid  ""  $D/s_axi_rvalid] \
     [list s_axi_rready  ""  $D/s_axi_rready]]] \
  [list "2 syndrome in" #00FFFF [list \
     [list s_axis_tdata  hex $D/s_axis_tdata] \
     [list s_axis_tvalid ""  $D/s_axis_tvalid] \
     [list s_axis_tready ""  $D/s_axis_tready] \
     [list s_axis_tlast  ""  $D/s_axis_tlast]]] \
  [list "3 result out" #B58CFF [list \
     [list m_axis_tdata  hex $D/m_axis_tdata] \
     [list m_axis_tvalid ""  $D/m_axis_tvalid] \
     [list m_axis_tready ""  $D/m_axis_tready] \
     [list m_axis_tlast  ""  $D/m_axis_tlast]]] \
  [list "4 interrupt" #20C0A0 [list \
     [list irq           ""  $D/irq]]] \
]

# Marker and zoom times in ps, measured in this simulation: events_gate.txt, made by
# make_events.py from the EVENT lines of waves_mon.sv in run_gate_d3_cc.log (build_waves.sh run).
# The file is read when the view is sourced; it does not exist yet during the first run (log
# mode needs no parts), and build mode stops with an ERROR line without it.
#   overview  0 to irq_rise + 200000 ps (first_out + 200000 ps when irq never rose)
#   ingest    first_in - 100000 ps to last_in + 100000 ps
#   result    last_in to first_out + 100000 ps
set parts {}
set evfile $here/events_$view.txt
if {[file exists $evfile]} {
  set f [open $evfile r]
  foreach line [split [read $f] "\n"] {
    if {[llength $line] == 2} { set ev([lindex $line 0]) [lindex $line 1] }
  }
  close $f
  set ov_end [expr {$ev(first_out) + 200000}]
  set ov_marks [list [list "A aresetn" $ev(aresetn_rise)] [list "I first in" $ev(first_in)] \
                     [list "O first out" $ev(first_out)]]
  if {$ev(irq_rise) ne "none"} {
    set ov_end [expr {$ev(irq_rise) + 200000}]
    lappend ov_marks [list "Q irq" $ev(irq_rise)]
  }
  set parts [list \
    [list overview 0 $ov_end $ev(first_out) $ov_marks] \
    [list ingest [expr {$ev(first_in) - 100000}] [expr {$ev(last_in) + 100000}] $ev(first_in) \
       [list [list "I first in" $ev(first_in)] [list "L last in" $ev(last_in)]]] \
    [list result $ev(last_in) [expr {$ev(first_out) + 100000}] $ev(first_out) \
       [list [list "L last in" $ev(last_in)] [list "O first out" $ev(first_out)]]] \
  ]
} elseif {[info exists ::env(WAVES_MODE)] && $::env(WAVES_MODE) eq "build"} {
  puts "ERROR: missing $evfile (build_waves.sh run $view writes it)"
  quit
}

wv_main
