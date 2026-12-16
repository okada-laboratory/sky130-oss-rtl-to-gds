# SKY130A Open-Source RTL-to-GDS Skill

An agent skill for taking a design through Icarus Verilog simulation, Yosys synthesis, OpenROAD place and route, KLayout streamout and DRC, and Magic/Netgen LVS. It targets the SKY130A PDK with the `sky130_fd_sc_hd` library.

## Install in Codex

```sh
git clone https://github.com/okada-laboratory/sky130-oss-rtl-to-gds.git \
  "$HOME/.agents/skills/sky130-oss-rtl-to-gds"
```

Invoke `$sky130-oss-rtl-to-gds` in a project and provide the RTL top module, timing constraints, and PDK location. [SKILL.md](SKILL.md) covers synthesis and validation. Use the project's P&R flow if it has one, or start with the bundled OpenROAD flow below.

## Prerequisites

Use an open_pdks SKY130A installation with `libs.ref` and `libs.tech`. Install Icarus Verilog, Yosys, OpenROAD, KLayout with embedded Python and Ruby, Magic, Netgen, and Python 3. The KLayout helpers target the 0.30 API, with the LEF/DEF reader enabled.

Check the installed Liberty filename before running synthesis. If the PDK ships `.lib.gz`, decompress it to the run directory before filtering or passing it to a tool that expects plain `.lib`. Use the same library corner throughout the run.

## OpenROAD starting point

[`openroad_hd.tcl`](assets/openroad_hd.tcl) runs floorplanning, placement, tap/endcap insertion, CTS, timing repair, PDN generation, antenna repair, fillers and detailed routing. It takes a mapped HD netlist and the project's SDC. It is a template for standard-cell-only blocks with one internal VDD/VSS pair. For macros, exported power terminals, additional domains, or custom pin/clock constraints, adapt the template or use the project's flow.

```sh
skill="$HOME/.agents/skills/sky130-oss-rtl-to-gds"
export SKY130A_PDK=/path/to/sky130A # or set PDK_ROOT to its parent
export TOP=design_top NETLIST="$PWD/mapped.v" SDC="$PWD/design.sdc"
export LIBERTY="$PWD/timing.lib"   # plain Liberty for the chosen corner
export OUT_DIR="$PWD/run-01"       # must not already exist
# Optional: export RCX_RULES=/absolute/path/to/corner-matched-extraction-rules
openroad -no_init -exit "$skill/assets/openroad_hd.tcl"
```

Use `FLOORPLAN_ARGS` to override the floorplan (a Tcl list, e.g. `-die_area {0 0 60 60} -core_area {4 4 56 56}` in µm). Copy [`pdn_hd.tcl`](assets/pdn_hd.tcl) and set `PDN_TCL` to the copy to change stripe layers, pitch or offsets; keep the template's internal VDD/VSS names or adapt the surrounding flow as well. The example PDN specifies required wire layers and via-layer pairs that the template checks for both rails. Inspect `routed.def` → `SPECIALNETS` for the intended number and placement of stripes, especially on small or narrow cores. `RCX_RULES` enables SPEF/SDF export and extracted setup/hold reports; without it the template does not perform extracted STA.

The outputs include `routed.def`, `routed.odb`, `routed.v` and `routed_pg.v`. The latter includes explicit PG connections for power-aware simulation. Review router DRC and timing reports separately from physical verification.

## Physical verification

Use a fresh working directory for each run, with `routed.def` and `routed.v` from the same OpenROAD run. Set the absolute path to the installed skill, the SKY130A PDK directory, and the design's actual top module name. Stop if any tool invocation fails.

```sh
skill="$HOME/.agents/skills/sky130-oss-rtl-to-gds"
export PDK_ROOT=/path/to/pdk  # contains sky130A/
export SKY130A_PDK="$PDK_ROOT/sky130A"
top=design_top

klayout -b -r "$skill/assets/streamout.py" \
  -rd input=routed.def -rd output=raw.gds -rd "top=$top"
"$skill/assets/run_drc.sh" raw.gds "$PWD/raw.drc"
```

Check the streamout pin labels and inspect the KLayout report. The bundled deck invocation enables BEOL and off-grid checks. If the report identifies short met3 via2–via3 hops under m3.6, the optional repair is:

```sh
klayout -zz -rd input=raw.gds -rd output=repaired.gds -rd "top=$top" \
  -rm "$skill/assets/repair_gds.rb"
"$skill/assets/run_drc.sh" repaired.gds "$PWD/repaired.drc"
```

Use a new output path when repeating a repair. `repair_gds.rb` refuses to overwrite an existing GDS.
The DRC wrapper exits successfully when the deck ran and produced a report, even if the report has markers. Check the marker count before accepting the result.

An `m1.1` marker at a right-angle route can come from two flat-ended DEF paths whose streamed union leaves an undersized corner. Compare the marker coordinates with the DEF net and the GDS geometry before changing anything. Prefer correcting the route or streamout; if a verified single-net geometry correction is needed, write a separate GDS, rerun the unchanged deck, and rerun Magic extraction and LVS on that exact GDS. The bundled met3 repair is specific to `m3.6`.

After reviewing the deck results, set `gds` to the GDS selected for Magic DRC and LVS. Run each command from the working directory.

