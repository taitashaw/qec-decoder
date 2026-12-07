# view_rtl.tcl: XSim wave view of the qec_top RTL, d = 3, MODE cc (rtl/*.sv with
# -d QEC_D=3 -d QEC_ROUNDS=1) driven by the unchanged shot host sim/xsim/tb_funcsim.sv,
# one shot (NSHOTS=1, see build_waves.sh).
#
# GUI:   open_waves.sh rtl   (xsim --gui rtl_d3_cc.wdb -tclbatch view_rtl.tcl)
# batch: build_waves.sh run rtl   (WAVES_MODE=log: logs only these rows, runs the shot)
#        build_waves.sh probe rtl (WAVES_MODE=check: every row path must exist)
#        build_waves.sh wcfg rtl  (WAVES_MODE=build: writes view_rtl_<part>.wcfg)
#
# Groups 0 to 4 are the same 25 qec_top port rows as view_gate.tcl. Group 5 shows the decoder
# core (SPEC 4.4 to 4.7): the qec_ctrl FSM state register (enum state_t of rtl/qec_ctrl.sv,
# 4 bits: 0 S_IDLE, 1 S_LOAD, 2 S_SETTLE, 3 S_GROW, 4 S_MERGE, 5 S_REBUILD, 6 S_REFLOOD,
# 7 S_PEEL1, 8 S_PEEL2, 9 S_DONE; XSim shows the names), the growth counter NITER
# (u_ctrl.grow_steps) and the RED_LAT wait counter, the busy and odd OR trees, the syndrome copy,
# the full-edge vector and the result. The view has 35 rows.
#
# Group colours avoid the XSim value-state colours (red X, orange U, blue Z, grey, yellow cursor).
set here [file normalize [file dirname [info script]]]
set view rtl
source $here/waves_common.tcl

set D /tb_funcsim/dut
set C $D/u_core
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
  [list "5 decoder core" #FFA0D0 [list \
     [list u_ctrl.state      ""       $C/u_ctrl/state] \
     [list u_ctrl.grow_steps unsigned $C/u_ctrl/grow_steps] \
     [list u_ctrl.wait_cnt   unsigned $C/u_ctrl/wait_cnt] \
     [list u_core.syn_q      bin      $C/syn_q] \
     [list u_core.busy_any   ""       $C/busy_any] \
     [list u_core.odd_any    ""       $C/odd_any] \
     [list u_core.e_full     bin      $C/e_full] \
     [list u_core.res_valid  ""       $C/res_valid] \
     [list u_core.res_edges  bin      $C/res_edges] \
     [list u_core.res_obs0   ""       $C/res_obs0]]] \
]

# Marker and zoom times in ps, measured in this simulation: events_rtl.txt, made by
# make_events.py from the EVENT lines of waves_mon.sv in run_rtl_d3_cc.log (build_waves.sh run).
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
