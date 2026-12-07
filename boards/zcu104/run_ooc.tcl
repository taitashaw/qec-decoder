# qec_top out-of-context synthesis, place and route on xczu7ev-ffvc1156-2-e.
# Usage: vivado -mode batch -source run_ooc.tcl -tclargs D ROUNDS CLK_NS OUT
# Env: QEC_RTL_DIR (default <project root>/rtl).
if {[llength $argv] != 4} {
  puts "ERROR: run_ooc.tcl needs -tclargs D ROUNDS CLK_NS OUT"
  exit 1
}
lassign $argv D ROUNDS CLK_NS out
set out [file normalize $out]
set Q   [file normalize [file dirname [info script]]/../..]
if {[info exists env(QEC_RTL_DIR)] && $env(QEC_RTL_DIR) ne ""} {
  set rtl [file normalize $env(QEC_RTL_DIR)]
} else {
  set rtl $Q/rtl
}
set_param general.maxThreads 4
set part xczu7ev-ffvc1156-2-e
file mkdir $out

# Sources: qec_pkg.sv first when present, then every other *.sv and *.v except tb_*, sorted.
set srcs {}
if {[file exists $rtl/qec_pkg.sv]} {
  lappend srcs $rtl/qec_pkg.sv
}
foreach f [lsort [concat [glob -nocomplain $rtl/*.sv] [glob -nocomplain $rtl/*.v]]] {
  set name [file tail $f]
  if {$name eq "qec_pkg.sv" || [string match tb_* $name]} { continue }
  lappend srcs $f
}
foreach f $srcs {
  if {[file extension $f] eq ".sv"} {
    read_verilog -sv $f
  } else {
    read_verilog $f
  }
}

set fh [open $out/ooc.xdc w]
puts $fh "create_clock -period $CLK_NS -name aclk \[get_ports aclk\]"
close $fh
read_xdc -mode out_of_context $out/ooc.xdc

synth_design -top qec_top -part $part -mode out_of_context -flatten_hierarchy rebuilt \
  -verilog_define QEC_D=$D -verilog_define QEC_ROUNDS=$ROUNDS
write_checkpoint -force $out/post_synth.dcp
report_utilization -file $out/util_synth.rpt
report_timing_summary -max_paths 10 -file $out/timing_synth.rpt

opt_design
place_design
phys_opt_design
route_design
write_checkpoint -force $out/post_route.dcp
report_timing_summary -max_paths 20 -report_unconstrained -file $out/timing_route.rpt
report_utilization -file $out/util_route.rpt
report_utilization -hierarchical -file $out/util_route_hier.rpt
report_drc -file $out/drc_route.rpt
report_methodology -file $out/methodology_route.rpt
report_power -file $out/power_route.rpt
write_verilog -force -mode funcsim $out/qec_top_funcsim.v

set wns [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -setup]]
set whs [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -hold]]
set fh [open $out/summary.txt w]
puts $fh "D $D"
puts $fh "ROUNDS $ROUNDS"
puts $fh "CLK_NS $CLK_NS"
puts $fh "WNS $wns"
puts $fh "WHS $whs"
close $fh
puts "QEC_OOC_DONE D=$D ROUNDS=$ROUNDS WNS=$wns WHS=$whs"
