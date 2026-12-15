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
  4. W/L normalization: magic emits w/l in 5nm internal units with
     '.option scale=5m' (w=84 = 420nm); the PDK spice masters use the 'u'
     suffix (w=420000u = 0.42um). Both decks are converted to plain um
     values and the .option line is dropped, so the numbers agree
     regardless of how netgen interprets scale/suffix. The parasitic
     geometry parameters ad/pd/as/ps are dropped (LVS compares topology;
     the schematic deck has none).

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


# magic's .option scale (w/l values are in 5nm internal units)
SCALE = 5e-3  # um per internal unit
SUFFIX = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3}


def fmt_um(v):
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return s or "0"


def norm_magic_x(line):
    """w/l -> plain um (via 5m scale); drop ad/pd/as/ps params."""
    out = []
    for t in line.split():
        m = re.match(r"^(w|l)=([0-9.eE+-]+)([a-zA-Z]?)$", t)
        if m:
            v = float(m.group(2)) * SUFFIX.get(m.group(3), 1.0) * SCALE
            out.append(f"{m.group(1)}={fmt_um(v)}")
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
            ntok = norm_magic_x(ln).split()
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
    else:
        print("WARNING: no CTS dummy instances detected - check!")


if __name__ == "__main__":
    main()
