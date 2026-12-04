# F52 dry, step 2: worst setup/hold slack of the G99 Ibex layout at one corner, at the SDC clock (1,400 ps).
# Same reads as opentsense/power/vcd_power.tcl (env RES, CORNER, VTS). Run in the ORFS image: openroad -no_init -exit slack.tcl
set L /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM
read_db $::env(RES)/6_final.odb
foreach vt $::env(VTS) {
  # one Liberty file per cell family, the oldest date code (as opentsense/power/vcd_power.tcl)
  foreach fam {AO INVBUF OA SIMPLE} { read_liberty [lindex [lsort [glob $L/asap7sc7p5t_${fam}_${vt}_$::env(CORNER)_nldm_2*.lib.gz]] 0] }
  read_liberty [lindex [lsort [glob $L/asap7sc7p5t_SEQ_${vt}_$::env(CORNER)_nldm_2*.lib]] 0]
}
read_sdc $::env(RES)/6_final.sdc
read_spef $::env(RES)/6_final.spef
set_propagated_clock [all_clocks]
puts "corner $::env(CORNER)"
puts "wns_max [sta::worst_slack_cmd max]"
puts "wns_min [sta::worst_slack_cmd min]"
puts "tns_max [sta::total_negative_slack_cmd max]"
report_checks -path_delay max -format end -group_path_count 1
