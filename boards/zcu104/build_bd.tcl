# qec on the AMD ZCU104 (xczu7ev-ffvc1156-2-e): project, block design, bitstream, reports.
#
#   vivado -mode batch -nojournal -source build_bd.tcl -tclargs RTL_DIR OUT_DIR [JOBS]
#   (normally through build.sh, which adds the memory cap and the log)
#
# RTL_DIR  holds qec_axi.v (plain Verilog-2001 top, SPEC.md section 5) and any inner modules
#          (*.v, *.sv, headers *.vh / *.svh, memory images *.mem). Not recursive. Files named
#          tb_* or *_tb.v / *_tb.sv are left out (testbenches).
# OUT_DIR  receives:
#   vivado/qec_zcu104.xpr    the project (block design qec_bd, top qec_bd_wrapper)
#   reports/                 post-synthesis and post-route reports
#   qec_zcu104.bit           the bitstream (copied from the impl_1 run)
#   qec_zcu104.xsa           the hardware platform (write_hw_platform -fixed -include_bit)
#   qec_bd_export.tcl        write_bd_tcl of the block design, for the record
#   SUMMARY.txt              timing, utilisation, clock, windows, bitstream size and sha256
# JOBS     parallel jobs for the runs (default 4)
# Environment (defaults in brackets): QEC_D [3], QEC_ROUNDS [1], QEC_PL0_MHZ [150],
#   QEC_SYNTH_STRATEGY, QEC_IMPL_STRATEGY (Vivado run strategy names),
#   QEC_STOP_AFTER_BD [0]: 1 stops after validate_bd_design and write_bd_tcl (exit 0, no
#   synthesis, no SUMMARY.txt), to check the block design alone.
# Before the flow, SUMMARY.txt, the .bit and the .xsa in OUT_DIR are deleted, so a failed run
# never leaves an older build's files behind. SUMMARY.txt records the sha256 of every RTL
# file, the git HEAD of the RTL directory and the framer BEATS.
#
# Block design qec_bd (SPEC.md section 1.5):
#   ps         zynq_ultra_ps_e with the ZCU104 board preset. M_AXI_HPM0_FPD (32-bit data) for
#              control, S_AXI_HP0_FPD and S_AXI_HP1_FPD for DMA data; every other PS AXI port
#              off. pl_clk0 at QEC_PL0_MHZ. pl_ps_irq0 on.
#   rst_pl0    proc_sys_reset on pl_clk0 from pl_resetn0
#   sc_ctl     SmartConnect 1 SI x 2 MI: HPM0_FPD to qec/s_axi and axi_dma_0/S_AXI_LITE
#   axi_dma_0  AXI DMA, simple mode, 64-bit streams, 26-bit length register
#   sc_mm2s    SmartConnect 1x1: axi_dma_0/M_AXI_MM2S to ps/S_AXI_HP0_FPD
#   sc_s2mm    SmartConnect 1x1: axi_dma_0/M_AXI_S2MM to ps/S_AXI_HP1_FPD
#   mm2s_framer module reference qec_mm2s_framer (boards/zcu104/hdl, no address), parameter
#              BEATS = ceil_div(NZDET, 64): TLAST on every BEATS-th beat of the MM2S stream, since
#              the Simple-mode DMA sets TLAST only at the end of a transfer (SPEC.md 1.5)
#   qec        module reference qec_axi (s_axi at 0xA000_0000, 4 KB), syndromes from mm2s_framer,
#              results to the DMA
#   irq_cc     concat of 3: In0 mm2s_introut, In1 s2mm_introut, In2 qec/irq (SPEC 5.4: qec irq is
#              the third xlconcat input after the two DMA interrupts) to pl_ps_irq0
#   axi_dma_0/S_AXI_LITE at 0xA001_0000, 64 KB.
# Every connection is an explicit connect_bd_intf_net / connect_bd_net (no apply_bd_automation
# on the AXI buses: repeated automation left an orphan SmartConnect in an earlier build).
# Exit codes: 0 all good, 1 a Tcl error (flow failure), 2 bitstream written but timing not met.

set part  xczu7ev-ffvc1156-2-e
set board xilinx.com:zcu104:part0:1.1
set pname qec_zcu104
set bdname qec_bd
set QEC_BASE  0xA0000000
set QEC_RANGE 4K
set DMA_BASE  0xA0010000
set DMA_RANGE 64K
set DDR_LOW_RANGE 2G

proc env_int {name default} {
  if {[info exists ::env($name)] && $::env($name) ne ""} { set v $::env($name) } else { set v $default }
  if {![string is integer -strict $v]} { error "$name is '$v', expected an integer" }
  return $v
}
set QEC_D       [env_int QEC_D 3]
set QEC_ROUNDS  [env_int QEC_ROUNDS 1]
set PL0_MHZ     [env_int QEC_PL0_MHZ 150]
set STOP_AFTER_BD [env_int QEC_STOP_AFTER_BD 0]
if {$QEC_D < 3 || $QEC_D % 2 == 0} { error "QEC_D is $QEC_D, expected an odd number >= 3" }
if {$QEC_ROUNDS != 1 && $QEC_ROUNDS != $QEC_D} { error "QEC_ROUNDS is $QEC_ROUNDS, expected 1 or QEC_D ($QEC_D)" }
# SPEC.md 2.1: NZT layers of (D*D - 1) / 2 Z detectors, BEATS = ceil_div(NZDET, 64)
set NZT    [expr {$QEC_ROUNDS == 1 ? 1 : $QEC_ROUNDS + 1}]
set NZDET  [expr {$NZT * ($QEC_D * $QEC_D - 1) / 2}]
set BEATS  [expr {($NZDET + 63) / 64}]
set FRAMER_V [file normalize [file join [file dirname [info script]] hdl qec_mm2s_framer.v]]

