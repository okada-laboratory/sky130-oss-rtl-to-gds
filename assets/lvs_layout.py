#!/usr/bin/env python3
"""Build the LVS *layout* deck (deck B) from Magic ext2spice output.

Transformations:
  0. join ext2spice wrapped lines: continuations start with a leading '+',
     long X instance lines and .subckt headers wrap and MUST be rejoined
     before anything else is parsed
  1. drop top-level parasitic C/R/M/L/D lines: the schematic deck has no
     parasitics and LVS compares topology, so extraction parasitics are
     irrelevant (magic's ext2spice emits overlap caps in the top cell)
  2. power-net normalization, top section only: magic names the merged
     power grids '<inst>/VPB|VPWR' and 'VSUBS'; rename to VDD/VSS so the
     top-level power nets match the schematic deck (internal subckt names
     stay verbatim - netgen maps ports by name, internals are local)
  3. drop CTS dummy-load instances from the top subcircuit: their outputs
     drive isolated nets (the net appears on exactly one instance pin and
     is not a top-level port). The schematic deck excludes the same
     instances (unconnected OUTPUT pins, per LEF direction)
   4. W/L normalization: Magic can emit w/l in 5nm internal units with
     '.option scale=5m' (w=84 = 420nm); the PDK spice masters use the 'u'
     suffix (w=420000u = 0.42um). Both decks are converted to plain um
     values and the .option line is dropped, so the numbers agree
     regardless of how netgen interprets scale/suffix. The parasitic
     geometry parameters ad/pd/as/ps are dropped (LVS compares topology;
      the schematic deck has none). Antenna-diode perim and area are
      converted to the native numeric units of the SKY130 HD SPICE master.

Note: magic's GDS import treats pure-metal fillers (fill_*) and tap cells
(tapvpwrvgnd_1) as non-electrical - their instances are absent from the
extracted deck; the schematic deck drops the same cells (empty PDK master
bodies, no devices).

Usage:
  python3 lvs_layout.py <extracted.spice> <deckB.sp> <top>
"""
import re
import sys
from collections import Counter

POWER = {
    "VPWR": "VDD", "VPB": "VDD", "VDD": "VDD",
    "VGND": "VSS", "VNB": "VSS", "VSS": "VSS", "VSUBS": "VSS",
}


def power_key(name):
    n = name.lstrip("*").strip()
    if "/" in n:
        n = n.rsplit("/", 1)[1]
    return POWER.get(n)


def map_name(name):
    pw = power_key(name)
    return pw if pw else name  # keep original spelling otherwise


SUFFIX = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3}


def fmt_um(v):
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return s or "0"


def norm_magic_x(line, scale):
    """Normalize Magic geometry using the extraction deck's declared scale."""
    tokens = line.split()
    model = tokens[1 + len(instance_nets(line))]
    diode = model.startswith("sky130_fd_pr__diode_")
    out = []
    for t in tokens:
        m = re.fullmatch(r"(w|l|area|perim)=([0-9.eE+-]+)([fpnumk]?)", t)
        if m and m[1] in {"w", "l"}:
            v = float(m[2]) * SUFFIX.get(m[3], 1.0) * scale
            out.append(f"{m[1]}={fmt_um(v)}")
        elif m and diode:
            # The HD diode masters use bare picometres / square picometres.
            base = scale * 1e6
            factor = base ** 2 if m[1] == "area" else base
            v = float(m[2]) * SUFFIX.get(m[3], 1.0) * factor
            out.append(f"{m[1]}={v:.12g}")
        elif t.startswith(("ad=", "pd=", "as=", "ps=")):
            continue
        else:
            out.append(t)
    return " ".join(out)


def is_device_line(line):
    tok = line.split()
    if not tok:
        return False
    # bare parasitic/device lines: C1 R2 M3 L4 D5 (+params)
    return (len(tok) >= 2 and tok[0][0] in "CRLMD"
            and tok[0][1:].isdigit())


def instance_nets(line):
    """Net tokens of an X instance line (skips class name + params)."""
    tok = line.split()
    nparams = sum(1 for t in tok if "=" in t)
    netn = len(tok) - 2 - nparams
    return tok[1:1 + netn]


