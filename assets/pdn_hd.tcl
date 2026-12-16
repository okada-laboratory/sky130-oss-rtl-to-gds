# Example SKY130A HD geometry for a core large enough for these offsets.
# For another floorplan, copy this script and point PDN_TCL at the copy.
set_voltage_domain -name CORE -power VDD -ground VSS
define_pdn_grid -name stdcell_grid -voltage_domains CORE
add_pdn_stripe -grid stdcell_grid -layer met1 -width 0.48 -followpins
add_pdn_stripe -grid stdcell_grid -layer met4 -width 1.6 -spacing 1.7 \
    -pitch 153.6 -offset 16.32 -starts_with POWER
add_pdn_stripe -grid stdcell_grid -layer met5 -width 1.6 -spacing 1.7 \
    -pitch 153.18 -offset 16.65 -starts_with POWER
add_pdn_connect -grid stdcell_grid -layers {met1 met4}
add_pdn_connect -grid stdcell_grid -layers {met4 met5}
pdngen -skip_trim

# Geometry required on each rail, in addition to electrical connectivity.
set required_pdn_layers {met1 met4 met5}
set required_pdn_vias {{met1 met2} {met2 met3} {met3 met4} {met4 met5}}