if {[llength $argv] < 2} { error "usage: -tclargs RTL_DIR OUT_DIR \[JOBS\]" }
set rtl  [file normalize [lindex $argv 0]]
set out  [file normalize [lindex $argv 1]]
set jobs [expr {[llength $argv] > 2 ? [lindex $argv 2] : 4}]
set proj $out/vivado
set rpt  $out/reports
file mkdir $out $rpt
# outputs of an earlier run: gone before this one starts
foreach f [list $out/SUMMARY.txt $out/$pname.bit $out/$pname.xsa] {
  if {[file exists $f]} { file delete -force $f; puts "QEC_FLOW deleted old $f" }
}
puts "QEC_FLOW rtl_dir $rtl"
puts "QEC_FLOW out_dir $out"
puts "QEC_FLOW jobs $jobs"
puts "QEC_FLOW vivado [version -short]"
puts "QEC_FLOW QEC_D $QEC_D QEC_ROUNDS $QEC_ROUNDS QEC_PL0_MHZ $PL0_MHZ"
puts "QEC_FLOW NZDET $NZDET BEATS $BEATS framer $FRAMER_V"

proc ip_vlnv {name} {
  set defs [lsort -decreasing [get_ipdefs -all "xilinx.com:ip:${name}:*"]]
  if {[llength $defs] == 0} { error "IP $name not found in this Vivado installation" }
  return [lindex $defs 0]
}
# the interrupt concat: xlconcat, or the inline ilconcat if xlconcat is absent
proc concat_vlnv {} {
  if {![catch {ip_vlnv xlconcat} v]} { return $v }
  set defs [lsort -decreasing [get_ipdefs -all "xilinx.com:*:ilconcat:*"]]
  if {[llength $defs] == 0} { error "neither xlconcat nor ilconcat found in this Vivado installation" }
  return [lindex $defs 0]
}
# a block-design RANGE as bytes ("4K", "64K", "2G" or a number)
proc range_bytes {r} {
  if {[string is wideinteger -strict $r]} { return $r }
  if {[regexp {^([0-9]+)\s*([KMG])$} $r -> n u]} {
    return [expr {wide($n) * [dict get {K 1024 M 1048576 G 1073741824} $u]}]
  }
  error "range '$r' not understood"
}
proc hdr {msg} { puts "QEC_STEP ---- $msg ([clock format [clock seconds] -format {%Y-%m-%d %H:%M:%S} -timezone :America/Los_Angeles] PST)" }

# ------------------------------------------------------------------ the RTL files
hdr "collect RTL"
if {![file isdirectory $rtl]} { error "RTL_DIR $rtl is not a directory" }
if {![file exists $rtl/qec_axi.v]} { error "$rtl/qec_axi.v is missing (SPEC.md section 5: the top is rtl/qec_axi.v)" }
set fh [open $rtl/qec_axi.v r]; set topsrc [read $fh]; close $fh
if {![regexp {(?n)^\s*module\s+qec_axi\M} $topsrc]} { error "$rtl/qec_axi.v does not declare module qec_axi" }
set hdl {}; set hdrs {}; set mems {}; set skipped {}
foreach f [lsort [glob -nocomplain -types f -directory $rtl *]] {
  set t [file tail $f]
  if {[regexp {^tb_|_tb\.s?v$} $t]} { lappend skipped $t; continue }
  switch -glob -- $t {
    *.v - *.sv     { lappend hdl $f }
    *.vh - *.svh   { lappend hdrs $f }
    *.mem          { lappend mems $f }
    default        { lappend skipped $t }
  }
}
foreach f $hdl  { puts "QEC_RTL hdl    $f" }
foreach f $hdrs { puts "QEC_RTL header $f" }
foreach f $mems { puts "QEC_RTL mem    $f" }
foreach f $skipped { puts "QEC_RTL skipped $f" }
if {![file exists $FRAMER_V]} { error "MM2S framer $FRAMER_V is missing" }
# provenance for SUMMARY.txt: sha256 of each RTL file and the git HEAD of the RTL directory
set rtl_sha {}
foreach f [lsort [concat $hdl $hdrs $mems]] {
  lappend rtl_sha [list [file tail $f] [lindex [exec sha256sum $f] 0]]
}
set framer_sha [lindex [exec sha256sum $FRAMER_V] 0]
if {[catch {exec git -C $rtl rev-parse HEAD} git_head]} { set git_head "not a git checkout" }
if {[catch {exec git -C $rtl status --porcelain --untracked-files=no -- .} git_dirty]} { set git_dirty "" }
set git_state [expr {$git_dirty eq "" ? "clean" : "modified"}]
puts "QEC_RTL git_head $git_head ($git_state)"