def main():
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    src, dst, top = sys.argv[1], sys.argv[2], sys.argv[3]

    # ---- join '+' continuation lines into logical lines ----
    raw = open(src).read().splitlines()
    lines = []
    for ln in raw:
        if ln.startswith("+") and lines:
            lines[-1] = lines[-1] + " " + ln[1:]
        else:
            lines.append(ln)

    # In Magic's HSPICE output this scale is micrometres per database unit.
    scale_re = re.compile(r"^\s*\.option\s+scale\s*=\s*([0-9.eE+-]+)([fpnumk]?)\s*$",
                          re.IGNORECASE | re.MULTILINE)
    scale_match = scale_re.search("\n".join(lines))
    if scale_match is None:
        sys.exit(f"No supported Magic .option scale found in {src}")
    scale = float(scale_match[1]) * SUFFIX.get(scale_match[2].lower(), 1.0)
    if not scale > 0:
        sys.exit(f"Invalid Magic .option scale in {src}")

    # ---- locate the top subcircuit section ----
    start = None
    for k, ln in enumerate(lines):
        tok = ln.split()
        if tok and tok[0].upper() == ".SUBCKT" and len(tok) > 1 and tok[1] == top:
            start = k
            break
    if start is None:
        sys.exit(f"top subckt {top} not found in {src}")
    end = start + 1
    while end < len(lines):
        tok = lines[end].split()
        if tok and tok[0].upper() == ".ENDS":
            break
        end += 1

    ports = lines[start].split()[2:]

    inst_lines = [ln for ln in lines[start + 1:end]
                  if ln.split() and ln.split()[0].startswith("X")]

    # Renaming must never short distinct physical nets together. An open
    # supply rail can be exported under a cell-local VPWR/VGND name.
    supply_names = {"VDD": set(), "VSS": set()}
    for net in ports + [net for ln in inst_lines for net in instance_nets(ln)]:
        supply = power_key(net)
        if supply:
            supply_names[supply].add(net)
    for supply, names in supply_names.items():
        if len(names) > 1:
            sys.exit(f"Distinct extracted nets would map to {supply}: {sorted(names)}")

    # ---- CTS dummy detection: isolated non-power output nets ----
    cnt = Counter()
    for ln in inst_lines:
        for net in instance_nets(ln):
            if not power_key(net):
                cnt[net] += 1

    def dummy(line):
        for net in instance_nets(line):
            if not power_key(net) and cnt[net] == 1 and net not in ports:
                return True
        return False

    removed = [ln.split()[0] for ln in inst_lines if dummy(ln)]

    # ---- emit ----
    out = []
    removed_set = set(removed)
    in_top = False
    for ln in lines:
        if is_device_line(ln):
            continue  # parasitics (top section); none expected in bodies
        tok = ln.split()
        if tok and tok[0].upper().startswith(".OPTION"):
            continue  # scale=5m superseded by explicit um conversion
        if tok and tok[0].upper() == ".SUBCKT":
            in_top = (len(tok) > 1 and tok[1] == top)
            if in_top:
                newports = [map_name(p) for p in tok[2:]]
                if len(set(newports)) != len(newports):
                    sys.exit(f"Ambiguous supply ports after normalization: {tok[2:]}")
                out.append(f".subckt {tok[1]} " + " ".join(newports))
                if len(out[-1]) > 96:
                    parts = out.pop().split()
                    out.append(parts[0] + " " + parts[1] + " " + parts[2])
                    for p in parts[3:]:
                        out.append("+ " + p)
            else:
                out.append(ln)
            continue
        if tok and tok[0].upper() == ".ENDS":
            in_top = False
            out.append(ln)
            continue
        if tok and tok[0].startswith("X"):
            if in_top and tok[0] in removed_set:
                continue
            ntok = norm_magic_x(ln, scale).split()
            nnets = len(instance_nets(ln))
            if in_top:
                ntok[1:1 + nnets] = [map_name(n) for n in ntok[1:1 + nnets]]
            out.append(" ".join(ntok))
            continue
        out.append(ln)

    with open(dst, "w") as f:
        f.write("\n".join(out) + "\n")
    print(f"wrote {dst}: top ports={len(ports)}, "
          f"instances={len(inst_lines) - len(removed)}")
    if removed:
        print(f"excluded CTS dummy instances (isolated output nets): {removed}")


if __name__ == "__main__":
    main()
