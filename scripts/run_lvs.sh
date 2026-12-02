#!/usr/bin/env bash
# Netgen LVS: extract the hardened layout and compare it against the intended structural
# source netlist (scripts/gen_lvs_source.py).
#
# Passes when the netlists match uniquely with no property (W/L) errors.
# Requires: PDK_ROOT pointing at gf180mcuD, and `magic` + `netgen` on PATH.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PDK=gf180mcuD
RC="$PDK_ROOT/$PDK/libs.tech/magic/$PDK.magicrc"
SETUP="$PDK_ROOT/$PDK/libs.tech/netgen/${PDK}_setup.tcl"
OUT="$(mktemp -d)"

# netgen compares W/L only on primitive transistors, but magic and the PDK std-cell netlist write
# them as X calls to the *fet_03v3/*fet_05v0 models, which netgen treats as black boxes. Rewrite
# those calls as M devices on both sides.
to_mosfets() { sed -E 's/^X([^ ]+( [^ ]+){4} [np]fet_0(3v3|5v0)( |$))/M\1/'; }

# 1) layout netlist (device-level, no parasitics)
(cd "$OUT" && magic -dnull -noconsole -rcfile "$RC" "$ROOT/scripts/extract_lvs.tcl" \
    "$ROOT/gds/tt_um_oscillating_bones.gds" "$OUT/extracted.spice" tt_um_oscillating_bones >/dev/null)
to_mosfets < "$OUT/extracted.spice" > "$OUT/layout.spice"

# 2) source (schematic) netlist
# the PDK std-cell subckts are included so netgen compares them pin-by-name instead of as black boxes
to_mosfets < "$PDK_ROOT/$PDK/libs.ref/gf180mcu_fd_sc_mcu7t5v0/spice/gf180mcu_fd_sc_mcu7t5v0.spice" \
    > "$OUT/stdcells.spice"
python3 "$ROOT/scripts/gen_lvs_source.py" "$OUT/src.spice"
{ echo ".include $OUT/stdcells.spice"; cat "$OUT/src.spice"; } > "$OUT/source.spice"

# 3) compare with netgen
netgen -batch lvs \
    "$OUT/layout.spice tt_um_oscillating_bones" \
    "$OUT/source.spice tt_um_oscillating_bones" \
    "$SETUP" "$ROOT/lvs.report"

echo "LVS report: $ROOT/lvs.report"
# netgen's final line ignores W/L mismatches, so fail on property errors too
if grep -q "^Final result: Circuits match uniquely" "$ROOT/lvs.report" \
    && ! grep -q "Property errors were found" "$ROOT/lvs.report"; then
    echo "LVS passed"
else
    echo "LVS FAILED"; exit 1
fi