# ------------------------------------------------------------------ the project
hdr "create project"
if {[lsearch -exact [get_board_parts -quiet *zcu104*] $board] < 0} {
  error "board part $board is not installed (found: [get_board_parts -quiet *zcu104*])"
}
create_project -force $pname $proj -part $part
set_property board_part $board [current_project]
set_property target_language Verilog [current_project]
set_property default_lib xil_defaultlib [current_project]
puts "QEC_FLOW board_part [get_property board_part [current_project]] part [get_property part [current_project]]"

add_files -norecurse -fileset sources_1 $hdl
foreach f $hdl {
  if {[file extension $f] eq ".sv"} { set_property file_type SystemVerilog [get_files $f] }
}
if {[file extension $rtl/qec_axi.v] eq ".v"} { set_property file_type Verilog [get_files $rtl/qec_axi.v] }
if {[llength $hdrs]} {
  add_files -norecurse -fileset sources_1 $hdrs
  foreach f $hdrs { set_property file_type {Verilog Header} [get_files $f] }
}
if {[llength $mems]} { add_files -norecurse -fileset sources_1 $mems }
add_files -norecurse -fileset sources_1 $FRAMER_V
set_property file_type Verilog [get_files $FRAMER_V]
set_property include_dirs [list $rtl] [get_filesets sources_1]
# SYNTHESIS: lets the RTL keep simulation-only code under `ifndef SYNTHESIS.
# QEC_D, QEC_ROUNDS, QEC_CLK_MHZ: read by rtl/qec_pkg.sv (one bitstream per D and ROUNDS).
set vdefs [list SYNTHESIS QEC_D=$QEC_D QEC_ROUNDS=$QEC_ROUNDS QEC_CLK_MHZ=$PL0_MHZ]
set_property verilog_define $vdefs [get_filesets sources_1]
puts "QEC_FLOW verilog_define [get_property verilog_define [get_filesets sources_1]]"
update_compile_order -fileset sources_1

# ------------------------------------------------------------------ block design
hdr "block design $bdname"
create_bd_design $bdname
current_bd_design $bdname

# the PS with the board preset, then HPM0_FPD (32-bit), HP0_FPD, HP1_FPD and pl_clk0
set ps [create_bd_cell -type ip -vlnv [ip_vlnv zynq_ultra_ps_e] ps]
apply_bd_automation -rule xilinx.com:bd_rule:zynq_ultra_ps_e -config {apply_board_preset "1"} $ps
set_property -dict [list \
  CONFIG.PSU__USE__M_AXI_GP0 {1} CONFIG.PSU__MAXIGP0__DATA_WIDTH {32} \
  CONFIG.PSU__USE__M_AXI_GP1 {0} CONFIG.PSU__USE__M_AXI_GP2 {0} \
  CONFIG.PSU__USE__S_AXI_GP0 {0} CONFIG.PSU__USE__S_AXI_GP1 {0} CONFIG.PSU__USE__S_AXI_GP2 {1} \
  CONFIG.PSU__USE__S_AXI_GP3 {1} CONFIG.PSU__USE__S_AXI_GP4 {0} CONFIG.PSU__USE__S_AXI_GP5 {0} \
  CONFIG.PSU__USE__S_AXI_GP6 {0} CONFIG.PSU__USE__S_AXI_ACP {0} CONFIG.PSU__USE__S_AXI_ACE {0} \
  CONFIG.PSU__FPGA_PL0_ENABLE {1} CONFIG.PSU__CRL_APB__PL0_REF_CTRL__FREQMHZ $PL0_MHZ \
  CONFIG.PSU__FPGA_PL1_ENABLE {0} CONFIG.PSU__FPGA_PL2_ENABLE {0} CONFIG.PSU__FPGA_PL3_ENABLE {0} \
  CONFIG.PSU__USE__IRQ0 {1} CONFIG.PSU__USE__IRQ1 {0} \
] $ps
set pl0_act [get_property CONFIG.PSU__CRL_APB__PL0_REF_CTRL__ACT_FREQMHZ $ps]
set pl0_hz  [get_property CONFIG.FREQ_HZ [get_bd_pins ps/pl_clk0]]
puts "QEC_CLOCK pl_clk0 requested $PL0_MHZ MHz, actual $pl0_act MHz (FREQ_HZ $pl0_hz,\
  source [get_property CONFIG.PSU__CRL_APB__PL0_REF_CTRL__SRCSEL $ps],\
  divisors [get_property CONFIG.PSU__CRL_APB__PL0_REF_CTRL__DIVISOR0 $ps] x [get_property CONFIG.PSU__CRL_APB__PL0_REF_CTRL__DIVISOR1 $ps])"
if {abs($pl0_act - $PL0_MHZ) > 1.0} { error "pl_clk0 is $pl0_act MHz, more than 1 MHz from $PL0_MHZ MHz" }
puts "QEC_PS HPM0_FPD data width [get_property CONFIG.PSU__MAXIGP0__DATA_WIDTH $ps]"
set ps_axi {}
foreach p [lsort [get_bd_intf_pins -of_objects $ps]] {
  puts "QEC_PS interface [get_property NAME $p] [get_property MODE $p] [get_property VLNV $p]"
  if {[string match *aximm* [get_property VLNV $p]]} { lappend ps_axi [get_property NAME $p] }
}
set ps_axi [lsort $ps_axi]
if {$ps_axi ne {M_AXI_HPM0_FPD S_AXI_HP0_FPD S_AXI_HP1_FPD}} {
  error "PS AXI ports are '$ps_axi', expected exactly M_AXI_HPM0_FPD S_AXI_HP0_FPD S_AXI_HP1_FPD"
}
foreach clkp {pl_clk1 pl_clk2 pl_clk3} {
  if {[get_bd_pins -quiet ps/$clkp] ne ""} { error "ps/$clkp is enabled; only pl_clk0 should be" }
}

