# SKY130A OSS RTL-to-GDS

Agent skill and reference flow for SKY130A `sky130_fd_sc_hd` standard-cell blocks: Icarus simulation, Yosys synthesis, OpenROAD placement/routing, KLayout GDS/DRC, and Magic/Netgen LVS.

```sh
git clone https://github.com/okada-laboratory/sky130-oss-rtl-to-gds.git \
  "$HOME/.agents/skills/sky130-oss-rtl-to-gds"
```

Invoke `$sky130-oss-rtl-to-gds` with your RTL top, constraints, and PDK location. Prefer the project's own flow when available. See [SKILL.md](SKILL.md) for stage checks, limitations, and recovery.

## Run

Put `python3`, `yosys`, `iverilog`, `vvp`, `openroad`, `klayout`, `magic`, and `netgen` on `PATH`. KLayout needs embedded Python, Ruby and the LEF/DEF reader. Set `SKY130A_PDK` to the installed open_pdks `sky130A` directory, or `PDK_ROOT` to its parent.

```sh
TOP=my_top TB_TOP=tb_my_top SDC=constraints.sdc CORNER=tt_025C_1v80 \
ABC_DELAY_PS=20000 bash ~/.agents/skills/sky130-oss-rtl-to-gds/assets/run_hd.sh \
  my_top.v -- tb_my_top.sv
```

List RTL files before `--` and testbench files after it. Use a self-checking bench with named ports and `$fatal` on failure. The runner targets one internal supply pair and signal-only GLS; adapt it for other configurations. `FLOORPLAN_ARGS` and `PDN_TCL` are optional project overrides.

Outputs and stage logs are saved in a new `sky130-run.*` directory. Set `RCX_RULES` only if you have compatible extraction rules; otherwise timing is placement-estimated. KLayout covers BEOL and off-grid checks, and routed GLS is functional, not annotated. Review the LVS pin/property results and timing reports before declaring signoff.

Tested end-to-end on Example 2 with [IIC-OSIC-TOOLS](https://github.com/iic-jku/IIC-OSIC-TOOLS) (`hpretl/iic-osic-tools`, OpenROAD 26Q4 and KLayout 0.30.14): GDS streamout, DRC, LVS, and routed GLS passed.

## Example prompts

### Example 1 (simple convinational logic)

```text
Use $sky130-oss-rtl-to-gds to design and implement a counter multiplier
in Verilog. Create two unsigned 8-bit up-counters with a shared clock
and synchronous reset, and give each counter its own enable input.
Expose the full 32-bit unsigned product of the two counter values.

Create a self-checking testbench that covers reset, independent enables,
wraparound, and multiplication. Simulate the RTL, create timing constraints,
synthesize with Yosys, and place and route with OpenROAD. Generate the GDS
layout and run DRC and LVS. Reuse the testbench to run post-layout gate-level
simulation on the routed netlist. Report the output files, setup and hold
slack, and verification results.
```

### Example 2 (simple convinational logic)

```text
Write Verilog for two 8-bit counters and multiply their outputs. Use open-source EDA tools to target SKY130, generate the GDS layout, run DRC/LVS, and perform post-layout gate-level simulation.
```

### Example 3 (RISC-V layout generation)

```text
Clone https://github.com/lowrisc/ibex and implement the maxperf configuration using open-source EDA tools targeting SKY130. Complete the RTL-to-GDS flow, pass DRC/LVS, and perform post-layout gate-level simulation.
```

### Example 4 (RISC-V layout generation with reference script)
```text
Clone https://github.com/lowrisc/ibex and implement the maxperf configuration using open-source EDA tools targeting SKY130. Complete the RTL-to-GDS flow, pass DRC/LVS, and perform post-layout gate-level simulation.
Use https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts
```
