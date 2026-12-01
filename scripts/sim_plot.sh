#!/usr/bin/env bash
# Generate docs/layout_sim.png - a post-layout waveform plot of the internal divider clock and the
# /2 /4 /8 taps (uo_out[0..2], each loaded with 0.5 pF). Same extraction and testbench as `make sim`.
#
# Requires: PDK_ROOT pointing at a gf180mcuD install, and `magic` + `ngspice` on PATH.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RC="$PDK_ROOT/gf180mcuD/libs.tech/magic/gf180mcuD.magicrc"
OUT="$(mktemp -d)"

(cd "$OUT" && magic -dnull -noconsole -rcfile "$RC" "$ROOT/scripts/extract_sim.tcl" \
    "$ROOT/gds/tt_um_oscillating_bones.gds" "$OUT/macro.spice" tt_um_oscillating_bones >/dev/null)

python3 "$ROOT/scripts/sim_post.py" "$OUT/macro.spice" "$OUT" --tstop-ns 220 --step-ps 5
python3 "$ROOT/scripts/plot_wave.py" "$OUT/wave.txt" "$ROOT/docs/layout_sim.png"