# reset, SmartConnects, DMA, the decoder, the interrupt concat
set rst [create_bd_cell -type ip -vlnv [ip_vlnv proc_sys_reset] rst_pl0]
set sc_ctl  [create_bd_cell -type ip -vlnv [ip_vlnv smartconnect] sc_ctl]
set_property -dict [list CONFIG.NUM_SI {1} CONFIG.NUM_MI {2} CONFIG.NUM_CLKS {1}] $sc_ctl
set sc_mm2s [create_bd_cell -type ip -vlnv [ip_vlnv smartconnect] sc_mm2s]
set_property -dict [list CONFIG.NUM_SI {1} CONFIG.NUM_MI {1} CONFIG.NUM_CLKS {1}] $sc_mm2s
set sc_s2mm [create_bd_cell -type ip -vlnv [ip_vlnv smartconnect] sc_s2mm]
set_property -dict [list CONFIG.NUM_SI {1} CONFIG.NUM_MI {1} CONFIG.NUM_CLKS {1}] $sc_s2mm
set dma [create_bd_cell -type ip -vlnv [ip_vlnv axi_dma] axi_dma_0]
set_property -dict [list \
  CONFIG.c_include_sg {0} CONFIG.c_sg_include_stscntrl_strm {0} CONFIG.c_sg_length_width {26} \
  CONFIG.c_m_axis_mm2s_tdata_width {64} CONFIG.c_s_axis_s2mm_tdata_width {64} \
  CONFIG.c_include_mm2s {1} CONFIG.c_include_s2mm {1} \
] $dma
foreach k {c_include_sg c_sg_include_stscntrl_strm c_sg_length_width c_m_axis_mm2s_tdata_width c_s_axis_s2mm_tdata_width c_include_mm2s c_include_s2mm} {
  puts "QEC_DMA $k [get_property CONFIG.$k $dma]"
}
set qc  [create_bd_cell -type module -reference qec_axi qec]
set fr  [create_bd_cell -type module -reference qec_mm2s_framer mm2s_framer]
set_property CONFIG.BEATS $BEATS $fr
puts "QEC_FRAMER BEATS [get_property CONFIG.BEATS $fr]"
if {[get_property CONFIG.BEATS $fr] != $BEATS} { error "mm2s_framer BEATS is [get_property CONFIG.BEATS $fr], expected $BEATS" }
foreach n {s_axis m_axis} {
  set p [get_bd_intf_pins -quiet mm2s_framer/$n]
  if {$p eq "" || ![string match *axis* [get_property VLNV $p]]} { error "mm2s_framer has no AXI4-Stream interface $n" }
}
set icc [create_bd_cell -type ip -vlnv [concat_vlnv] irq_cc]
set_property -dict [list CONFIG.NUM_PORTS {3}] $icc

# what the module reference inferred from the port names (SPEC.md section 5.2)
set q_aximm_s {}; set q_axis_s {}; set q_axis_m {}; set q_other {}
foreach p [get_bd_intf_pins -of_objects $qc] {
  set v [get_property VLNV $p]; set m [get_property MODE $p]; set n [get_property NAME $p]
  puts "QEC_IF interface $n mode $m vlnv $v"
  if {[string match *aximm* $v] && $m eq "Slave"} { lappend q_aximm_s $p
  } elseif {[string match *axis* $v] && $m eq "Slave"} { lappend q_axis_s $p
  } elseif {[string match *axis* $v] && $m eq "Master"} { lappend q_axis_m $p
  } else { lappend q_other $n }
}
if {[llength $q_aximm_s] != 1} { error "qec: expected one inferred AXI4-Lite slave interface, found '$q_aximm_s'" }
if {[llength $q_axis_s] != 1}  { error "qec: expected one inferred AXI4-Stream slave interface, found '$q_axis_s'" }
if {[llength $q_axis_m] != 1}  { error "qec: expected one inferred AXI4-Stream master interface, found '$q_axis_m'" }
if {[llength $q_other]}        { error "qec: unexpected interfaces '$q_other'" }
set sax $q_aximm_s
set sname [get_property NAME $sax]
set sisname [get_property NAME $q_axis_s]
set misname [get_property NAME $q_axis_m]
if {$sname ne "s_axi" || $sisname ne "s_axis" || $misname ne "m_axis"} {
  error "qec interfaces are '$sname' '$sisname' '$misname', expected s_axi s_axis m_axis"
}
foreach k {PROTOCOL ADDR_WIDTH DATA_WIDTH} { set zi($k) [get_property CONFIG.$k $sax] }
puts "QEC_IF slave $sname vlnv [get_property VLNV $sax] protocol $zi(PROTOCOL) addr $zi(ADDR_WIDTH) data $zi(DATA_WIDTH)"
if {$zi(PROTOCOL) ne "AXI4LITE" || $zi(ADDR_WIDTH) != 12 || $zi(DATA_WIDTH) != 32} {
  error "qec/$sname: protocol $zi(PROTOCOL), addr $zi(ADDR_WIDTH), data $zi(DATA_WIDTH); expected AXI4LITE, 12, 32"
}
foreach pn {aclk aresetn irq} {
  set p [get_bd_pins -quiet qec/$pn]
  if {$p eq ""} { error "qec has no pin $pn (SPEC.md section 5.2)" }
  puts "QEC_IF pin $pn type [get_property TYPE $p] dir [get_property DIR $p]"
}
set abus [get_property CONFIG.ASSOCIATED_BUSIF [get_bd_pins qec/aclk]]
set arst [get_property CONFIG.ASSOCIATED_RESET [get_bd_pins qec/aclk]]
set apol [get_property CONFIG.POLARITY [get_bd_pins qec/aresetn]]
puts "QEC_IF aclk ASSOCIATED_BUSIF '$abus' ASSOCIATED_RESET '$arst'; aresetn POLARITY '$apol'"
foreach b [list $sname $sisname $misname] {
  if {[lsearch -exact [split $abus :] $b] < 0} { error "qec/aclk is not associated with $b" }
}
if {$apol ne "ACTIVE_LOW"} { error "qec/aresetn polarity is '$apol', expected ACTIVE_LOW" }

