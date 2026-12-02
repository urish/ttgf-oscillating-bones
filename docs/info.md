<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

A stylish ring oscillator built from **SkullFET** transistors — MOSFETs hand-drawn in the shape
of skulls. A chain of 21 SkullFET inverters forms a ring oscillator that generates a ~120 MHz
square wave. One more SkullFET buffers it onto an internal clock that drives an **8-bit ripple
divider** (/2 through /256 on `uo_out[0..7]`, each through its own output buffer) and a further
SkullFET that drives the analog pin `ua[0]`.

This is the **gf180mcu** (GlobalFoundries 180nm) port of the design, migrated from the original
IHP sg13g2 version. The SkullFETs are **3.3V devices** running directly on the 3.3V core supply
(VDPWR). The skull artwork is preserved verbatim from the original; only the layer stack, device
implants and feature sizes were retargeted to gf180mcuD.

On the ttgf0p3 chip, the divider was clocked from the same node that drove `ua[0]`, and the pad
load stopped it. In this version `ua[0]` has its own buffer, so whatever is connected to `ua[0]`
cannot affect the divider.

![Layout](layout.png)

| Pin       | Signal                    | Post-layout frequency |
| --------- | ------------------------- | --------------------- |
| ua[0]     | osc_out (inverted clock)  | ~120 MHz              |
| uo_out[0] | osc_div_2                 | ~60 MHz               |
| uo_out[1] | osc_div_4                 | ~30 MHz               |
| uo_out[2] | osc_div_8                 | ~15 MHz               |
| uo_out[3] | osc_div_16                | ~7.5 MHz              |
| uo_out[4] | osc_div_32                | ~3.75 MHz             |
| uo_out[5] | osc_div_64                | ~1.9 MHz              |
| uo_out[6] | osc_div_128               | ~0.94 MHz             |
| uo_out[7] | osc_div_256               | ~0.47 MHz             |

(`uo_out[0]` is the LSB / ÷2, `uo_out[7]` the MSB / ÷256.) All unused outputs — `uio_out[7:0]` and
the output-enables `uio_oe[7:0]` — are tied low in the macro, so the bidirectional pads stay in
input mode.

The ring frequency depends on process, temperature and supply: post-layout simulation gives
~120 MHz typical, from 73 MHz (slow corner, 125 °C, 3.0 V) to 181 MHz (fast corner, -40 °C,
3.6 V); the ttgf0p3 chip measured 127 MHz.
Multiply a tap's frequency by its divisor to get the ring frequency.

`ua[0]` is driven by a single SkullFET, which cannot drive the pad and a probe at full swing:
expect a small ripple (~0.3 V in simulation into 10 pF, ~0.1 V measured on ttgf0p3) at the ring
frequency.

## Simulation results

The internal divider clock and the first three divider taps, from the post-layout netlist with
0.5 pF on every output and 10 pF on `ua[0]` (`make plot`):

![Simulation results](layout_sim.png)

## Reset

`rst_n` (active-low) resets **only the divider** — it asynchronously clears all eight flip-flops,
so while `rst_n` is held low the divided taps `uo_out[0..7]` sit at 0. The ring oscillator has no
reset and free-runs whenever the design is powered, so `ua[0]` keeps oscillating even during
reset. Release `rst_n` (high) and the divider starts counting from a known phase. `clk` and `ena`
are not used: the ring clocks the divider.

## How to test

Release `rst_n`, then connect an oscilloscope or logic analyzer to a low divider tap such as
**`uo_out[3]` (÷16, ~7.5 MHz)** or **`uo_out[7]` (÷256, ~0.47 MHz)**. The fastest taps
(`uo_out[0..1]`) exceed typical GPIO bandwidth and will look distorted. To see the raw
oscillation, probe `ua[0]` with a high-bandwidth scope, AC-coupled: the signal is small.

## External hardware

None, just an oscilloscope or logic analyzer.
