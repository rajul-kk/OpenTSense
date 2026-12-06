# F60: G97's static IR (gates/g97/ir.tcl) with the PDN's layer and via resistances scaled first.
# env as gates/g97/ir.tcl, plus K_LOW (M1-M3 and V1-V3), K_MID (M4-M7 and V4-V7); M8, M9, V8, V9 unchanged.
# ONLY (optional, the dry check): "metal" scales only routing layers, "via" only cut layers; default both.
source /work/gates/g96/dry/load_routed.tcl
set only [expr {[info exists ::env(ONLY)] ? $::env(ONLY) : "both"}]
set tech [ord::get_db_tech]
foreach l [$tech getLayers] {
  set n [$l getName]
  if {[regexp {^[MV]([1-3])$} $n]} { set k $::env(K_LOW) } elseif {[regexp {^[MV]([4-7])$} $n]} { set k $::env(K_MID) } else { continue }
  if {($only eq "metal" && [string index $n 0] eq "V") || ($only eq "via" && [string index $n 0] eq "M")} { continue }
  set r0 [$l getResistance]
  $l setResistance [expr {$r0 * $k}]
  puts "SCALED $n $r0 -> [$l getResistance]"
}
if {$::env(VCD) ne "none"} {
  read_vcd -scope $::env(VCD_SCOPE) $::env(VCD)
  report_activity_annotation
}
report_power -digits 8
foreach net {VDD VSS} {
  puts "CHECK $net:"
  check_power_grid -net $net -error_file $::env(OUT)/check_$net.rpt
  foreach src $::env(SOURCES) {
    puts "ANALYZE $net $src:"
    analyze_power_grid -net $net -source_type $src -voltage_file $::env(OUT)/v_${net}_$src.csv \
      -error_file $::env(OUT)/err_${net}_$src.rpt
  }
}
