#!/usr/bin/env python3
"""Build the LVS *layout* deck (deck B) from Magic ext2spice output.

Magic SPICE3 already emits MOS dimensions in micrometres and HD diode
properties in picometres / square picometres. Legacy scaled Magic decks
are converted explicitly. No physical nodes, pins, or devices are removed.

Note: magic's GDS import treats pure-metal fillers (fill_*) and tap cells
(tapvpwrvgnd_1) as non-electrical - their instances are absent from the
extracted deck; the schematic deck drops the same cells (empty PDK master
bodies, no devices).

Usage:
  python3 lvs_layout.py <extracted.spice> <deckB.sp> <top>
"""
import re
import sys


SUFFIX = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3}


def fmt_um(v):
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return s or "0"


def norm_magic_x(line, scale):
    """Normalize Magic geometry using the extraction deck's declared scale."""
    tokens = line.split()
    model = tokens[1 + len(instance_nets(line))]
    diode = model.startswith("sky130_fd_pr__diode_")
    mos = model.startswith("sky130_fd_pr__") and "fet" in model
    out = []
    for t in tokens:
        m = re.fullmatch(r"(w|l|area|perim)=([0-9.eE+-]+)([fpnumk]?)", t)
        if m and m[1] in {"w", "l"}:
            v = float(m[2]) * SUFFIX.get(m[3], 1.0) * scale
            out.append(f"{m[1]}={fmt_um(v)}")
        elif m and diode and scale != 1.0:
            # The HD diode masters use bare picometres / square picometres.
            base = scale * 1e6
            factor = base ** 2 if m[1] == "area" else base
            v = float(m[2]) * SUFFIX.get(m[3], 1.0) * factor
            out.append(f"{m[1]}={v:.12g}")
        elif mos and t.startswith(("ad=", "pd=", "as=", "ps=")):
            continue
        else:
            out.append(t)
    return " ".join(out)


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
        if ln.lstrip().startswith("+") and lines:
            lines[-1] = lines[-1] + " " + ln.lstrip()[1:]
        else:
            lines.append(ln)

    # In Magic's HSPICE output this scale is micrometres per database unit.
    scale_re = re.compile(r"^\s*\.option\s+scale\s*=\s*([0-9.eE+-]+)([fpnumk]?)\s*$",
                          re.IGNORECASE | re.MULTILINE)
    scale_match = scale_re.search("\n".join(lines))
    if scale_match:
        scale = float(scale_match[1]) * SUFFIX.get(scale_match[2].lower(), 1.0)
    elif raw and raw[0].startswith("* SPICE3 file created from "):
        scale = 1.0
    else:
        sys.exit(f"Expected Magic SPICE3 or a supported Magic .option scale in {src}")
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

    # ---- emit ----
    out = []
    for ln in lines:
        tok = ln.split()
        if scale_re.fullmatch(ln):
            continue  # scale=5m superseded by explicit um conversion
        if tok and tok[0].startswith("X"):
            ln = norm_magic_x(ln, scale)
        out.append(ln)

    with open(dst, "w") as f:
        f.write("\n".join(out) + "\n")
    print(f"wrote {dst}: top ports={len(ports)}, instances={len(inst_lines)}")


if __name__ == "__main__":
    main()
