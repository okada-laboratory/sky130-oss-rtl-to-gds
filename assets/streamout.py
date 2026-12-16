#!/usr/bin/env python3
"""Stream out a routed DEF to a SKY130A GDS with KLayout (pya).

Run (KLayout batch mode does NOT pass extra positional args to the script;
use -rd variables, which appear as Python globals, or the env vars):
  klayout -b -r streamout.py \
    -rd input=routed.def -rd output=out.gds -rd top=TOP [-rd pdk=/path/sky130A]
  # or: DEF=routed.def GDS=out.gds TOP=TOP [SKY130A_PDK=/path/sky130A] \
  #     klayout -b -r streamout.py

pdk defaults to $PDK_ROOT/sky130A (open_pdks layout; PDK_ROOT defaults to
/usr/local/share/pdk).

KLayout 0.30 API (verified empirically on this build):
- The LEF/DEF plugin (db_plugins/liblefdef.so) extends LoadLayoutOptions
  with a `lefdef_config` property (LEFDEFReaderConfiguration).
  `Layout.read(file, LEFDEFReaderConfiguration)` is NOT a valid overload;
  the config must be attached to a LoadLayoutOptions object.
- cfg.macro_layout_files = [std-cell GDS] resolves every macro instance to
  its real geometry (no dummy macro warnings).
- lef_files = [nom.tlef, cell.lef] in that order (cell LEF alone silently
  loses technology vias when the tech LEF is added)
- map_file = sky130A.map, dbu = 0.001, produce_special_routing = true
- suppress LEFPIN / LEF-label / fill outputs, but keep the top-cell pin
  labels (produce_labels = true) so Magic/Netgen LVS sees the port names
- SaveLayoutOptions.select_cell(top); layout.write(gds, sopt)
- layout.write is the write method (Layout.save does not exist);
  select_cell takes a cell-index int; layout.cells() returns a count int.

To write the bounds of the final GDS top for headless Magic:
  klayout -b -r streamout.py -rd input=final.gds -rd top=TOP -rd bounds_file=magic.bounds
"""
from math import ceil, floor
import os
import re
import sys

import pya


def getarg(name, env, default=None):
    v = globals().get(name)
    if v is None:
        v = os.environ.get(env)
    return v if v is not None else default


DEF = getarg("input", "DEF")
GDS = getarg("output", "GDS")
TOP = getarg("top", "TOP")
BOUNDS_FILE = getarg("bounds_file", "BOUNDS_FILE")
PDK = getarg("pdk", "SKY130A_PDK")
if PDK is None:
    PDK = os.path.join(os.environ.get("PDK_ROOT", "/usr/local/share/pdk"),
                       "sky130A")
if not DEF or not TOP or bool(GDS) == bool(BOUNDS_FILE):
    sys.exit(__doc__)
STD = PDK + "/libs.ref/sky130_fd_sc_hd"

layout = pya.Layout()

if BOUNDS_FILE:
    layout.read(DEF)
    cell = next((cell for cell in layout.top_cells() if cell.name == TOP), None)
    if cell is None or cell.bbox().empty():
        sys.exit(f"No nonempty GDS top cell named {TOP}")
    bounds = cell.dbbox()
    # Round outward to cover Magic's import/grid rounding.
    coords = (floor(bounds.left), floor(bounds.bottom),
              ceil(bounds.right), ceil(bounds.top))
    with open(BOUNDS_FILE, "w") as outfile:
        outfile.write(" ".join(f"{value}um" for value in coords) + "\n")
    sys.exit(0)

opts = pya.LoadLayoutOptions()
cfg = opts.lefdef_config
cfg.lef_files = [
    STD + "/techlef/sky130_fd_sc_hd__nom.tlef",
    STD + "/lef/sky130_fd_sc_hd.lef",
]
cfg.map_file = PDK + "/libs.tech/klayout/tech/sky130A.map"
cfg.dbu = 0.001
cfg.macro_layout_files = [STD + "/gds/sky130_fd_sc_hd.gds"]
cfg.produce_special_routing = True
cfg.produce_lef_pins = False
cfg.produce_lef_labels = False
cfg.produce_labels = True
cfg.produce_fills = False
layout.read(DEF, opts)

top = next((cell for cell in layout.top_cells() if cell.name == TOP), None)
if top is None:
    sys.exit(f"DEF top cell not found: {TOP}")

# ---- verification: DEF pins retained as top-cell GDS labels? ----
text = open(DEF).read()
m = re.search(r"^PINS \d+ ;(.*?)^END PINS", text, re.S | re.M)
expected = set()
if m:
    for line in m.group(1).splitlines():
        pm = re.match(r"^\s*- (\S+) \+ NET", line)
        if pm:
            expected.add(pm.group(1))

labels = set()
label_layers = set()
for idx in layout.layer_indexes():
    info = layout.get_info(idx)
    if info.datatype == 5:  # label layers (*LABEL)
        for shape in top.each_shape(idx):
            if shape.is_text():
                labels.add(shape.text.string)
                label_layers.add(info.name)
missing = expected - labels
print(f"top labels found: {len(labels)}, expected pins: {len(expected)}, "
      f"on {sorted(label_layers)}")
if not expected:
    print("WARNING: no PINS found in DEF")
elif missing:
    sys.exit(f"Missing DEF pin labels: {sorted(missing)}")
else:
    print("all top pin labels present")
power_labels = {"VDD", "VSS", "VPWR", "VGND", "VPB", "VNB"}
if labels & power_labels:
    print("power labels present:", sorted(labels & power_labels))
else:
    print("NOTE: no top labels with the standard SKY130 supply names")

sopt = pya.SaveLayoutOptions()
sopt.select_cell(top.cell_index())
layout.write(GDS, sopt)
print("wrote", GDS)