```sh
gds=raw.gds  # use repaired.gds if repair was applied and verified
klayout -b -r "$skill/assets/streamout.py" \
  -rd "input=$gds" -rd "top=$top" -rd bounds_file=magic.bounds
"$skill/assets/run_magic.sh" "$gds" "$top" magic.bounds extracted
python3 "$skill/assets/lvs_schematic.py" routed.v schematic.sp "$top"
python3 "$skill/assets/lvs_layout.py" "extracted/$top.spice" layout.sp "$top"
DISPLAY= netgen -batch lvs "layout.sp $top" "schematic.sp $top" \
  "$SKY130A_PDK/libs.tech/netgen/sky130A_setup.tcl" lvs.rpt -pinnumbers
if ! grep -q '^Final result: Circuits match uniquely\.$' lvs.rpt ||
   grep -qi 'property errors' lvs.rpt; then
  echo "LVS failed; inspect lvs.rpt" >&2
  exit 1
fi
```

Check the Magic DRC count, the top-level LVS result, and the named top-level pins. Apply the full set of rule decks and checks required by your project before sign-off.

The KLayout bounds step reads the selected final GDS, including any repair, to set an explicit DRC box for headless Magic. `run_magic.sh` requires a new extraction directory, contains `.ext`, SPICE and `magic.log` there, and checks `MAGIC_DRC_COUNT_LIST 0`, `MAGIC_EXTRACT_DONE` and the new top-level SPICE file. The helper reconciles `SKY130A_PDK` with Magic startup files that use `PDK_ROOT/sky130A`. The script disables parasitic extraction for LVS; use OpenRCX or a separate extraction run for timing parasitics. Require a freshly generated Netgen report with a matching final result.

Netgen can exit zero on a pin mismatch, and can report `Circuits match uniquely` despite an antenna-diode property mismatch. Check the final status **and** reject property errors. Verify the top-level pins match by name and review unexpected unresolved subcircuits and any excluded instances.

The LVS helpers target a single VDD/VSS supply pair. Export the routed Verilog and DEF with consistent supply-port exposure: if either rail is exposed as a named top port, the corresponding labeled port must be present in the GDS-derived deck too. The schematic helper supports ascending and nonzero bus ranges. Yosys JSON can encode a `[0:0]` vector as a scalar; compare the actual DEF labels if using one-bit vectors. Use an alias-aware LVS deck if distinct top pins share a single Verilog net. Do not delete a port to make LVS pass. Preserve antenna diodes in the comparison, including area and perimeter.

## Resuming routing and checking timing

For small blocks, set the met4/met5 power/ground pair spacing explicitly (`-spacing 1.7` µm with the HD recipe in `SKILL.md`). Inspect the DEF `SPECIALNETS` and check connectivity after PDN generation; a connected grid can still lack an intended upper-metal stripe after trimming. If you need to preserve those stripes, test `pdngen -skip_trim` and recheck the resulting grid, connectivity, and DRC.

Save the pre-route ODB and guides together. On restart, load the matching Liberty, ODB, SDC, and guides; restore the routing-layer settings and reapply `set_propagated_clock [all_clocks]` after reading SDC for a post-CTS checkpoint. An ODB already embeds the LEF data. Use a fresh `detailed_route -output_drc` report and check for zero violations; an empty report is the clean format in the tested OpenROAD build. Check timing separately using SPEF and propagated clocks.

Run the project testbench on RTL before mapping, then on the routed netlist with both SKY130 HD simulation model files. Check reset, enables, wraparound and full-width results where applicable. Inspect the routed netlist for the actual supply names and whether they are internal nets or ports. Report functional GLS separately from timing GLS: a passing scoreboard does not establish that SDF annotation succeeded. Check annotation diagnostics before claiming timing GLS coverage.

## Validation scope

The bundled OpenROAD template was exercised on a synchronous FIFO (zero router, KLayout BEOL/off-grid and Magic DRC violations; unique LVS match; 1,038 passing power-aware functional GLS cycles) and a clockless combinational block with a virtual timing clock (zero router DRC violations). A test with the met5 stripes removed confirmed that the required-geometry check fails. The tests used two OpenROAD 26Q4 builds on one Linux host and included paths containing spaces and both PDK environment settings. The physical verification helpers were also exercised on a two-counter multiplier and an enabled pipelined accumulator with exposed supply ports and an extracted antenna diode. Other PDK releases, OSes and tool builds may differ. KLayout results cover the enabled BEOL and off-grid checks; functional GLS results are zero-delay.

## Example prompts

### Example 1

```text
Use $sky130-oss-rtl-to-gds to design and implement a counter multiplier
in Verilog. Create two unsigned 16-bit up-counters with a shared clock
and synchronous reset, and give each counter its own enable input.
Expose the full 32-bit unsigned product of the two counter values.

Create a self-checking testbench that covers reset, independent enables,
wraparound, and multiplication. Simulate the RTL, create timing constraints,
synthesize with Yosys, and place and route with OpenROAD. Generate the GDS
layout and run DRC and LVS. Reuse the testbench to run post-layout gate-level
simulation on the routed netlist. Report the output files, setup and hold
slack, and verification results.
```

### Example 2

```text
Write Verilog for two 16-bit counters and multiply their outputs. Use open-source EDA tools to target SKY130, generate the GDS layout, run DRC/LVS, and perform post-layout gate-level simulation.
```

### Example 3

```text
Clone https://github.com/lowrisc/ibex and implement the maxperf configuration using open-source EDA tools targeting SKY130. Complete the RTL-to-GDS flow, pass DRC/LVS, and perform post-layout gate-level simulation.
```
