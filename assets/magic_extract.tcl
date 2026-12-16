# Magic pass on a GDS: DRC check + hierarchical SPICE extraction (LVS deck B).
#
# Run from the working directory where <top>.spice should be written:
#   MGDS=design.gds MTOP=top MBOX="$(cat magic.bounds)" PDK_ROOT=/path/to/pdk \
#   DISPLAY= magic -dnull -nowindow -noconsole \
#     -rcfile $PDK_ROOT/sky130A/libs.tech/magic/sky130A.magicrc \
#     magic_extract.tcl
#
# drc euclidean on is assumed to be set by sky130A.magicrc.
# Magic 8.3: the in-magic ext2spice takes SUBCOMMANDS, not the standalone
# -f/-o flags (ext2spice -f hspice -o file silently writes nothing). Run
# `extract all` first, then the ext2spice subcommands, then bare ext2spice
# with the top cell loaded -> writes <top>.spice into cwd.

if {[tech name] ne "sky130A"} {
  puts stderr "Magic did not load the sky130A technology; check PDK_ROOT and the startup log"
  exit 1
}
if {![info exists env(MBOX)] || [llength $env(MBOX)] != 4} {
  puts stderr "Set MBOX to the four GDS bounds from streamout.py bounds_file mode"
  exit 1
}
if {![file readable $env(MGDS)]} {
  puts stderr "Cannot read GDS: $env(MGDS)"
  exit 1
}
gds read $env(MGDS)
if {[lsearch -exact [cellname list topcells] $env(MTOP)] < 0} {
  puts stderr "GDS top cell not found: $env(MTOP)"
  exit 1
}
load $env(MTOP)
# The bounds come from the same GDS, with explicit micron suffixes.
box values {*}$env(MBOX)
puts "MAGIC_DRC_BOX $env(MBOX)"

# ---- DRC ----
drc check
drc catchup
# `drc why` prints each distinct violation reason under the box, or
# "No errors found." when the count is 0.
drc why
set count [drc list count total]
if {![string is integer -strict $count]} {
  puts stderr "Magic did not return a numeric DRC count: <$count>"
  exit 1
}
puts "MAGIC_DRC_COUNT_LIST $count"
drc statistics

# ---- SPICE extraction (ext2spice, hierarchical, std-cell subcircuits) ----
# LVS compares topology only and the layout deck builder drops parasitics,
# so disable parasitic R/C extraction: default capacitance extraction can
# hang for many minutes on the top cell.
extract no capacitance
extract no coupling
extract no corners
extract no resistance
extract no length
extract all
ext2spice subcircuits on
ext2spice hierarchy on
ext2spice format hspice
ext2spice
puts "MAGIC_EXTRACT_DONE"
exit
