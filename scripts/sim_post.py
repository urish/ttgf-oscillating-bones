#!/usr/bin/env python3
"""
Post-layout transient of an extracted tt_um_oscillating_bones netlist (from scripts/extract_sim.tcl).

Supplies only VDPWR / VGND and the substrate bias: std-cell rails and device wells are used
as extracted, so a missing power route breaks the sim instead of being masked. Every uo_out pin
carries a load capacitor (default 0.5 pF, standing in for the route to the TT mux), and ua[0] a
pad-like load (default 10 pF) when the layout has one: an unloaded ua[0] is what hid the ttgf0p3
failure (see DESIGN.md).

Probes, in this order (ngspice wrdata: time/value column pairs):
  ring_0.OSC (ring tap), the net that clocks the divider, uo_out[0..7], ua[0] (if present).
Prints min/max and the frequency of each (VDD/2 crossings; mid-swing crossings for ua[0]).

Usage: sim_post.py <extracted.spice> <workdir> [--corner typical|ss|ff|fs|sf] [--temp 27]
                   [--vdd 3.3] [--tstop-ns 4500]
                   [--step-ps 20] [--uo-load 0.5p] [--ua-load 10p]
Requires PDK_ROOT (gf180mcuD) and ngspice on PATH.
"""
import argparse
import os
import re
import subprocess
import sys
from collections import Counter

import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("netlist")
ap.add_argument("workdir")
ap.add_argument("--corner", default="typical", choices=["typical", "ss", "ff", "fs", "sf"])
ap.add_argument("--temp", type=float, default=27, help="junction temperature, degrees C")
ap.add_argument("--vdd", type=float, default=3.3, help="VDPWR supply, V")
ap.add_argument("--tstop-ns", type=float, default=4500)
ap.add_argument("--step-ps", type=float, default=20)
ap.add_argument("--uo-load", default="0.5p", help="capacitance on each uo_out pin")
ap.add_argument("--ua-load", default="10p", help="capacitance on ua[0] (the analog pad)")
a = ap.parse_args()

os.makedirs(a.workdir, exist_ok=True)
NG = os.environ["PDK_ROOT"] + "/gf180mcuD/libs.tech/ngspice"


def san(n):
    """Net name -> ngspice-safe identifier."""
    n = re.sub(r"\[(\d+)\]", r"_\1", n.replace("#", ""))
    return n.replace("/", "_").replace(".", "_")


# flatten the subckt; sanitise only the net positions (X: d g s b, C: n1 n2)
lines = []
for line in open(a.netlist):
    if line.startswith((".subckt", ".ends")):
        continue
    line = re.sub(r"\bVSUBS\b", "VGND", line)
    toks = line.split()
    if toks and toks[0][0] in "XC":
        nn = 5 if toks[0][0] == "X" else 3
        line = " ".join(san(t) if 0 < i < nn else t for i, t in enumerate(toks)) + "\n"
    lines.append(line)
flat = f"{a.workdir}/flat.spice"
open(flat, "w").writelines(lines)

dev = [line.split() for line in lines if line.startswith("X")]
nets = Counter(n for t in dev for n in t[1:5])
# an internal inter-stage node to kick the ring out of its metastable point
kick = next(n for n, c in nets.most_common() if c == 4 and n.startswith("a_"))
has_ua = "ua_0" in nets
# the net that clocks the divider: magic names it after the first stage's CLK pin (instance 7 of
# the mirrored row), unless a pin label wins (when the divider is clocked straight from ua[0])
clk = next((n for n in nets if n.endswith("dffrnq_1_7_CLK")), "ua_0")
if clk not in nets:
    sys.exit("divider clock net not found in the extraction")
probes = [("ring OSC", "ring_0_OSC"), ("divider clock", clk)]
probes += [(f"uo_out[{i}] /{2 ** (i + 1)}", f"uo_out_{i}") for i in range(8)]
loads = {f"uo_out_{i}": a.uo_load for i in range(8)}
if has_ua:
    probes.append(("ua[0] osc_out", "ua_0"))
    loads["ua_0"] = a.ua_load

wave = f"{a.workdir}/wave.txt"
load_caps = "\n".join(f"C_{n} {n} 0 {c}" for n, c in loads.items())
load_note = f"{a.uo_load} on each uo_out" + (f", {a.ua_load} on ua[0]" if has_ua else "")
conditions = f"{a.corner}, {a.temp:g} C, {a.vdd:g} V"
tb = f"""* tt_um_oscillating_bones post-layout ({conditions}, {load_note})
.include {NG}/design.ngspice
.lib '{NG}/sm141064.ngspice' {a.corner}
.include {flat}
Vdd VDPWR 0 {a.vdd}
Vss VGND 0 0
Vrst rst_n 0 PWL(0 0 12n 0 12.5n {a.vdd})
{load_caps}
.temp {a.temp}
.option rshunt=1e9
.ic v({kick})=0
.tran {a.step_ps}p {a.tstop_ns}n uic
.control
run
wrdata {wave} {" ".join(f"v({n})" for _, n in probes)}
quit
.endc
.end
"""
open(f"{a.workdir}/tb.spice", "w").write(tb)
with open(f"{a.workdir}/ngspice.log", "w") as log:
    subprocess.run(["ngspice", "-b", f"{a.workdir}/tb.spice"], stdout=log, stderr=subprocess.STDOUT, check=False)
if not os.path.exists(wave):
    sys.exit(f"simulation produced no output, see {a.workdir}/ngspice.log")

d = np.loadtxt(wave)
sel = d[:, 0] > 0.2e-6                  # skip the reset/start-up transient
ts = d[sel, 0]
print(f"{conditions}, {load_note}")
for k, (label, net) in enumerate(probes):
    vs = d[sel, 1 + 2 * k]
    mid = (vs.max() + vs.min()) / 2 if net == "ua_0" else a.vdd / 2   # ua[0]: small swing
    cr = np.where((vs[:-1] < mid) & (vs[1:] >= mid))[0]
    f = 1 / np.median(np.diff(ts[cr])) / 1e6 if len(cr) >= 2 else 0.0
    print(f"  {label:20s} {vs.min():5.2f} .. {vs.max():5.2f} V  {f:9.3f} MHz")
