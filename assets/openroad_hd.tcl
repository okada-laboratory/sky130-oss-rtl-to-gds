# Starting point for a standard-cell-only, single-supply SKY130A HD block.
# The project owns the mapped netlist, SDC, floorplan and signoff criteria.
proc required_env {name} {
    if {![info exists ::env($name)] || $::env($name) eq ""} {
        error "Set $name before running this script"
    }
    return $::env($name)
}

proc check_internal_pdn {block required_layers required_vias} {
    foreach rail {VDD VSS} {
        set net [$block findNet $rail]
        if {$net eq "NULL" || ![llength [$net getITerms]] || ![llength [$net getSWires]]} {
            error "Missing cell connections or special wires on $rail"
        }
        set layers {}
        set vias {}
        foreach wire [$net getSWires] {
            foreach shape [$wire getWires] {
                if {[$shape isVia]} {
                    set via [$shape getBlockVia]
                    if {$via eq "NULL"} {
                        set via [$shape getTechVia]
                    }
                    dict set vias [list [[$via getBottomLayer] getName] \
                                        [[$via getTopLayer] getName]] 1
                } else {
                    dict set layers [[$shape getTechLayer] getName] 1
                }
            }
        }
        foreach layer $required_layers {
            if {![dict exists $layers $layer]} {
                error "$rail has no special wire on $layer; check PDN geometry and floorplan"
            }
        }
        foreach via $required_vias {
            if {![dict exists $vias $via]} {
                error "$rail has no via between $via; check PDN geometry and floorplan"
            }
        }
        check_power_grid -net $rail -dont_require_terminals
    }
}

set top [required_env TOP]
set liberty [required_env LIBERTY]
set netlist [required_env NETLIST]
set sdc [required_env SDC]
set out [file normalize [required_env OUT_DIR]]
set assets [file dirname [file normalize [info script]]]
set pdn_tcl [file join $assets pdn_hd.tcl]
if {[info exists env(PDN_TCL)] && $env(PDN_TCL) ne ""} {
    set pdn_tcl [file normalize $env(PDN_TCL)]
}
set rcx_rules ""
if {[info exists env(RCX_RULES)] && $env(RCX_RULES) ne ""} {
    set rcx_rules [file normalize $env(RCX_RULES)]
}
if {[info exists env(SKY130A_PDK)] && $env(SKY130A_PDK) ne ""} {
    set pdk $env(SKY130A_PDK)
} else {
    set pdk [file join [required_env PDK_ROOT] sky130A]
}
set std [file join $pdk libs.ref sky130_fd_sc_hd]
set techlef [file join $std techlef sky130_fd_sc_hd__nom.tlef]
set celllef [file join $std lef sky130_fd_sc_hd.lef]
set inputs [list $liberty $netlist $sdc $techlef $celllef $pdn_tcl]
if {$rcx_rules ne ""} {
    lappend inputs $rcx_rules
}
foreach path $inputs {
    if {![file isfile $path] || ![file readable $path]} {
        error "Cannot read $path"
    }
}
if {[file exists $out]} {
    error "Choose a new OUT_DIR (already exists: $out)"
}

# Reject invalid constraints before creating a run or starting placement.
read_lef $techlef
read_lef $celllef
read_liberty $liberty
read_verilog $netlist
link_design $top
read_sdc $sdc
set block [ord::get_db_block]
foreach pin {VDD VSS VPWR VGND VPB VNB} {
    if {[$block findBTerm $pin] ne "NULL"} {
        error "Template expects internal supplies; configure the project PDN for port $pin"
    }
}
# Some OpenROAD builds cannot write guides to absolute paths containing
# spaces. Use relative output filenames inside the run directory.
file mkdir $out
cd $out
set_wire_rc -signal -layer met2
set_wire_rc -clock -layer met5

set floorplan_args {-utilization 35 -core_space 4}
if {[info exists env(FLOORPLAN_ARGS)]} {
    set floorplan_args $env(FLOORPLAN_ARGS)
}
initialize_floorplan -site unithd {*}$floorplan_args
make_tracks
place_pins -hor_layers met3 -ver_layers met2
repair_tie_fanout sky130_fd_sc_hd__conb_1/HI
repair_tie_fanout sky130_fd_sc_hd__conb_1/LO
global_placement -density 0.65
estimate_parasitics -placement
repair_design
detailed_placement
tapcell -distance 13 -tapcell_master sky130_fd_sc_hd__tapvpwrvgnd_1 \
    -endcap_master sky130_fd_sc_hd__decap_3

set clocks [all_clocks]
if {[llength $clocks] && [llength [all_registers]]} {
    clock_tree_synthesis -root_buf sky130_fd_sc_hd__clkbuf_16 \
        -buf_list {sky130_fd_sc_hd__clkbuf_2 sky130_fd_sc_hd__clkbuf_4 sky130_fd_sc_hd__clkbuf_8 sky130_fd_sc_hd__clkbuf_16} \
        -dont_use_dummy_load
    set_propagated_clock $clocks
    source [file join $assets clock_ndr.tcl]
    create_sky130_hd_clock_ndr clk_ndr
    assign_ndr -ndr clk_ndr -all_clocks
    estimate_parasitics -placement
    repair_timing -setup
    repair_timing -hold
    detailed_placement
}
check_placement

add_global_connection -net VDD -pin_pattern {^(VPWR|VPB)$} -power
add_global_connection -net VSS -pin_pattern {^(VGND|VNB)$} -ground
global_connect
set required_pdn_layers {}
set required_pdn_vias {}
source $pdn_tcl

set_routing_layers -signal met1-met5 -clock met4-met5
global_route
repair_antennas sky130_fd_sc_hd__diode_2
filler_placement {sky130_fd_sc_hd__fill_8 sky130_fd_sc_hd__fill_4 sky130_fd_sc_hd__fill_2 sky130_fd_sc_hd__fill_1}
global_connect
check_internal_pdn $block $required_pdn_layers $required_pdn_vias
write_db preroute.odb
write_guides preroute.guide
detailed_route -output_drc router_drc.rpt
check_internal_pdn $block $required_pdn_layers $required_pdn_vias
write_db routed.odb
write_def routed.def
write_verilog routed.v
write_verilog -include_pwr_gnd routed_pg.v
write_sdc routed.sdc

if {$rcx_rules ne ""} {
    define_process_corner -ext_model_index 0 extracted
    set_extraction_rules_file $rcx_rules
    extract_parasitics -lef_res
    write_spef routed.spef
    read_spef -replace routed.spef
    report_parasitic_annotation -report_unannotated > parasitic_annotation.rpt
    report_checks -path_delay max > setup.rpt
    report_checks -path_delay min > hold.rpt
    write_sdf -include_typ routed.sdf
} else {
    puts "OpenRCX rules not supplied: reporting placement-estimated timing, not extracted timing."
    estimate_parasitics -placement
    report_checks -path_delay max > setup.estimated.rpt
    report_checks -path_delay min > hold.estimated.rpt
}
puts "FLOW DONE"
