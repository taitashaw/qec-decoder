# view_integ.tcl: XSim wave views of the integrated data path (tb_integ.sv):
# axi_dma_0 MM2S model -> mm2s_framer -> qec (rtl/qec_axi.v) -> S2MM sink.
# Mechanics follow sim/xsim/waves/waves_common.tcl (groups, add_wave -name -color -radix,
# markers, save_wave_config, zoom and column widths written into the saved .wcfg).
#
# Environment:
#   INTEG_MODE  log    (batch, run_integ.sh run)   log_wave every row, VCD of the same rows, run, quit
#               check  (batch, run_integ.sh probe) get_objects every row path, quit
#               build  (batch, run_integ.sh wcfg)  write view_integ_<view>.wcfg for every view, quit
#               shot   (GUI, run_integ.sh png)     open each .wcfg, wait, screen grab to <view>.png
#   INTEG_OUT   folder with events.txt (from the EVENT lines of the run log); the .wcfg files and
#               the VCD are written here
#   INTEG_PNG   folder for the PNG files (shot mode)
#   INTEG_TAG   d<D>_r<ROUNDS>, names the VCD (default d3_r1); INTEG_BEATS framer BEATS (default 1)
#               run_integ.sh sets both
# Every failure prints a line that starts with "ERROR:" and names the row.
#
# Views:
#   overview  ENABLE write to irq + 300 ns: all K shots in, all K results out, irq
#   framing   the MM2S transfer: DMA TLAST once versus framer TLAST on every shot end
#   results   first result beat to irq + 150 ns: result beats, TLAST, SEQ and the other header
#             fields of each result, irq (the cursor marks the S2MM TLAST beat)
# Group colours avoid the XSim value-state colours (red X, orange U, blue Z, yellow cursor).
set here [file normalize [file dirname [info script]]]
set mode build
if {[info exists ::env(INTEG_MODE)]} { set mode $::env(INTEG_MODE) }
set out $here
if {[info exists ::env(INTEG_OUT)]} { set out [file normalize $::env(INTEG_OUT)] }
set pngdir $out
if {[info exists ::env(INTEG_PNG)]} { set pngdir [file normalize $::env(INTEG_PNG)] }
set tag d3_r1
if {[info exists ::env(INTEG_TAG)]} { set tag $::env(INTEG_TAG) }
set beats 1
if {[info exists ::env(INTEG_BEATS)]} { set beats $::env(INTEG_BEATS) }

set T /tb_integ
set F /tb_integ/g_fr.mm2s_framer   ;# XSim names a generate scope <block>.<instance>
set Q /tb_integ/qec

# row lists: {name radix path}
set r_clk     [list [list aclk "" $T/aclk] [list aresetn "" $T/aresetn]]
set r_axil    [list \
  [list "AXI-Lite AWVALID" ""  $Q/s_axi_awvalid] \
  [list "AXI-Lite AWADDR"  hex $Q/s_axi_awaddr] \
  [list "AXI-Lite WDATA"   hex $Q/s_axi_wdata]]
set r_mm2s    [list \
  [list "MM2S TDATA (shot bytes)"            hex      $T/mm2s_tdata] \
  [list "MM2S TVALID"                        ""       $T/mm2s_tvalid] \
  [list "MM2S TREADY"                        ""       $T/mm2s_tready] \
  [list "DMA TLAST (last beat of transfer)"  ""       $T/mm2s_tlast] \
  [list "DMA TLAST handshake"                ""       $T/mon_dma_tlast_hs] \
  [list "MM2S beat index"                    unsigned $T/mon_dma_beat]]
set r_dmacnt  [list [list "DMA TLAST count" unsigned $T/mon_dma_tlasts]]
set r_framer  [list \
  [list "framer beat count (cnt)"            unsigned $F/cnt] \
  [list "framer at_end (cnt = BEATS - 1)"    ""       $F/at_end] \
  [list "framer TLAST (every shot end)"      ""       $F/m_axis_tlast]]
set r_qin     [list \
  [list "qec s_axis TVALID"                  ""       $Q/s_axis_tvalid] \
  [list "qec s_axis TREADY"                  ""       $Q/s_axis_tready] \
  [list "qec s_axis TLAST"                   ""       $Q/s_axis_tlast] \
  [list "shot end handshake into qec"        ""       $T/mon_qec_tlast_hs] \
  [list "qec input holds a shot"             ""       $T/mon_shot_held] \
  [list "held shot LEN_ERR"                  ""       $T/mon_len_err_in] \
  [list "qec packets accepted"               unsigned $T/mon_qec_pkts] \
  [list "SHOTS_IN"                           unsigned $T/mon_shots_in]]
