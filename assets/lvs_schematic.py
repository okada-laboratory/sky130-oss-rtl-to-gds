#!/usr/bin/env python3
"""Build the LVS *schematic* deck (deck A) for a routed OpenROAD Verilog.

Per the sky130-oss recipe: expand the routed netlist through the
independent PDK SPICE masters (libs.ref/sky130_fd_sc_hd/spice/
sky130_fd_sc_hd.spice) instead of the Magic-extracted masters.

  - yosys read_verilog + write_json gives a trustworthy instance/pin/net
    map (no regex parsing of escaped Verilog names)
  - top subcircuit ports are emitted with the GDS label names so netgen's
    top-level pin matching succeeds against the extracted GDS deck
  - explicit cell power connections are checked, with optional external ports
  - w/l parameters are converted from PDK SI suffixes to plain um
  - only empty PDK masters are excluded; unused outputs remain as distinct
    unconnected nodes. Empty-master exclusions are summarized by
    cell type and the full excluded-instance list is written to
    <deckA>.excluded.txt

PDK is taken from $SKY130A_PDK, or $PDK_ROOT/sky130A (PDK_ROOT defaults to
/usr/local/share/pdk).

Usage:
  python3 lvs_schematic.py <routed_pg.v> <deckA.sp> <top> [--power-ports]
"""
import json
import os
import re
import subprocess
import sys
import tempfile

PDK = os.environ.get(
    "SKY130A_PDK",
    os.path.join(os.environ.get("PDK_ROOT", "/usr/local/share/pdk"), "sky130A"))
PDK_SPICE = PDK + "/libs.ref/sky130_fd_sc_hd/spice/sky130_fd_sc_hd.spice"
PDK_LEF = PDK + "/libs.ref/sky130_fd_sc_hd/lef/sky130_fd_sc_hd.lef"

POWER = {
    "VPWR": "VDD", "VPB": "VDD", "VDD": "VDD",
    "VGND": "VSS", "VNB": "VSS", "VSS": "VSS", "VSUBS": "VSS",
}


def norm_power(name):
    n = name.lstrip("*").strip()
    if "/" in n:
        n = n.rsplit("/", 1)[1]
    return POWER.get(n)


def run_yosys_json(vlog, top):
    with tempfile.TemporaryDirectory() as work:
        jpath = os.path.join(work, "netlist.json")
        cmd = [os.environ.get("YOSYS", "yosys"), "-p", f'read_verilog "{os.path.abspath(vlog)}"; '
               f'hierarchy -top {top}; write_json "{jpath}"']
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            sys.exit(f"yosys failed:\n{r.stdout}\n{r.stderr}")
        with open(jpath) as f:
            data = json.load(f)
    if top not in data["modules"]:
        sys.exit(f"top module {top} not in JSON; have {list(data['modules'])[:5]}")
    return data["modules"][top]


def parse_pdk_masters(path):
    """Return ({cellname: [port, ...]}, {cellname: [body lines]}, order)."""
    masters = {}
    bodies = {}
    order = []
    cur = None
    with open(path) as f:
        for raw in f:
            line = raw.rstrip("\n")
            if line.startswith("+"):
                if cur is not None:
                    masters[cur].extend(line[1:].split())
                continue
            line = line.strip()
            if not line or line.startswith("*"):
                continue
            tok = line.split()
            if tok[0].upper() == ".SUBCKT":
                cur = tok[1]
                masters[cur] = tok[2:]
                bodies[cur] = []
                order.append(cur)
            elif tok[0].upper() == ".ENDS":
                cur = None
            elif cur is not None:
                bodies[cur].append(line)
    return masters, bodies, order


# SI suffixes used by the PDK spice files (base unit of the file: um)
SUFFIX = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3}


def fmt_um(v):
    """Format a plain um value without float noise (0.42, 4.73, 1...)."""
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return s or "0"


