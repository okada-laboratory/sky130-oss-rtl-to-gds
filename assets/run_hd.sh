#!/usr/bin/env bash
# Reference flow for a single-supply SKY130A HD block with signal-only GLS.
set -euo pipefail

fail() { printf '%s\n' "$*" >&2; exit 1; }
usage='Usage: TOP=... TB_TOP=... SDC=... CORNER=... ABC_DELAY_PS=... run_hd.sh RTL... -- TB...'
if [[ ${1:-} == --help ]]; then printf '%s\n' "$usage"; exit; fi
rtl=()
while (($#)) && [[ $1 != -- ]]; do rtl+=("$1"); shift; done
if ((!${#rtl[@]} || $# < 2)); then fail "$usage"; fi
shift
tb=("$@")
export TOP="${TOP:?Set TOP}" SDC="${SDC:?Set SDC}"
: "${TB_TOP:?Set TB_TOP}" "${CORNER:?Set CORNER}" "${ABC_DELAY_PS:?Set ABC_DELAY_PS}"
[[ $TOP =~ ^[a-zA-Z_][a-zA-Z_0-9]*$ ]] || fail 'TOP must be a simple Verilog identifier'
[[ $ABC_DELAY_PS =~ ^[1-9][0-9]*$ ]] || fail 'ABC_DELAY_PS must be a positive integer'
export KLAYOUT="${KLAYOUT:-klayout}"
pdk=${SKY130A_PDK:-${PDK_ROOT:?Set SKY130A_PDK or PDK_ROOT}/sky130A}
SKY130A_PDK=$(cd -- "$pdk" && pwd -P)
export SKY130A_PDK
assets=$(cd -- "$(dirname -- "$0")" && pwd -P)
hd="$SKY130A_PDK/libs.ref/sky130_fd_sc_hd"
source_lib="$hd/lib/sky130_fd_sc_hd__$CORNER.lib"
[[ -r $source_lib ]] || source_lib+=.gz
models=("$hd/verilog/primitives.v" "$hd/verilog/sky130_fd_sc_hd.v")
setup="$SKY130A_PDK/libs.tech/netgen/sky130A_setup.tcl"
for tool in "${PYTHON:-python3}" "${YOSYS:-yosys}" iverilog vvp openroad "$KLAYOUT" "${MAGIC:-magic}" "${NETGEN:-netgen}"; do
    command -v "$tool" >/dev/null || fail "Tool not found: $tool"
done
for input in "$source_lib" "$SDC" "${rtl[@]}" "${tb[@]}" "${models[@]}" "$setup"; do
    [[ -f $input && -r $input ]] || fail "Cannot read $input"
done
run=$(mktemp -d "$PWD/sky130-run.XXXXXXXX")
mkdir "$run/lvs"
printf 'Run directory: %s\n' "$run"

run_logged() {
    local log=$1
    shift
    "$@" >"$log" 2>&1 || {
        tail -n 40 "$log" >&2
        fail "Failed: $1 (full log: $log)"
    }
}

simulate() {
    local stage=$1
    shift
    run_logged "$run/$stage.compile.log" iverilog -g2012 -s "$TB_TOP" \
        -o "$run/$stage.vvp" "$@" "${tb[@]}"
    run_logged "$run/$stage.log" vvp "$run/$stage.vvp"
}

simulate rtl "${rtl[@]}"
export LIBERTY="$run/mapping.lib" NETLIST="$run/mapped.v"
run_logged "$run/liberty.log" "${PYTHON:-python3}" "$assets/filter_liberty.py" "$source_lib" "$LIBERTY"
{
    printf 'read_verilog -sv'
    printf ' "%s"' "${rtl[@]}"
    printf '\n'
    cat <<EOF
synth -top $TOP -flatten -noabc
dffunmap
dfflibmap -liberty "$LIBERTY"
abc -liberty "$LIBERTY" -D $ABC_DELAY_PS
hilomap -singleton -hicell sky130_fd_sc_hd__conb_1 HI -locell sky130_fd_sc_hd__conb_1 LO
read_liberty -lib "$LIBERTY"
hierarchy -check -top $TOP
check -assert
write_verilog -noattr "$NETLIST"
EOF
} >"$run/synth.ys"
run_logged "$run/synth.log" "${YOSYS:-yosys}" -s "$run/synth.ys"
if grep -E '^[[:space:]]+sky130_fd_sc_hd__[^[:space:]]*(lpflow|probe)' "$NETLIST"; then
    fail 'Excluded cell in mapped netlist'
fi
simulate mapped "${models[@]}" "$NETLIST"

export OUT_DIR="$run/pnr"
run_logged "$run/openroad.log" openroad -no_init -exit "$assets/openroad_hd.tcl"
if ! grep -qx 'FLOW DONE' "$run/openroad.log" || [[ ! -s $OUT_DIR/routed.def || ! -s $OUT_DIR/routed.v ]]; then
    tail -n 40 "$run/openroad.log" >&2
    fail "Incomplete P&R: $run/openroad.log"
fi
router_drc="$OUT_DIR/router_drc.rpt"
[[ -f $router_drc && ! -s $router_drc ]] || fail "Missing or nonempty router DRC report: $router_drc"

GDS="$run/$TOP.gds"
simulate routed "${models[@]}" "$OUT_DIR/routed.v"
run_logged "$run/streamout.log" "$KLAYOUT" -b -r "$assets/streamout.py" \
    -rd "input=$OUT_DIR/routed.def" -rd "output=$GDS" -rd "top=$TOP"
[[ -s $GDS ]] || fail "Missing GDS: $GDS"
run_logged "$run/klayout-drc.log" bash "$assets/run_drc.sh" "$GDS" "$run/klayout.drc"
run_logged "$run/bounds.log" "$KLAYOUT" -b -r "$assets/streamout.py" \
    -rd "input=$GDS" -rd "top=$TOP" -rd "bounds_file=$run/magic.bounds"
run_logged "$run/magic.log" bash "$assets/run_magic.sh" \
    "$GDS" "$TOP" "$run/magic.bounds" "$run/magic"
run_logged "$run/lvs-schematic.log" "${PYTHON:-python3}" "$assets/lvs_schematic.py" \
    "$OUT_DIR/routed_pg.v" "$run/lvs/deckA.sp" "$TOP"
run_logged "$run/lvs-layout.log" "${PYTHON:-python3}" "$assets/lvs_layout.py" \
    "$run/magic/$TOP.spice" "$run/lvs/deckB.sp" "$TOP"
(
    cd "$run/lvs"
    run_logged "$run/netgen.log" env DISPLAY= "${PYTHON:-python3}" "$assets/run_lvs.py" \
        deckA.sp deckB.sp "$setup" comp.out "$TOP"
)
printf 'GDS: %s\nReview LVS pin/property results and STA reports in %s\n' "$GDS" "$run"
