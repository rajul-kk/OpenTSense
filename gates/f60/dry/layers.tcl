# F60 probe: the tech layers' and vias' resistances stored in the routed ASAP7 layout.
read_db $::env(RES)/6_final.odb
set tech [ord::get_db_tech]
foreach l [$tech getLayers] { puts "LAYER [$l getName] [$l getType] R=[$l getResistance] W=[$l getWidth]" }
foreach v [$tech getVias] { puts "VIA [$v getName] R=[$v getResistance]" }
