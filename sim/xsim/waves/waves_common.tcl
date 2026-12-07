# waves_common.tcl: shared mechanics of view_gate.tcl and view_rtl.tcl.
# It adds wave groups (add_wave -name -color -radix), sets markers, and writes zoom and column
# widths into the saved .wcfg with save_wave_config.
#
# A view file sets:
#   view    gate | rtl
#   groups  list of {heading colour {{row_name radix path} ...}}
#   parts   list of {part zoom_start_ps zoom_end_ps cursor_ps {{label time_ps} ...}}
# and then calls wv_main. WAVES_MODE (environment) picks what wv_main does:
#   log    (batch, build_waves.sh run)   log_wave every row, run the scene to the end, quit
#   check  (batch, build_waves.sh probe) get_objects/describe every row path, quit
#   markers (batch, build_waves.sh markers) values 1 ps before and after every marker, quit
#   build  (batch or GUI)                write view_<view>_<part>.wcfg for every part
#   unset  (GUI, open_waves.sh)          write the .wcfg files, then open them as tabs
# Every failure prints a line that starts with "ERROR:" and names the row, so the log shows it.

proc wv_rows {} {
  global groups
  set rows {}
  foreach g $groups { foreach s [lindex $g 2] { lappend rows $s } }
  return $rows
}

proc wv_log {} {
  set n 0
  foreach s [wv_rows] {
    lassign $s name radix path
    if {[catch {log_wave $path} e]} { puts "ERROR: log_wave failed for row $name ($path): $e" } else { incr n }
  }
  puts "WAVES_LOGGED: $n of [llength [wv_rows]] rows"
}

proc wv_check {} {
  set ok 0; set bad 0
  foreach s [wv_rows] {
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

proc wv_patch_wcfg {wcfg z0 z1 cur} {
  # zoom and cursor have no Tcl command: write them into the saved file
  set f [open $wcfg r]; set x [read $f]; close $f
  set zs "<zoom_setting>\n      <ZoomStartTime time=\"$z0 ps\"></ZoomStartTime>\n      <ZoomEndTime time=\"$z1 ps\"></ZoomEndTime>\n      <Cursor1Time time=\"$cur ps\"></Cursor1Time>\n   </zoom_setting>"
  if {![regsub {<zoom_setting>.*?</zoom_setting>} $x $zs x]} {
    regsub {</db_ref_list>} $x "</db_ref_list>\n   $zs" x
  }
  set cw "<column_width_setting>\n      <NameColumnWidth column_width=\"300\"></NameColumnWidth>\n      <ValueColumnWidth column_width=\"130\"></ValueColumnWidth>\n   </column_width_setting>"
  if {![regsub {<NameColumnWidth column_width="[0-9]+">} $x {<NameColumnWidth column_width="300">} x]} {
    # a batch-saved file has an empty block: fill it, or add one after the zoom block
    if {![regsub {<column_width_setting>\s*</column_width_setting>} $x $cw x]} {
      regsub {</zoom_setting>} $x "</zoom_setting>\n   $cw" x
    }
  }
  regsub {<ValueColumnWidth column_width="[0-9]+">} $x {<ValueColumnWidth column_width="130">} x
  # open every group
  regsub -all {(<wvobject type="group" fp_name="[^"]+">\s*<obj_property name="label">[^<]*</obj_property>\s*<obj_property name="DisplayName">label</obj_property>)} $x "\\1\n      <obj_property name=\"isExpanded\"></obj_property>" x
  set f [open $wcfg w]; puts -nonewline $f $x; close $f
}

proc wv_build {} {
  global groups parts view here
  set files {}
  foreach p $parts {
    lassign $p part z0 z1 cur markers
    set wcfg $here/view_${view}_$part.wcfg
    if {[catch {create_wave_config ${view}_$part} e]} { puts "ERROR: create_wave_config ${view}_$part: $e"; continue }
    set nrow 0; set nbad 0
    foreach g $groups {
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
    if {[catch {wv_patch_wcfg $wcfg $z0 $z1 $cur} e]} { puts "ERROR: zoom patch $wcfg: $e" }
    puts "WCFG_BUILT: $wcfg ($nrow rows added, $nbad failed, [llength $markers] markers)"
    lappend files $wcfg
  }
  return $files
}

proc wv_show {} {
  set files [wv_build]
  # open in reverse so the overview tab is the last opened and stays in front
  foreach w [lreverse $files] {
    if {[catch {open_wave_config $w} e]} { puts "ERROR: open_wave_config $w: $e" } else { puts "WAVES_VIEW_OK: $w" }
  }
}

# markers (batch, build_waves.sh markers): run the live snapshot to 1 ps before and 1 ps after
# every marker time and print the probe signals of that marker (array mprobe, keyed by label)
proc wv_markcheck {} {
  global parts mprobe
  set ms {}
  foreach p $parts { foreach m [lindex $p 4] { lappend ms $m } }
  set ms [lsort -unique -integer -index 1 $ms]
  set now 0
  foreach m $ms {
    lassign $m label tps
    set probes {}
    if {[info exists mprobe($label)]} { set probes $mprobe($label) }
    foreach {when target} [list before [expr {$tps - 1}] after [expr {$tps + 1}]] {
      if {$target > $now} { run [expr {$target - $now}] ps; set now $target }
      set vals {}
      foreach pr $probes {
        set v ?
        catch {set v [get_value -radix hex $pr]}
        lappend vals "[file tail $pr]=$v"
      }
      puts "MARKER_CHECK $label | t=$tps ps | $when (t=$target ps) | [join $vals {  }]"
    }
  }
}

proc wv_main {} {
  set mode gui
  if {[info exists ::env(WAVES_MODE)]} { set mode $::env(WAVES_MODE) }
  switch -- $mode {
    log {
      wv_log
      run all
      wv_after_run
      quit
    }
    check { wv_check; quit }
    markers { wv_markcheck; quit }
    build { wv_build }
    default {
      # build and open only after the window has its full size, so the saved zoom holds
      after 6000 wv_show
    }
  }
}

# a view may redefine this to print values after the run (log mode)
proc wv_after_run {} {}
