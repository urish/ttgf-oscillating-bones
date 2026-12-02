#!/usr/bin/env python3
"""
Generate a structural *source* SPICE netlist of the intended circuit for netgen LVS:
a 21-stage ring of CMOS inverters (the SkullFETs, as nfet_03v3/pfet_03v3) whose output drives a
22nd inverter (the internal clock buffer); the clock drives a 23rd inverter (the ua[0] driver)
and an 8-stage std-cell ripple divider (dffrnq_1 + inv_2 per stage); each stage's Q drives a
buf_2 whose output is uo_out[j] (/2 .. /256).

This is the "schematic" side of LVS; the "layout" side is the magic extraction of the GDS.
Device sizes match the remapped SkullFET (W=5.87u, L=0.58u).  The std cells are referenced as
subcircuits; run_lvs.sh includes their PDK definitions.

Usage: gen_lvs_source.py <out.spice>
"""
import sys

N = 21          # ring stages
W, L = "5.87u", "0.58u"


def main(out):
    # full top-level pin list (must match the layout / DEF). Unused inputs are declared but float.
    ports = ["VGND", "VDPWR", "clk", "ena", "rst_n"]
    for b in ("ui_in", "uio_in", "uio_out", "uio_oe", "uo_out"):
        ports += [f"{b}[{i}]" for i in range(8)]
    ports += [f"ua[{i}]" for i in range(8)]
    s = ["* Source netlist for LVS — tt_um_oscillating_bones (intended topology)",
         ".subckt tt_um_oscillating_bones " + " ".join(ports)]
    # ring: inverter i connects node n{i} -> n{i+1 mod N}
    for i in range(N):
        a, y = f"n{i}", f"n{(i + 1) % N}"
        s.append(f"Mp{i} {y} {a} VDPWR VDPWR pfet_03v3 W={W} L={L}")
        s.append(f"Mn{i} {y} {a} VGND VGND nfet_03v3 W={W} L={L}")
    osc = "n0"                                   # the tapped oscillator node
    # clock buffer: one SkullFET inverter, ring OSC -> internal clock (no pin)
    s.append(f"Mbp clk_int {osc} VDPWR VDPWR pfet_03v3 W={W} L={L}")
    s.append(f"Mbn clk_int {osc} VGND VGND nfet_03v3 W={W} L={L}")
    # ua[0] driver: one SkullFET inverter, internal clock -> ua[0] (drives nothing else)
    s.append(f"Mup ua[0] clk_int VDPWR VDPWR pfet_03v3 W={W} L={L}")
    s.append(f"Mun ua[0] clk_int VGND VGND nfet_03v3 W={W} L={L}")
    # 8-stage toggle-DFF ripple divider, reset by rst_n. Stage j (/2^(j+1)) -> buf_2 -> uo_out[j]
    # (LSB-first: uo_out[0]=/2 .. uo_out[7]=/256). Port orders follow the PDK subckts:
    #   dffrnq_1: D RN CLK Q VDD VNW VPW VSS;  inv_2: I ZN VDD VNW VPW VSS;  buf_2: I Z VDD VNW VPW VSS
    sc = "gf180mcu_fd_sc_mcu7t5v0__"
    prev = "clk_int"
    for i in range(8):
        q, qb = f"q{i}", f"qb{i}"
        s.append(f"Xdff{i} {qb} rst_n {prev} {q} VDPWR VDPWR VGND VGND {sc}dffrnq_1")
        s.append(f"Xinv{i} {q} {qb} VDPWR VDPWR VGND VGND {sc}inv_2")
        s.append(f"Xbuf{i} {q} uo_out[{i}] VDPWR VDPWR VGND VGND {sc}buf_2")
        prev = q
    # unused outputs tied low: extract_lvs.tcl keeps each as a 0-ohm resistor to the net it is on
    for b in ("uio_out", "uio_oe"):
        s += [f"R{b}{i} VGND {b}[{i}] 0" for i in range(8)]
    s.append(".ends")
    open(out, "w").write("\n".join(s) + "\n")
    print(f"wrote {out}")


if __name__ == "__main__":
    main(sys.argv[1])
