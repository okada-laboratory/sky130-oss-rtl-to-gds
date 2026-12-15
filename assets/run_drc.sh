#!/usr/bin/env bash
# Run the UNMODIFIED SKY130A KLayout DRC deck (BEOL + offgrid, no FEOL, no
# floating-metal waivers) on a GDS.
#
# Usage: run_drc.sh <in.gds> <abs-report.drc>
#   The report path MUST be absolute or the deck dies writing it.
# Env:   PDK_ROOT (default /usr/local/share/pdk; expects $PDK_ROOT/sky130A)
#        KLAYOUT  (default: klayout)
set -euo pipefail

GDS=$1
RPT=$2
PDK="${PDK_ROOT:-/usr/local/share/pdk}/sky130A"
KLAYOUT="${KLAYOUT:-klayout}"
DECK="$PDK/libs.tech/klayout/drc/sky130A_mr.drc"

case "$RPT" in
  /*) ;;
  *) echo "report path must be absolute: $RPT" >&2; exit 2;;
esac
[ -d "$(dirname "$RPT")" ] || mkdir -p "$(dirname "$RPT")"

"$KLAYOUT" -b \
  -rd "input=$GDS" \
  -rd "report=$RPT" \
  -rd feol=false \
  -rd beol=true \
  -rd offgrid=true \
  -rd floating_met=false \
  -r "$DECK"

# A clean report has no category lines, so a no-match grep is expected.
if [ ! -s "$RPT" ]; then
  echo "KLayout did not write a report: $RPT" >&2
  exit 1
fi
total=$(grep -c '<item>' "$RPT" || true)
echo "KLayout DRC total markers: $total (report: $RPT)"
if [ "$total" -gt 0 ]; then
  grep -oE "<category>'[^']*'" "$RPT" | sort | uniq -c | sed 's/^/  /'
fi
