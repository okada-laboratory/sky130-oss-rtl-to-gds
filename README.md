# SKY130A Open-Source RTL-to-GDS Skill

An agent skill for taking a design through Icarus Verilog simulation, Yosys synthesis, OpenROAD place and route, KLayout streamout and DRC, and Magic/Netgen LVS. It targets the SKY130A PDK with the `sky130_fd_sc_hd` library.

## Install in Codex/Claude/OpenCode/etc

```sh
git clone https://github.com/okada-laboratory/sky130-oss-rtl-to-gds.git \
  "$HOME/.agents/skills/sky130-oss-rtl-to-gds"
```

Invoke `$sky130-oss-rtl-to-gds` in a project and provide the RTL top module, timing constraints, and PDK location. [SKILL.md](SKILL.md) covers synthesis and validation. Use the project's P&R flow if it has one, or start with the bundled OpenROAD flow below.

## Prerequisites

Use an open_pdks SKY130A installation with `libs.ref` and `libs.tech`. Install Icarus Verilog, Yosys, OpenROAD, KLayout with embedded Python and Ruby, Magic, Netgen, and Python 3. The KLayout helpers target the 0.30 API, with the LEF/DEF reader enabled.

Check the installed Liberty filename before running synthesis. If the PDK ships `.lib.gz`, decompress it to the run directory before filtering or passing it to a tool that expects plain `.lib`. Use the same library corner throughout the run.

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
