# Magic pass on a GDS: DRC check + hierarchical SPICE extraction (LVS deck B).
#
# Run from the working directory where <top>.spice should be written:
#   MGDS=design.gds MTOP=top PDK_ROOT=/path/to/pdk \
#   DISPLAY= magic -dnull -nowindow -noconsole \
#     -rcfile $PDK_ROOT/sky130A/libs.tech/magic/sky130A.magicrc \
#     magic_extract.tcl
#
# drc euclidean on is assumed to be set by sky130A.magicrc.
# Magic 8.3: the in-magic ext2spice takes SUBCOMMANDS, not the standalone
# -f/-o flags (ext2spice -f hspice -o file silently writes nothing). Run
# `extract all` first, then the ext2spice subcommands, then bare ext2spice
# with the top cell loaded -> writes <top>.spice into cwd.

gds read $env(MGDS)
load $env(MTOP)

# ---- DRC ----
drc check
drc catchup
proc trycmd {cmd} {
  if {[catch {set v [eval $cmd]} e]} { return "ERR:$e" }
  return $v
}
puts "MAGIC_DRC_COUNT_LIST [trycmd {drc list count total}]"
puts "MAGIC_DRC_STAT_BARE [trycmd {drc statistics}]"

# ---- SPICE extraction (ext2spice, hierarchical, std-cell subcircuits) ----
extract all
ext2spice subcircuits on
ext2spice hierarchy on
ext2spice format hspice
ext2spice
puts "MAGIC_EXTRACT_DONE"
exit