def norm_pdk_x(line):
    """w=420000u -> w=0.42 (plain um). Only w/l carry SI suffixes here."""
    tok = line.split()
    for i, t in enumerate(tok):
        m = re.match(r"^(w|l)=([0-9.eE+-]+)([a-zA-Z]?)$", t)
        if m:
            v = float(m.group(2)) * SUFFIX.get(m.group(3), 1.0)
            tok[i] = f"{m.group(1)}={fmt_um(v)}"
    return " ".join(tok)


def parse_lef_pin_dir(path):
    """Return {cellname: {pin: 'IN'/'OUT'/'INOUT'}} from the std-cell LEF."""
    lef = open(path).read()
    dirs = {}
    for m in re.finditer(r"^MACRO (\S+)(.*?)^END \S+", lef, re.S | re.M):
        cell, body = m.group(1), m.group(2)
        d = {}
        for pm in re.finditer(
                r"^  PIN ([A-Za-z0-9_]+)\n((?:  [^\n]*\n)*?)(?=^  (PIN |END))",
                body, re.M):
            pin, pbody = pm.group(1), pm.group(2)
            dm = re.search(r"^    DIRECTION (\w+)", pbody, re.M)
            if dm:
                d[pin] = dm.group(1)
        dirs[cell] = d
    return dirs


def bit_labels(name, spec):
    """Names in Yosys JSON bit order, including nonzero and ascending ranges."""
    width = len(spec["bits"])
    offset = spec.get("offset", 0)
    if width == 1 and offset == 0:
        return [name]
    indices = range(offset, offset + width)
    if spec.get("upto", 0):
        indices = reversed(indices)
    return [f"{name}[{index}]" for index in indices]


