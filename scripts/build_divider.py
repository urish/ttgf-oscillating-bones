#!/usr/bin/env python3
"""
Build an N-stage ripple frequency divider from gf180mcu_fd_sc_mcu7t5v0 standard cells
(default N=8 -> /2 /4 /8 ... /256).

gf180 DFFs have no QN output, so each divide-by-2 stage is a DFF (dffrnq_1: CLK, D, RN, Q)
plus an inverter (inv_2: I, ZN) wired as a toggle flip-flop (D = ~Q).  The stages sit in one
abutted row; Q of each stage clocks the next.  Each Q also drives a buf_2 whose output Z is the
divider output: the load on an output pin never reaches the counter's own clock chain.

Cell order is left->right = stage 0 (/2) .. stage N-1 (/2^N).  The DFF's Q sits on the right of
the cell and CLK on the left, so the ripple chain (Q -> next CLK) is a short hop to the cell on
the right -- i.e. the clock flows left->right and the clock enters at the LEFT end.  The macro
then maps each stage's output to the uo_out pin at the matching left->right position, so the
output routes fan to the pins WITHOUT crossing (see add_divider).

Power/wells: cells are abutted into a continuous row with **filltie** cells between every cell and
**endcap** cells at the ends.  filltie/endcap tie Nwell->VDD and Pwell->VSS internally (the std
cells expose VNW/VPW only as well layers, so without these taps the wells float).  The row shares
one VDD rail (top) and one VSS rail (bottom); the macro straps those to VDPWR/VGND.

Returned: (cell "freq_divider", pins dict, [dff, inv, buf, filltie, endcap]).  Pin dict (cell-local):
CLK, RN, DIV2..DIV{2^N} (the buf_2 Z pins), VDD-rect, VSS-rect, _filltie_x (x of the filltie
after each stage's inverter, for power taps), _width, _nstages.
"""
import gdstk

STD_GDS_DEFAULT = (
    "{PDK_ROOT}/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0/gds/"
    "gf180mcu_fd_sc_mcu7t5v0.gds")
PREFIX = "gf180mcu_fd_sc_mcu7t5v0__"

M1, M2, VIA1 = (34, 0), (36, 0), (35, 0)
DFF_W, INV_W, BUF_W, TIE_W, CAP_W, H = 19.04, 3.36, 4.48, 1.12, 1.12, 3.92
NSTAGES = 8


def _via(div, x, y):
    s = 0.13
    for lay in (M1, M2):
        div.add(gdstk.rectangle((x - 0.2, y - 0.2), (x + 0.2, y + 0.2), layer=lay[0], datatype=lay[1]))
    div.add(gdstk.rectangle((x - s, y - s), (x + s, y + s), layer=VIA1[0], datatype=VIA1[1]))


def _w(div, pts, w=0.3):
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        xa, xb = sorted((x0, x1)); ya, yb = sorted((y0, y1))
        div.add(gdstk.rectangle((xa - w / 2, ya - w / 2), (xb + w / 2, yb + w / 2),
                                layer=M2[0], datatype=M2[1]))


def build_divider(std_gds, pdk_root, nstages=NSTAGES):
    src = gdstk.read_gds(std_gds.format(PDK_ROOT=pdk_root))
    cells = {c.name: c for c in src.cells}
    dff = cells[PREFIX + "dffrnq_1"]
    inv = cells[PREFIX + "inv_2"]
    buf = cells[PREFIX + "buf_2"]
    tie = cells[PREFIX + "filltie"]
    cap = cells[PREFIX + "endcap"]

    div = gdstk.Cell("freq_divider")
    pins = {}
    FB = H + 1.4      # feedback channel (above the row)
    CK = -1.8         # clock-chain channel (below the row)
    RNc = -3.1        # reset rail channel (bottom-most)

    # abutted: endcap | (dff filltie inv filltie buf filltie) x N | endcap
    #   -> continuous rails + well taps
    x = 0.0
    div.add(gdstk.Reference(cap, (x, 0))); x += CAP_W
    placed = []
    ties = []
    for i in range(nstages):
        dffx = x; x += DFF_W
        div.add(gdstk.Reference(tie, (x, 0))); x += TIE_W
        invx = x; x += INV_W
        div.add(gdstk.Reference(tie, (x, 0))); ties.append(x + TIE_W / 2); x += TIE_W
        bufx = x; x += BUF_W
        div.add(gdstk.Reference(tie, (x, 0))); x += TIE_W
        div.add(gdstk.Reference(dff, (dffx, 0)))
        div.add(gdstk.Reference(inv, (invx, 0)))
        div.add(gdstk.Reference(buf, (bufx, 0)))
        placed.append((dffx, invx, bufx))
    div.add(gdstk.Reference(cap, (x, 0))); x += CAP_W
    width = x

    prev_q = None
    rn_x0 = None
    for i, (dffx, invx, bufx) in enumerate(placed):
        Q = (dffx + 18.69, 0.95)
        D = (dffx + 3.65, 1.88)
        CLK = (dffx + 0.92, 1.96)
        RN = (dffx + 15.00, 1.30)
        Ii = (invx + 1.20, 1.91)        # inv_2 I pin
        ZN = (invx + 1.44, 3.00)        # inv_2 ZN pin
        BI = (bufx + 1.20, 1.89)        # buf_2 I pin
        BZ = (bufx + 3.20, 2.455)       # buf_2 Z pin (the divider output)
        for p in (Q, D, CLK, RN, Ii, ZN, BI, BZ):
            _via(div, *p)

        # toggle feedback: Q -> inv.I (below), inv.ZN -> D (top channel)
        _w(div, [Q, (Q[0], CK + 0.8), (Ii[0], CK + 0.8), Ii])
        _w(div, [ZN, (ZN[0], FB), (D[0], FB), D])
        # output buffer: Q -> buf.I along the clock-chain channel (same net as the hop to the next
        # stage's CLK, which passes under the buffer anyway)
        _w(div, [Q, (Q[0], CK), (BI[0], CK), BI])

        # reset rail (common), bottom-most channel
        _via(div, RN[0], RNc)
        _w(div, [RN, (RN[0], RNc)])
        if rn_x0 is None:
            pins["RN"] = (RN[0], RNc); rn_x0 = RN[0]
        _w(div, [(rn_x0, RNc), (RN[0], RNc)])

        # clock chain: previous Q -> this CLK (short hop to the cell on the right)
        if prev_q is None:
            pins["CLK"] = (CLK[0], CK)
            _w(div, [(CLK[0], CK), CLK])
        else:
            _w(div, [prev_q, (prev_q[0], CK), (CLK[0], CK), CLK])
        prev_q = Q
        pins[f"DIV{2 << i}"] = BZ

    pins["VDD"] = (0.0, H, width, H + 0.6)
    pins["VSS"] = (0.0, -0.3, width, 0.3)
    pins["_filltie_x"] = ties
    pins["_width"] = width
    pins["_nstages"] = nstages
    return div, pins, [dff, inv, buf, tie, cap]
