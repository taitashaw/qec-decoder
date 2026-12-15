# Open the ALINX 4EV project and its block design in Vivado GUI mode.
if {[llength $argv] != 1} {
  error "usage: vivado -mode gui -source open_hw.tcl -tclargs PROJECT_XPR"
}

set xpr [file normalize [lindex $argv 0]]
open_project $xpr
open_bd_design [get_files qec_bd.bd]
regenerate_bd_layout