# clock and reset
connect_bd_net [get_bd_pins ps/pl_clk0] \
  [get_bd_pins ps/maxihpm0_fpd_aclk] [get_bd_pins ps/saxihp0_fpd_aclk] [get_bd_pins ps/saxihp1_fpd_aclk] \
  [get_bd_pins rst_pl0/slowest_sync_clk] \
  [get_bd_pins sc_ctl/aclk] [get_bd_pins sc_mm2s/aclk] [get_bd_pins sc_s2mm/aclk] \
  [get_bd_pins axi_dma_0/s_axi_lite_aclk] [get_bd_pins axi_dma_0/m_axi_mm2s_aclk] \
  [get_bd_pins axi_dma_0/m_axi_s2mm_aclk] [get_bd_pins qec/aclk] [get_bd_pins mm2s_framer/aclk]
connect_bd_net [get_bd_pins ps/pl_resetn0] [get_bd_pins rst_pl0/ext_reset_in]
connect_bd_net [get_bd_pins rst_pl0/interconnect_aresetn] \
  [get_bd_pins sc_ctl/aresetn] [get_bd_pins sc_mm2s/aresetn] [get_bd_pins sc_s2mm/aresetn]
connect_bd_net [get_bd_pins rst_pl0/peripheral_aresetn] \
  [get_bd_pins axi_dma_0/axi_resetn] [get_bd_pins qec/aresetn] [get_bd_pins mm2s_framer/aresetn]
# control: HPM0_FPD to the decoder and the DMA registers
connect_bd_intf_net [get_bd_intf_pins ps/M_AXI_HPM0_FPD] [get_bd_intf_pins sc_ctl/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins sc_ctl/M00_AXI] $sax
connect_bd_intf_net [get_bd_intf_pins sc_ctl/M01_AXI] [get_bd_intf_pins axi_dma_0/S_AXI_LITE]
# DMA data to DDR through HP0 (MM2S) and HP1 (S2MM)
connect_bd_intf_net [get_bd_intf_pins axi_dma_0/M_AXI_MM2S] [get_bd_intf_pins sc_mm2s/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins sc_mm2s/M00_AXI] [get_bd_intf_pins ps/S_AXI_HP0_FPD]
connect_bd_intf_net [get_bd_intf_pins axi_dma_0/M_AXI_S2MM] [get_bd_intf_pins sc_s2mm/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins sc_s2mm/M00_AXI] [get_bd_intf_pins ps/S_AXI_HP1_FPD]
# streams: syndromes in through the framer (TLAST every BEATS beats), results out
connect_bd_intf_net [get_bd_intf_pins axi_dma_0/M_AXIS_MM2S] [get_bd_intf_pins mm2s_framer/s_axis]
connect_bd_intf_net [get_bd_intf_pins mm2s_framer/m_axis] $q_axis_s
connect_bd_intf_net $q_axis_m [get_bd_intf_pins axi_dma_0/S_AXIS_S2MM]
# interrupts (SPEC 5.4): bit 0 mm2s_introut, bit 1 s2mm_introut, bit 2 qec/irq (the third input)
connect_bd_net [get_bd_pins axi_dma_0/mm2s_introut] [get_bd_pins irq_cc/In0]
connect_bd_net [get_bd_pins axi_dma_0/s2mm_introut] [get_bd_pins irq_cc/In1]
connect_bd_net [get_bd_pins qec/irq] [get_bd_pins irq_cc/In2]
connect_bd_net [get_bd_pins irq_cc/dout] [get_bd_pins ps/pl_ps_irq0]

# address map, PS view: qec 4 KB at 0xA000_0000, DMA registers 64 KB at 0xA001_0000
set psd [get_bd_addr_spaces ps/Data]
set qseg [get_bd_addr_segs -of_objects $sax]
if {[llength $qseg] != 1} { error "qec/$sname: expected one slave segment, found '$qseg'" }
set dseg [get_bd_addr_segs -of_objects [get_bd_intf_pins axi_dma_0/S_AXI_LITE]]
if {[llength $dseg] != 1} { error "axi_dma_0/S_AXI_LITE: expected one slave segment, found '$dseg'" }
assign_bd_address -offset $QEC_BASE -range $QEC_RANGE -target_address_space $psd $qseg -force
assign_bd_address -offset $DMA_BASE -range $DMA_RANGE -target_address_space $psd $dseg -force

