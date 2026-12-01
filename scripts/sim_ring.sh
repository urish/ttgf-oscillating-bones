#!/usr/bin/env bash
# Post-layout simulation of the SkullFET ring oscillator + 8-bit /2../256 divider.
#   - extracts gds/tt_um_oscillating_bones.gds with magic (device-level netlist)
#   - runs scripts/sim_post.py: loads on every uo_out pin and on ua[0], gf180mcuD models
#   - reports the ring, the internal divider clock, uo_out[0..7] = /2 .. /256 and ua[0]
#
# Env: CORNER (typical), TEMP (27 C), VDD (3.3 V), TSTOP_NS (4500; /256 needs ~4.5 us),
#      UO_LOAD (0.5p per uo_out pin),
#      UA_LOAD (10p on ua[0], if the layout has it).
# Requires: PDK_ROOT pointing at a gf180mcuD install, and `magic` + `ngspice` on PATH.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RC="$PDK_ROOT/gf180mcuD/libs.tech/magic/gf180mcuD.magicrc"
OUT="$(mktemp -d)"

# magic writes <top>.ext into the cwd: run it in the temp dir so parallel runs can't collide
(cd "$OUT" && magic -dnull -noconsole -rcfile "$RC" "$ROOT/scripts/extract_sim.tcl" \
    "$ROOT/gds/tt_um_oscillating_bones.gds" "$OUT/macro.spice" tt_um_oscillating_bones >/dev/null)

python3 "$ROOT/scripts/sim_post.py" "$OUT/macro.spice" "$OUT" \
    --corner "${CORNER:-typical}" --temp "${TEMP:-27}" --vdd "${VDD:-3.3}" \
    --tstop-ns "${TSTOP_NS:-4500}" --uo-load "${UO_LOAD:-0.5p}" --ua-load "${UA_LOAD:-10p}"
