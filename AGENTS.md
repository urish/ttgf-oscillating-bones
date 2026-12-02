# AGENTS.md

Operational guide for working on **Oscillating Bones** — a gf180mcuD analog Tiny Tapeout project.
For *why* the layout is the way it is (device recipe, gotchas, design rationale), see
[`DESIGN.md`](DESIGN.md).

## What this is

A hand-drawn **custom-GDS** analog macro: a 21-stage SkullFET ring oscillator (~120 MHz) driving
a SkullFET clock buffer; the clock drives a second SkullFET onto `ua[0]` (`osc_out`) and an 8-bit
std-cell ripple divider whose stages drive `uo_out[0..7]` (= /2 .. /256, LSB-first) through
`buf_2` cells. The real circuit is the **committed GDS**, assembled by Python; `src/project.v` is
only the black-box pin interface.

## Build & verify

```
make all          # assemble gds/ + lef/ from gds/ring_gf180.gds (the committed artwork)
make drc_klayout  # AUTHORITATIVE KLayout FEOL/BEOL/conn sign-off DRC — 0 real violations
make drc          # magic DRC (weaker quick check: no off-grid / exact-cut / slot checks)
make sim          # post-layout ngspice, loads on uo_out and ua[0] (CORNER, TEMP, VDD)
make plot         # regenerate docs/layout_sim.png (waveforms)
make lvs          # netgen LVS incl. transistor W/L and the tie-offs; fails on any mismatch
```

The authoritative gate (also run in CI) is the Tiny Tapeout precheck:
`tt-support-tools/precheck/precheck.py` structural checks (boundary / layer / power-pin / analog-pin
/ pin) + the KLayout DRC decks. **After any layout change, re-run `make drc_klayout` (0 real
violations — only the 7 die-level density rules may remain), `make sim`, and the precheck**, and
confirm nothing floats (see rules below). (`make drc` / magic DRC is a useful quick local check but
is weaker — it does not verify the 5 nm grid, exact cut sizes, or metal slotting, which is exactly
the class of bug that hid behind a clean magic DRC once already.)

## Toolchain (this environment)

- **No system `magic` / `netgen` / `klayout` binary.** All three run via `nix-portable` wrappers at
  `~/bin/magic` / `~/bin/netgen` / `~/bin/klayout` (realized from the fossi cache). `~/bin/klayout`
  is the real KLayout binary, so `make drc_klayout` runs the full KLayout-DSL FEOL/BEOL/conn sign-off
  deck locally (the `pya` python module is also importable for scripting).
- **PDK**: gf180mcuD installed via ciel — set `PDK_ROOT` to the ciel `.../versions/<hash>` dir and
  `PDK=gf180mcuD` (the magicrc, ngspice models and DRC decks live under there).
- Also available: `gdstk`, `ngspice`, `numpy`, `matplotlib`, `librelane`.

## Repo map / build flow

- `gds/ring_gf180.gds`: **the committed source artwork** (the remapped gf180 skull ring); the build
  starts here. The IHP source was removed post-migration; `make remap IHP_SRC=<ihp.gds>` regenerates
  it via `scripts/remap_to_gf180.py`.
- `gds/skull_buffer.gds`: the committed single-skull buffer cell (one remapped inverter),
  grid/cut-sanitized via `scripts/sanitize_gf180.py`. It stays **centred at origin** — the macro's
  `BUF_*` pin offsets in `build_gf180_macro.py` depend on that frame, so don't re-centre it.
- `scripts/build_gf180_macro.py`: assembles the macro: DEF frame + Metal4 pins + left-edge power
  stripes + placed ring + `add_buffers` (`ua[0]` + clock buffers) + `add_divider` (8-bit divider); emits the LEF.
- `scripts/build_divider.py`: the std-cell divider row (`dffrnq_1` + `inv_2` toggle + `buf_2`
  output per stage, with `filltie`/`endcap` for the well taps).
- helpers: `scripts/{remap_to_gf180,sanitize_gf180,render_layout,plot_wave,gen_lvs_source}.py`,
  `scripts/{sim_ring,sim_plot,run_lvs}.sh`, `scripts/extract_{sim,lvs}.tcl`.

## Rules you must not break

- **Never force-tie power/wells in simulation.** `scripts/sim_ring.sh` ties only the global
  substrate; std-cell rails and device wells are used **as extracted**, so a missing power route
  breaks the sim instead of being masked. (A force-tie once hid a disconnected divider VDD rail and
  floating n-wells.) After a layout change, the raw extraction must contain **no** `.VDD/.VSS/.VNW/
  .VPW` or floating `w_*` well nets.
- **No node that drives a pin may be part of the oscillator or the counter.** The ttgf0p3 version
  clocked the divider from the node that drove `ua[0]`; the pad load collapsed it and the divider
  never ran on silicon (DESIGN.md). `ua[0]` has its own buffer and the `uo_out` pins are driven only
  by `buf_2` outputs; keep loads on every `uo_out` and on `ua[0]` in simulation.
- **Routing discipline** (`add_divider`, `add_buffers`): Metal3 = horizontal tracks (unique y per
  net), Metal4 = vertical risers (unique x). Different-net M3×M4 crossings can't short — keep it so.
  The divider is horizontally mirrored so the ÷2..÷256 stages line up with the pin order: the eight
  output taps fan straight down without crossing, and the clock rises up the free **right** edge from
  the clock buffer's output (no left-edge detour, no Metal3 dip).
- **Implant polarity follows the original p-select (pSD), not Nwell membership** (`regen_implants`
  in `remap_to_gf180.py`): keying off Nwell buries the n+ n-well taps and floats the pfet bodies.
- **Both power stripes sit on the LEFT edge** (VGND leftmost, VDPWR just inside), spanning ~97 % of
  die height (analog power pins must span > 90 %).
- `gds/ring_gf180.gds` and `gds/skull_buffer.gds` are **committed build inputs** — `make clean` must
  not delete them.
- Keep the pin tables in `docs/info.md`, `info.yaml` and `src/project.v` in sync: `ua[0]=osc_out`;
  `uo_out[0..7] = osc_div_2 .. osc_div_256` (LSB-first).