# address map, DMA views: only the HP DDR low segment (0 to 2 GB), every other HP segment excluded
foreach {asname port} {Data_MM2S SAXIGP2 Data_S2MM SAXIGP3} {
  set as [get_bd_addr_spaces axi_dma_0/$asname]
  if {$as eq ""} { error "axi_dma_0 has no address space $asname" }
  set hp [string map {SAXIGP2 HP0 SAXIGP3 HP1} $port]
  set keep [get_bd_addr_segs -quiet ps/$port/${hp}_DDR_LOW]
  if {$keep eq ""} { error "ps/$port/${hp}_DDR_LOW not found (ps/$port has: [lsort [get_bd_addr_segs -quiet ps/$port/*]])" }
  assign_bd_address -offset 0x00000000 -range $DDR_LOW_RANGE -target_address_space $as $keep -force
  foreach s [lsort [get_bd_addr_segs -quiet ps/$port/*]] {
    if {$s eq $keep} { continue }
    exclude_bd_addr_seg -target_address_space $as $s
    puts "QEC_ADDR excluded $s from axi_dma_0/$asname"
  }
}

regenerate_bd_layout
set vrc [catch {validate_bd_design} vmsg]
puts "QEC_VALIDATE rc $vrc $vmsg"
if {$vrc} { error "validate_bd_design failed: $vmsg" }

# checks after validation (parameters have propagated)
foreach cp {qec/aclk mm2s_framer/aclk axi_dma_0/s_axi_lite_aclk axi_dma_0/m_axi_mm2s_aclk axi_dma_0/m_axi_s2mm_aclk} {
  set hz [get_property CONFIG.FREQ_HZ [get_bd_pins $cp]]
  puts "QEC_CLOCK $cp FREQ_HZ $hz"
  if {$hz != $pl0_hz} { error "$cp FREQ_HZ $hz differs from pl_clk0 $pl0_hz" }
}
puts "QEC_ADDR get_bd_addr_segs: [lsort [get_bd_addr_segs]]"

# the included (not excluded) segments of an address space
proc included_segs {as} {
  set all [get_bd_addr_segs -quiet -of_objects $as]
  set exc {}
  catch { set exc [get_bd_addr_segs -quiet -excluded -of_objects $as] }
  set inc {}
  foreach s $all {
    if {[lsearch -exact $exc $s] >= 0} { continue }
    if {[get_property -quiet EXCLUDE $s] in {1 true TRUE}} { continue }
    lappend inc $s
  }
  return $inc
}
set win [dict create]
foreach s [included_segs $psd] {
  set off [get_property OFFSET $s]; set rng [range_bytes [get_property RANGE $s]]
  set slv [get_bd_addr_segs -of_objects $s]
  puts "QEC_ADDR [get_property NAME $psd]: $s offset $off range [get_property RANGE $s] ($rng bytes) slave $slv"
  dict set win $slv [list $off $rng]
}
if {[dict size $win] != 2} { error "ps/Data has [dict size $win] mapped segments, expected 2 (qec and axi_dma_0)" }
foreach {lbl seg base range} [list qec/$sname $qseg $QEC_BASE $QEC_RANGE axi_dma_0/S_AXI_LITE $dseg $DMA_BASE $DMA_RANGE] {
  if {![dict exists $win $seg]} { error "$lbl ($seg) is not mapped in ps/Data" }
  lassign [dict get $win $seg] off rng
  if {$off != $base || $rng != [range_bytes $range]} {
    error "$lbl window at $off range $rng, expected $base range [range_bytes $range]"
  }
  puts "QEC_ADDR OK $lbl at [format 0x%08X $off], [expr {$rng / 1024}] KB, last byte [format 0x%08X [expr {$off + $rng - 1}]]"
}
lassign [dict get $win $qseg] qoff qrng
lassign [dict get $win $dseg] doff drng
foreach {asname port} {Data_MM2S SAXIGP2 Data_S2MM SAXIGP3} {
  set as [get_bd_addr_spaces axi_dma_0/$asname]
  set inc [included_segs $as]
  if {[llength $inc] != 1} { error "axi_dma_0/$asname has [llength $inc] included segments ('$inc'), expected 1" }
  set s [lindex $inc 0]
  set slv [string trimleft [get_bd_addr_segs -of_objects $s] /]
  set off [get_property OFFSET $s]; set rng [range_bytes [get_property RANGE $s]]
  if {![string match "ps/$port/*_DDR_LOW" $slv] || $off != 0 || $rng != [range_bytes $DDR_LOW_RANGE]} {
    error "axi_dma_0/$asname maps $slv at $off range $rng, expected ps/$port/*_DDR_LOW at 0 range 2 GB"
  }
  puts "QEC_ADDR OK axi_dma_0/$asname -> $slv at [format 0x%08X $off], [expr {$rng / 1048576}] MB"
}
set irqsrc {}
foreach i {0 1 2} {
  set n [get_bd_nets -of_objects [get_bd_pins irq_cc/In$i]]
  set drv [get_bd_pins -of_objects $n -filter {DIR == O}]
  lappend irqsrc [string trimleft $drv /]
}
if {$irqsrc ne {axi_dma_0/mm2s_introut axi_dma_0/s2mm_introut qec/irq}} {
  error "irq_cc inputs are driven by '$irqsrc', expected axi_dma_0/mm2s_introut axi_dma_0/s2mm_introut qec/irq"
}
puts "QEC_IRQ pl_ps_irq0 <- irq_cc {$irqsrc}"
foreach c [lsort [get_bd_cells]] { puts "QEC_BD_CELL [string trimleft $c /] [get_property VLNV $c]" }
# the syndrome path: DMA MM2S to the framer to qec/s_axis
set fin [get_bd_intf_nets -of_objects [get_bd_intf_pins mm2s_framer/s_axis]]
set fout [get_bd_intf_nets -of_objects [get_bd_intf_pins mm2s_framer/m_axis]]
if {[lsearch -exact [get_bd_intf_pins -of_objects $fin] [get_bd_intf_pins axi_dma_0/M_AXIS_MM2S]] < 0} {
  error "mm2s_framer/s_axis is not driven by axi_dma_0/M_AXIS_MM2S"
}
if {[lsearch -exact [get_bd_intf_pins -of_objects $fout] $q_axis_s] < 0} {
  error "mm2s_framer/m_axis does not drive qec/s_axis"
}
puts "QEC_FRAMER axi_dma_0/M_AXIS_MM2S -> mm2s_framer (BEATS $BEATS) -> qec/s_axis"
save_bd_design
write_bd_tcl -force $out/qec_bd_export.tcl
puts "QEC_BD_VALIDATED"
if {$STOP_AFTER_BD} {
  close_project
  puts "QEC_RESULT BD_ONLY (QEC_STOP_AFTER_BD = 1)"
  exit 0
}

# global synthesis: the whole block design in synth_1 (no out-of-context IP runs), so the
# module reference sees the project's defines and the run's strategy
set bdf [get_files $bdname.bd]
set_property synth_checkpoint_mode None $bdf
generate_target all $bdf
set wrapper [make_wrapper -files $bdf -top]
if {![file exists $wrapper]} {
  set wrapper [lindex [glob -nocomplain $proj/$pname.gen/sources_1/bd/$bdname/hdl/${bdname}_wrapper.v] 0]
}
add_files -norecurse -fileset sources_1 $wrapper
set_property top ${bdname}_wrapper [get_filesets sources_1]
update_compile_order -fileset sources_1
puts "QEC_FLOW top [get_property top [get_filesets sources_1]] wrapper $wrapper"

if {[info exists ::env(QEC_SYNTH_STRATEGY)] && $::env(QEC_SYNTH_STRATEGY) ne ""} {
  set_property strategy $::env(QEC_SYNTH_STRATEGY) [get_runs synth_1]
}
if {[info exists ::env(QEC_IMPL_STRATEGY)] && $::env(QEC_IMPL_STRATEGY) ne ""} {
  set_property strategy $::env(QEC_IMPL_STRATEGY) [get_runs impl_1]
}
puts "QEC_FLOW synth strategy '[get_property strategy [get_runs synth_1]]', impl strategy '[get_property strategy [get_runs impl_1]]'"

# ------------------------------------------------------------------ synthesis
hdr "synthesis"
launch_runs synth_1 -jobs $jobs
wait_on_run synth_1
puts "QEC_SYNTH status '[get_property STATUS [get_runs synth_1]]' progress [get_property PROGRESS [get_runs synth_1]]"
if {[get_property PROGRESS [get_runs synth_1]] ne "100%"} { error "synthesis failed: see $proj/$pname.runs/synth_1/runme.log" }
open_run synth_1 -name synth_1
report_utilization -file $rpt/post_synth_utilization.rpt
report_utilization -hierarchical -file $rpt/post_synth_utilization_hier.rpt
report_timing_summary -max_paths 10 -file $rpt/post_synth_timing_summary.rpt
puts "QEC_SYNTH WNS (estimate) [get_property SLACK [lindex [get_timing_paths -max_paths 1 -nworst 1 -setup] 0]] ns"
close_design

# ------------------------------------------------------------------ implementation + bitstream
hdr "implementation and bitstream"
launch_runs impl_1 -to_step write_bitstream -jobs $jobs
wait_on_run impl_1
puts "QEC_IMPL status '[get_property STATUS [get_runs impl_1]]' progress [get_property PROGRESS [get_runs impl_1]]"
if {[get_property PROGRESS [get_runs impl_1]] ne "100%"} { error "implementation failed: see $proj/$pname.runs/impl_1/runme.log" }
set impldir [get_property DIRECTORY [get_runs impl_1]]
set runbit [lindex [glob -nocomplain $impldir/*.bit] 0]
if {$runbit eq ""} { error "no bitstream in $impldir" }
open_run impl_1 -name impl_1

hdr "reports"
report_timing_summary -max_paths 20 -report_unconstrained -warn_on_violation -file $rpt/timing_summary.rpt
report_utilization -file $rpt/utilization.rpt
report_utilization -hierarchical -file $rpt/utilization_hier.rpt
report_clocks -file $rpt/clocks.rpt
report_clock_interaction -file $rpt/clock_interaction.rpt
report_drc -file $rpt/drc.rpt
report_methodology -file $rpt/methodology.rpt

# timing: the Design Timing Summary row of the report
set ts [report_timing_summary -no_detailed_paths -return_string]
set met [string match "*All user specified timing constraints are met.*" $ts]
set row {}
set i [string first "Design Timing Summary" $ts]
if {$i >= 0} {
  foreach l [split [string range $ts $i end] "\n"] {
    set f [regexp -all -inline {\S+} $l]
    if {[llength $f] == 12 && [string is double -strict [lindex $f 0]]} { set row $f; break }
  }
}
if {[llength $row] != 12} { error "could not read the Design Timing Summary row" }
lassign $row wns tns tns_fail tns_tot whs ths ths_fail ths_tot wpws tpws tpws_fail tpws_tot

# utilisation: the summary tables of report_utilization
set us [report_utilization -return_string]
proc util_used {txt name} {
  if {[regexp -line "^\\|\\s*${name}\\*?\\s*\\|\\s*(\[0-9.\]+)\\s*\\|" $txt -> v]} { return $v }
  return "n/a"
}
set u_lut  [util_used $us {CLB LUTs}]
set u_ff   [util_used $us {CLB Registers}]
set u_bram [util_used $us {Block RAM Tile}]
set u_uram [util_used $us {URAM}]
set u_dsp  [util_used $us {DSPs}]

# clocks as implemented
set clkinfo {}
foreach c [get_clocks] {
  set per [get_property PERIOD $c]
  lappend clkinfo [format "%s period %.3f ns (%.3f MHz)" $c $per [expr {1000.0 / $per}]]
  puts "QEC_CLOCK implemented $c period $per ns"
}

# bitstream, hardware platform
file copy -force $runbit $out/$pname.bit
write_hw_platform -fixed -include_bit -force -file $out/$pname.xsa
set bit $out/$pname.bit
set bitsize [file size $bit]
set sha [lindex [exec sha256sum $bit] 0]
set xsasize [file size $out/$pname.xsa]

# critical warnings in the runs
proc cw_count {f} {
  if {![file exists $f]} { return "n/a" }
  set fh [open $f r]; set t [read $fh]; close $fh
  return [llength [regexp -all -inline -line {^CRITICAL WARNING:.*$} $t]]
}
set cw_s [cw_count $proj/$pname.runs/synth_1/runme.log]
set cw_i [cw_count $impldir/runme.log]

set stamp [clock format [clock seconds] -format {%Y-%m-%d %H:%M:%S} -timezone :America/Los_Angeles]
set fh [open $out/SUMMARY.txt w]
puts $fh "qec ZCU104 build summary ($stamp PST)"
puts $fh "rtl_dir           $rtl"
puts $fh "part / board      $part / $board"
puts $fh "code distance D   $QEC_D"
puts $fh "rounds            $QEC_ROUNDS"
puts $fh "NZDET             $NZDET"
puts $fh "mm2s framer BEATS $BEATS"
puts $fh "git HEAD          $git_head ($git_state)"
foreach x $rtl_sha { puts $fh "rtl sha256        [lindex $x 1]  [lindex $x 0]" }
puts $fh "framer sha256     $framer_sha  qec_mm2s_framer.v"
puts $fh "timing            [expr {$met ? {all user specified timing constraints are met} : {TIMING NOT MET}}]"
puts $fh "WNS               $wns ns"
puts $fh "TNS               $tns ns"
puts $fh "setup failing     $tns_fail of $tns_tot endpoints"
puts $fh "WHS               $whs ns"
puts $fh "THS               $ths ns"
puts $fh "hold failing      $ths_fail of $ths_tot endpoints"
puts $fh "WPWS              $wpws ns (pulse width failing $tpws_fail of $tpws_tot)"
puts $fh "LUT               $u_lut"
puts $fh "FF                $u_ff"
puts $fh "BRAM tiles        $u_bram"
puts $fh "URAM              $u_uram"
puts $fh "DSP               $u_dsp"
puts $fh "pl_clk0           requested $PL0_MHZ MHz, actual $pl0_act MHz (FREQ_HZ $pl0_hz)"
foreach c $clkinfo { puts $fh "clock             $c" }
puts $fh "qec window        [format 0x%08X $qoff] to [format 0x%08X [expr {$qoff + $qrng - 1}]] ([expr {$qrng / 1024}] KB), M_AXI_HPM0_FPD 32-bit"
puts $fh "dma window        [format 0x%08X $doff] to [format 0x%08X [expr {$doff + $drng - 1}]] ([expr {$drng / 1024}] KB)"
puts $fh "dma streams       MM2S -> mm2s_framer -> qec/s_axis, qec/m_axis -> S2MM, HP0/HP1 FPD"
puts $fh "interrupt         pl_ps_irq0 bit 0 mm2s_introut, bit 1 s2mm_introut, bit 2 qec/irq"
puts $fh "bitstream         $bit"
puts $fh "bitstream size    $bitsize bytes"
puts $fh "bitstream sha256  $sha"
puts $fh "xsa               $out/$pname.xsa ($xsasize bytes)"
puts $fh "critical warnings synth_1 $cw_s, impl_1 $cw_i (runme.log)"
puts $fh "reports           $rpt"
close $fh
puts "QEC_SUMMARY_BEGIN"
puts [exec cat $out/SUMMARY.txt]
puts "QEC_SUMMARY_END"
close_project
if {!$met} {
  puts "QEC_RESULT TIMING_NOT_MET (bitstream written; see $rpt/timing_summary.rpt)"
  exit 2
}
puts "QEC_RESULT PASS"
