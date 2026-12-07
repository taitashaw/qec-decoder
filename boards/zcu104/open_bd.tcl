# Opens the finished project's block design qec_bd with a clean, regenerated layout
# (run by open_bd.sh in the GUI; also runs in batch mode as a check, without the window).
#   -tclargs OUT_DIR    the build's output directory (holds vivado/qec_zcu104.xpr)
# The layout is only the drawing; the design (.bd) is not changed, and nothing is saved.
# Environment: QEC_GUI=1 (set by open_bd.sh) also redraws the layout once the window has its
# full size, so the drawing fills the canvas.
set out [file normalize [lindex $argv 0]]
set xpr $out/vivado/qec_zcu104.xpr
set rc [catch {
  open_project $xpr
  open_bd_design [get_files qec_bd.bd]
  regenerate_bd_layout
} err]
if {$rc} { puts "OPEN_BD_ERROR: $err"; return }
puts "OPEN_BD_OK $xpr"
foreach c [lsort [get_bd_cells]] { puts "OPEN_BD_CELL $c [get_property VLNV $c]" }
foreach s [get_bd_addr_segs -of_objects [get_bd_addr_spaces ps/Data]] {
  puts "OPEN_BD_ADDR $s offset [get_property OFFSET $s] range [get_property RANGE $s]"
}

proc qec_relayout {} {
  if {[catch {regenerate_bd_layout} e]} { puts "OPEN_BD_LAYOUT_ERROR: $e" } else { puts "OPEN_BD_LAYOUT regenerated" }
}
if {[info exists ::env(QEC_GUI)] && $::env(QEC_GUI) eq "1"} { after 6000 qec_relayout }