set r_out     [list \
  [list "m_axis TDATA (result beats)"        hex      $Q/m_axis_tdata] \
  [list "m_axis TVALID"                      ""       $Q/m_axis_tvalid] \
  [list "S2MM TREADY (back-pressure)"        ""       $Q/m_axis_tready] \
  [list "m_axis TLAST"                       ""       $Q/m_axis_tlast] \
  [list "S2MM TLAST handshake"               ""       $T/mon_s2mm_tlast_hs] \
  [list "result number"                      unsigned $T/mon_res_num] \
  [list "beat in result (0 = header)"        unsigned $T/mon_res_beat]]
set r_hdr     [list \
  [list "header SEQ (last accepted)"         unsigned $T/mon_hdr_seq] \
  [list "header LEN_ERR (last accepted)"     ""       $T/mon_hdr_len_err] \
  [list "SHOTS_DONE"                         unsigned $T/mon_shots_done]]
set r_hdrf    [list \
  [list "header PRED_OBS0 (last accepted)"   ""       $T/mon_hdr_pred] \
  [list "header NUM_EVENTS (last accepted)"  unsigned $T/mon_hdr_events] \
  [list "header CYCLES (last accepted)"      unsigned $T/mon_hdr_cycles]]
set r_irq     [list \
  [list "CTRL.ENABLE"                        ""       $T/mon_ctrl_enable] \
  [list "STATUS.BATCH_DONE"                  ""       $T/mon_batch_done] \
  [list "irq"                                ""       $Q/irq]]

