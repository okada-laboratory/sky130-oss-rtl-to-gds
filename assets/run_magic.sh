#!/usr/bin/env bash
# Usage: run_magic.sh <final.gds> <top> <bounds-file> <new-extraction-dir>
set -euo pipefail

if [[ $# != 4 ]]; then
  echo "Usage: $0 <final.gds> <top> <bounds-file> <new-extraction-dir>" >&2
  exit 2
fi
assets=$(cd -- "$(dirname -- "$0")" && pwd -P)
gds=$(cd -- "$(dirname -- "$1")" && pwd -P)/$(basename -- "$1")
top=$2
bounds=$(cat -- "$3")
pdk=${SKY130A_PDK:-${PDK_ROOT:?Set SKY130A_PDK or PDK_ROOT}/sky130A}
pdk=$(cd -- "$pdk" && pwd -P)
magicrc="$pdk/libs.tech/magic/sky130A.magicrc"
test -r "$gds"
test -r "$magicrc"

mkdir -- "$4"
cd -- "$4"
# Some open_pdks startup scripts use PDK_ROOT/sky130A even with -rcfile.
# Provide that directory name locally when the physical install was renamed.
if [[ ${pdk##*/} == sky130A ]]; then
  export PDK_ROOT=${pdk%/*}
else
  ln -s -- "$pdk" sky130A
  export PDK_ROOT=$PWD
fi

if ! MGDS="$gds" MTOP="$top" MBOX="$bounds" DISPLAY= \
  "${MAGIC:-magic}" -dnull -nowindow -noconsole -rcfile "$magicrc" \
  "$assets/magic_extract.tcl" > magic.log 2>&1 ||
   ! grep -qx 'MAGIC_EXTRACT_DONE' magic.log ||
   ! grep -qx 'MAGIC_DRC_COUNT_LIST 0' magic.log ||
   [[ ! -s $top.spice ]]; then
  echo "Magic extraction or DRC failed; inspect $PWD/magic.log" >&2
  exit 1
fi
grep -E '^MAGIC_(DRC_COUNT_LIST|EXTRACT_DONE)' magic.log
