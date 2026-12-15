# OpenROAD / SKY130A HD. Source after linking the design; apply after CTS:
#   create_sky130_hd_clock_ndr clk_ndr
#   assign_ndr -ndr clk_ndr -all_clocks
# Re-route, stream out with the tech LEF, and rerun the unmodified DRC deck.
# This prevents subminimum met5 clock wires; it is not a GDS patch.
proc create_sky130_hd_clock_ndr {name {width 0.4} {spacing 0.4}} {
    set met5_width [expr {max(1.6, $width)}]
    set met5_spacing [expr {max(1.6, $spacing)}]
    create_ndr -name $name \
        -width [list li1:met4 $width met5 $met5_width] \
        -spacing [list li1:met4 $spacing met5 $met5_spacing]
}