# views: {view {{group colour rows} ...}}
set views [list \
  [list overview [list \
    [list "0 clock and reset"                    #00FF00 $r_clk] \
    [list "1 AXI-Lite host (PS)"                 #FF55FF $r_axil] \
    [list "2 axi_dma_0 MM2S stream"              #00FFFF $r_mm2s] \
    [list "3 mm2s_framer output into qec s_axis" #A0FFA0 [concat [lrange $r_qin 3 3] [lrange $r_qin 6 7]]] \
    [list "4 qec m_axis into axi_dma_0 S2MM"     #B58CFF [concat $r_out [lrange $r_hdr 0 0] [lrange $r_hdr 2 2]]] \
    [list "5 interrupt"                          #20C0A0 $r_irq]]] \
  [list framing [list \
    [list "0 clock"                              #00FF00 [lrange $r_clk 0 0]] \
    [list "1 axi_dma_0 MM2S stream (DMA side)"   #00FFFF [concat $r_mm2s $r_dmacnt]] \
    [list "2 mm2s_framer (BEATS = $beats)"            #A0FFA0 $r_framer] \
    [list "3 qec s_axis (framer side)"           #FF55FF $r_qin]]] \
  [list results [list \
    [list "0 clock"                              #00FF00 [lrange $r_clk 0 0]] \
    [list "1 qec m_axis into axi_dma_0 S2MM"     #B58CFF $r_out] \
    [list "2 result header fields"               #FFA0D0 [concat [lrange $r_hdr 0 1] $r_hdrf [lrange $r_hdr 2 2]]] \
    [list "3 status and interrupt"               #20C0A0 $r_irq]]] \
]

proc all_rows {} {
  global views
  set seen {}
  set rows {}
  foreach v $views {
    foreach g [lindex $v 1] {
      foreach s [lindex $g 2] {
        set p [lindex $s 2]
        if {[lsearch -exact $seen $p] < 0} { lappend seen $p; lappend rows $s }
      }
    }
  }
  return $rows
}

proc do_log {} {
  global out tag
  set n 0
  foreach s [all_rows] {
    lassign $s name radix path
    if {[catch {log_wave $path} e]} { puts "ERROR: log_wave failed for row $name ($path): $e" } else { incr n }
  }
  puts "WAVES_LOGGED: $n of [llength [all_rows]] rows"
  set vcd $out/integ_$tag.vcd
  if {[catch {open_vcd $vcd} e]} { puts "ERROR: open_vcd $vcd: $e" }
  set nv 0
  foreach s [all_rows] {
    lassign $s name radix path
    if {[catch {log_vcd $path} e]} { puts "ERROR: log_vcd failed for row $name ($path): $e" } else { incr nv }
  }
  puts "VCD_LOGGED: $nv rows into $vcd"
  run all
  catch {flush_vcd}
  if {[catch {close_vcd} e]} { puts "ERROR: close_vcd: $e" }
}

proc do_check {} {
  set ok 0; set bad 0
  foreach s [all_rows] {
    lassign $s name radix path
    set o {}
    catch {set o [get_objects $path]}
    if {[llength $o] == 0} {
      puts "ERROR: row $name: no object $path"; incr bad
    } else {
      set d ""
      catch {set d [string trim [describe $path]]}
      regsub -all {\s+} $d { } d
      puts "ROW_OK $name | $path | $d"; incr ok
    }
  }
  puts "WAVES_CHECK: $ok rows found, $bad missing"
}

# zoom, cursor and column widths have no Tcl command: write them into the saved file
proc patch_wcfg {wcfg z0 z1 cur} {
  set f [open $wcfg r]; set x [read $f]; close $f
  set zs "<zoom_setting>\n      <ZoomStartTime time=\"$z0 ps\"></ZoomStartTime>\n      <ZoomEndTime time=\"$z1 ps\"></ZoomEndTime>\n      <Cursor1Time time=\"$cur ps\"></Cursor1Time>\n   </zoom_setting>"
  if {![regsub {<zoom_setting>.*?</zoom_setting>} $x $zs x]} {
    regsub {</db_ref_list>} $x "</db_ref_list>\n   $zs" x
  }
  set cw "<column_width_setting>\n      <NameColumnWidth column_width=\"390\"></NameColumnWidth>\n      <ValueColumnWidth column_width=\"170\"></ValueColumnWidth>\n   </column_width_setting>"
  if {![regsub {<NameColumnWidth column_width="[0-9]+">} $x {<NameColumnWidth column_width="390">} x]} {
    if {![regsub {<column_width_setting>\s*</column_width_setting>} $x $cw x]} {
      regsub {</zoom_setting>} $x "</zoom_setting>\n   $cw" x
    }
  }
  regsub {<ValueColumnWidth column_width="[0-9]+">} $x {<ValueColumnWidth column_width="170">} x
  regsub -all {(<wvobject type="group" fp_name="[^"]+">\s*<obj_property name="label">[^<]*</obj_property>\s*<obj_property name="DisplayName">label</obj_property>)} $x "\\1\n      <obj_property name=\"isExpanded\"></obj_property>" x
  set f [open $wcfg w]; puts -nonewline $f $x; close $f
}

# event times (ps) from events.txt, written by run_integ.sh from the EVENT lines of the run log
proc read_events {} {
  global out ev
  set evfile $out/events.txt
  if {![file exists $evfile]} { puts "ERROR: missing $evfile (run_integ.sh run writes it)"; return 0 }
  set f [open $evfile r]
  foreach line [split [read $f] "\n"] {
    if {[llength $line] == 2} { set ev([lindex $line 0]) [lindex $line 1] }
  }
  close $f
  foreach k {enable_wr mm2s_first mm2s_last out_first out_last} {
    if {![info exists ev($k)]} { puts "ERROR: event $k missing from $evfile"; return 0 }
  }
  if {![info exists ev(irq_rise)]} { set ev(irq_rise) $ev(out_last) }
  return 1
}

# parts: {view zoom_start zoom_end cursor {{label time} ...}}
proc parts {} {
  global ev
  set ov [list [list "E ENABLE write" $ev(enable_wr)] [list "L DMA TLAST" $ev(mm2s_last)] \
               [list "Q irq" $ev(irq_rise)]]
  # the DMA TLAST beat also ends the last shot: one marker label for both, so neither label
  # hides the other
  set fm {}
  set lab "L DMA TLAST"
  for {set i 0} {[info exists ev(qec_tlast_$i)]} {incr i} {
    if {$ev(qec_tlast_$i) == $ev(mm2s_last)} {
      set lab "L DMA TLAST, S$i end"
    } else {
      lappend fm [list "S$i shot $i end" $ev(qec_tlast_$i)]
    }
  }
  lappend fm [list $lab $ev(mm2s_last)]
  # no marker at the S2MM TLAST beat: it is 1 cycle after R3 and the labels would overlap; the
  # cursor stands there instead
  set rs {}
  for {set i 0} {[info exists ev(hdr_$i)]} {incr i} {
    lappend rs [list "R$i header" $ev(hdr_$i)]
  }
  return [list \
    [list overview [expr {$ev(enable_wr) - 100000}] [expr {$ev(irq_rise) + 300000}] $ev(mm2s_last) $ov] \
    [list framing  [expr {$ev(mm2s_first) - 60000}] [expr {$ev(mm2s_last) + 60000}] $ev(mm2s_last) $fm] \
    [list results  [expr {$ev(out_first) - 60000}]  [expr {$ev(irq_rise) + 150000}] $ev(out_last) $rs]]
}

proc view_groups {name} {
  global views
  foreach v $views { if {[lindex $v 0] eq $name} { return [lindex $v 1] } }
  return {}
}

proc do_build {} {
  global out
  if {![read_events]} { return }
  foreach p [parts] {
    lassign $p part z0 z1 cur markers
    set wcfg $out/view_integ_$part.wcfg
    if {[catch {create_wave_config integ_$part} e]} { puts "ERROR: create_wave_config integ_$part: $e"; continue }
    set nrow 0; set nbad 0
    foreach g [view_groups $part] {
      lassign $g gname gcolor sigs
      if {[catch {set gh [add_wave_group $gname]} e]} { puts "ERROR: group $gname: $e"; continue }
      foreach s $sigs {
        lassign $s name radix path
        set opts [list -into $gh -color $gcolor -name $name]
        if {$radix ne ""} { lappend opts -radix $radix }
        if {[catch {add_wave {*}$opts $path} e]} {
          puts "ERROR: add_wave failed for row $name ($path): $e"; incr nbad
        } else { incr nrow }
      }
    }
    foreach m $markers {
      lassign $m label tps
      if {[catch {add_wave_marker -name $label $tps ps} e]} { puts "ERROR: marker $label at $tps ps: $e" }
    }
    if {[catch {save_wave_config $wcfg} e]} { puts "ERROR: save_wave_config $wcfg: $e"; continue }
    catch {close_wave_config -force [current_wave_config]}
    if {[catch {patch_wcfg $wcfg $z0 $z1 $cur} e]} { puts "ERROR: zoom patch $wcfg: $e" }
    puts "WCFG_BUILT: $wcfg ($nrow rows added, $nbad failed, [llength $markers] markers, zoom $z0 to $z1 ps)"
  }
}

# GUI (shot mode). No window manager runs under Xvfb, so xwin.py (ctypes on libX11 and libXtst)
# sizes the main window to the screen and double-clicks the wave panel tab, which maximizes the
# panel. Each view is then opened into the maximized panel, so its saved zoom fills the width,
# and the screen is grabbed with ImageMagick import. INTEG_TAB "x y": screen position of the
# first wave panel tab after the fit (default layout of a fresh HOME); INTEG_CAL=1 grabs
# cal.png before the double-click and exits (to find that position).
set shot_parts {overview framing results}
set scr_w 2560; set scr_h 1440
if {[info exists ::env(INTEG_SCREEN)]} { lassign $::env(INTEG_SCREEN) scr_w scr_h }
set tab_xy {690 112}
if {[info exists ::env(INTEG_TAB)]} { set tab_xy $::env(INTEG_TAB) }
proc xwin {args} {
  global here
  if {[catch {exec python3 $here/xwin.py {*}$args} r]} { puts "ERROR: xwin.py $args: $r" } else { puts "XWIN $r" }
}
proc open_part {part} {
  global out
  foreach w [get_wave_configs] { catch {close_wave_config -force $w} }
  if {[catch {open_wave_config $out/view_integ_$part.wcfg} e]} { puts "ERROR: open_wave_config $part: $e" }
}
proc grab {png} {
  if {[catch {exec import -window root $png} e]} { puts "ERROR: import $png: $e"; return 0 }
  return 1
}
proc shot_fit {} {
  global scr_w scr_h
  xwin fit $scr_w $scr_h
  after 4000 shot_first
}
proc shot_first {} {
  open_part overview
  after 8000 shot_max
}
proc shot_max {} {
  global tab_xy pngdir
  if {[info exists ::env(INTEG_CAL)]} {
    grab $pngdir/cal.png
    puts "SHOT_CAL $pngdir/cal.png"
    after 1000 { exit }
    return
  }
  xwin click {*}$tab_xy 2
  after 4000 [list shot_step 0]
}
proc shot_step {i} {
  global shot_parts
  if {$i >= [llength $shot_parts]} { puts "SHOT_DONE"; after 2000 { exit } ; return }
  open_part [lindex $shot_parts $i]
  after 12000 [list shot_grab $i]
}
proc shot_grab {i} {
  global shot_parts pngdir
  set part [lindex $shot_parts $i]
  set png $pngdir/$part.png
  if {[grab $png]} { puts "SHOT_OK $part $png" }
  after 1000 [list shot_step [expr {$i + 1}]]
}

switch -- $mode {
  log   { do_log; quit }
  check { do_check; quit }
  build { do_build; quit }
  shot  { after 20000 shot_fit }
  default { puts "ERROR: unknown INTEG_MODE $mode"; quit }
}