def main():
    if len(sys.argv) not in (4, 5) or (len(sys.argv) == 5 and sys.argv[4] != "--power-ports"):
        sys.exit(__doc__)
    vlog, deck_a, top = sys.argv[1], sys.argv[2], sys.argv[3]
    external_power = len(sys.argv) == 5

    mod = run_yosys_json(vlog, top)
    masters, bodies, master_order = parse_pdk_masters(PDK_SPICE)
    has_dev = {c: bool(body) for c, body in bodies.items()}
    pin_dir = parse_lef_pin_dir(PDK_LEF)

    # Bit IDs identify nets; their numeric values don't encode bus position.
    bit2net = {}
    rail_candidates = {"VDD": set(), "VSS": set()}
    for name, spec in mod.get("netnames", {}).items():
        for bit in spec["bits"]:
            if isinstance(bit, int):
                bit2net[bit] = f"__lvs_bit__{bit}"
        pw = POWER.get(name)
        if pw and len(spec["bits"]) == 1 and isinstance(spec["bits"][0], int):
            rail_candidates[pw].add(spec["bits"][0])
    if any(len(bits) != 1 for bits in rail_candidates.values()):
        sys.exit("Expected one explicit routed Verilog net per supply; use write_verilog -include_pwr_gnd")
    rails = {name: next(iter(bits)) for name, bits in rail_candidates.items()}
    if len(set(rails.values())) != 2:
        sys.exit("Routed supply nets are aliased")

    # Key the port mapping by bit ID so a Verilog alias can't hide its label.
    top_ports = []      # labels in emit order
    port_by_bit = {}
    external_rails = set()
    for port, spec in mod["ports"].items():
        pw = POWER.get(port)
        if pw:
            if spec["bits"] != [rails[pw]] or pw in external_rails:
                sys.exit(f"Unsupported power port {port!r}: expected one port per supply")
            external_rails.add(pw)
            if not external_power:
                continue
        for label, bit in zip(bit_labels(port, spec), spec["bits"]):
            if not isinstance(bit, int):
                sys.exit(f"Port {label} is a raw constant; export routed tie-cell connections")
            if not pw and bit in rails.values():
                sys.exit(f"Signal port {label} is aliased to a supply")
            if bit in port_by_bit:
                sys.exit(f"Aliased top pins {port_by_bit[bit]} and {label}; use a deck that preserves pin aliases")
            top_ports.append(label)
            port_by_bit[bit] = label
    if external_power and external_rails != set(rails):
        sys.exit("--power-ports requires both named supply ports in routed Verilog")
    if any(label.startswith(("__lvs_bit__", "__lvs_nc__")) for label in top_ports):
        sys.exit("Top port uses a reserved LVS node prefix")

    # instances
    cells = mod.get("cells", {})
    out = []
    out.append(f".subckt {top}")
    out.extend("+ " + p for p in top_ports)
    used_cells = set()
    excluded = []
    empty_master = {}
    problems = []
    for inst in sorted(cells):
        cell = cells[inst]["type"]
        conns = cells[inst]["connections"]
        mports = masters.get(cell)
        if mports is None:
            problems.append(f"no PDK master for cell {cell} (inst {inst})")
            continue
        used_cells.add(cell)
        # pure-metal fillers / tap cells: empty PDK master body (no
        # devices) and absent from the extracted layout deck (magic
        # imports them as non-electrical)
        if not has_dev.get(cell):
            empty_master[cell] = empty_master.get(cell, 0) + 1
            excluded.append(inst)
            continue
        nets = []
        for p in mports:
            pw = norm_power(p)
            if pw and conns.get(p) != [rails[pw]]:
                problems.append(f"{inst}/{p}: missing or incorrect explicit supply connection")
            elif p in conns:
                bits = conns[p]
                if len(bits) != 1:
                    problems.append(f"{inst}/{p}: multi-bit conn {bits}")
                    continue
                net = bit2net.get(bits[0])
                if net is None:
                    problems.append(f"{inst}/{p}: bit {bits[0]} has no netname")
                    continue
                nets.append(port_by_bit.get(bits[0], net))
            elif pin_dir.get(cell, {}).get(p) == "OUTPUT":
                nets.append(f"__lvs_nc__{len(out)}_{p}")
            else:
                problems.append(f"{inst}: master port {p} not connected in netlist")
        # SPICE instance syntax: class/model name LAST
        out.append(f"X{inst} " + " ".join(nets) + f" {cell}")
    out.append(".ends")

    # cross-checks
    missing = used_cells - set(masters)
    if missing:
        problems.append(f"cells without PDK master: {sorted(missing)}")

    if empty_master:
        detail = ", ".join(f"{c} x{n}" for c, n in sorted(empty_master.items()))
        print(f"NOTE: excluding {sum(empty_master.values())} filler/tap "
              f"instances with empty PDK master body ({detail})")
    if problems:
        print("PROBLEMS:")
        for p in problems:
            print("  ", p)
        sys.exit(1)

    top_deck, out = out, []
    # PDK masters for the cells actually used (port names are irrelevant
    # to netgen's net-name expansion; w/l normalized to plain um to match
    # the layout deck's units)
    for cell in master_order:
        if cell not in used_cells or not has_dev[cell]:
            continue
        hdr = f".subckt {cell} " + " ".join(masters[cell])
        if len(hdr) > 96:
            parts = hdr.split()
            out.append(" ".join(parts[:3]))
            out.extend("+ " + p for p in parts[3:])
        else:
            out.append(hdr)
        out.extend(norm_pdk_x(l) for l in bodies[cell])
        out.append(".ends")

    with open(deck_a, "w") as f:
        f.write("\n".join(out + top_deck) + "\n")
    print(f"wrote {deck_a}: top ports={len(top_ports)}, "
          f"instances={len(cells) - len(excluded)}, masters={len(used_cells)}")
    ex_path = deck_a + ".excluded.txt"
    with open(ex_path, "w") as f:
        f.writelines(f"{inst}\n" for inst in excluded)
    if excluded:
        print(f"excluded {len(excluded)} instances (full list: {ex_path})")
    print("top ports:", " ".join(top_ports[:6]), "...")


if __name__ == "__main__":
    main()
