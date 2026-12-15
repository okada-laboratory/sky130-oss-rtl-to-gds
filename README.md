# SKY130A Open-Source RTL-to-GDS Skill

An agent skill for taking a design through Icarus Verilog simulation, Yosys synthesis, OpenROAD place and route, KLayout streamout and DRC, and Magic/Netgen LVS. It targets the SKY130A PDK with the `sky130_fd_sc_hd` library.

## Install in Codex

```sh
git clone https://github.com/okada-laboratory/sky130-oss-rtl-to-gds.git \
  "$HOME/.agents/skills/sky130-oss-rtl-to-gds"
```

Invoke `$sky130-oss-rtl-to-gds` in a project and provide the RTL top module, timing constraints, and PDK location. [SKILL.md](SKILL.md) contains the flow and validation guidance. Bring your project's synthesis and P&R scripts or ask the agent to prepare them.

## Prerequisites

Use an open_pdks SKY130A installation with `libs.ref` and `libs.tech`. Install Icarus Verilog, Yosys, OpenROAD, KLayout with embedded Python and Ruby, Magic, Netgen, and Python 3. The KLayout helpers target the 0.30 API, with the LEF/DEF reader enabled.

## Physical verification

Run from a working directory containing `routed.def` and `routed.v` from the same OpenROAD run. Set the absolute path to the installed skill, the PDK parent directory, and the design's actual top module name.

```sh
skill="$HOME/.agents/skills/sky130-oss-rtl-to-gds"
export PDK_ROOT=/path/to/pdk  # contains sky130A/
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

After reviewing the deck results, set `gds` to the GDS selected for Magic DRC and LVS. Run each command from the working directory.

```sh
gds=raw.gds  # use repaired.gds if repair was applied and verified
MGDS="$PWD/$gds" MTOP="$top" DISPLAY= magic -dnull -nowindow -noconsole \
  -rcfile "$PDK_ROOT/sky130A/libs.tech/magic/sky130A.magicrc" \
  "$skill/assets/magic_extract.tcl"
python3 "$skill/assets/lvs_schematic.py" routed.v schematic.sp "$top"
python3 "$skill/assets/lvs_layout.py" "$top.spice" layout.sp "$top"
DISPLAY= netgen -batch lvs "layout.sp $top" "schematic.sp $top" \
  "$PDK_ROOT/sky130A/libs.tech/netgen/sky130A_setup.tcl" lvs.rpt -pinnumbers
```

Check the Magic DRC count, the top-level LVS result, and the named top-level pins. Apply the full set of rule decks and checks required by your project before sign-off.
