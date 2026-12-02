#!/usr/bin/env python3
"""
Assemble the full gf180mcuD macro `tt_um_oscillating_bones` for Tiny Tapeout.

Frame comes from the TT analog 1x2 template DEF (die outline + Metal4 signal-pin
positions); the DRC-clean remapped SkullFET ring (scripts/remap_to_gf180.py) is placed
in the centre; VGND/VDPWR Metal4 power stripes are added and connected to the ring's two
concentric power rings; the ring drives a SkullFET clock buffer whose output clocks the
std-cell divider on uo_out[0..7] and a second SkullFET that drives ua[0].

This produces gds/tt_um_oscillating_bones.gds.  The LEF and SPICE are then written
by magic (see Makefile).

Usage: build_gf180_macro.py <ring.gds> <def> <out.gds>
"""
import os
import re
import sys
import math
import gdstk
import build_divider as BD

# gf180 layers
M4, M4PIN = (46, 0), (46, 10)
M3 = (42, 0)
M2 = (36, 0)
M1 = (34, 0)
VIA3, VIA2, VIA1 = (40, 0), (38, 0), (35, 0)
PR_BNDRY = (0, 0)   # gf180mcuD "PR_bndry" — required by precheck, must enclose the macro
U = 2000.0  # DEF database units per micron

# Power stripe geometry. Both stripes sit on the LEFT edge (VGND leftmost, VDPWR just inside it),
# matching the original IHP arrangement: the TT power grid enters from the left, so keeping both
# rails there means the connector strips don't reach across the skull. Stripes run y=5..H-5
# (~97% of die height, > the 90% the analog power pins must span).
STRIPE_W = 4.0          # um (>= 0.8 min); generous for low-resistance power
VGND_SX = 3.0           # VGND stripe left-x (leftmost die edge)
VDPWR_SX = 10.0         # VDPWR stripe left-x (next to VGND)
VIA_SZ = 0.26           # via cut size (gf180 Via2/Via3 ~0.26-0.28)


def parse_def(def_path):
    txt = open(def_path).read()
    die = re.search(r"DIEAREA \( 0 0 \) \( (\d+) (\d+) \)", txt)
    W, H = int(die.group(1)) / U, int(die.group(2)) / U
    pat = re.compile(
        r"- (\S+) \+ NET \S+ \+ DIRECTION (\w+).*?LAYER Metal4 "
        r"\( (-?\d+) (-?\d+) \) \( (-?\d+) (-?\d+) \).*?PLACED \( (\d+) (\d+) \)",
        re.S)
    pins = []
    for nm, d, x1, y1, x2, y2, px, py in pat.findall(txt):
        px, py = int(px) / U, int(py) / U
        rx1, ry1, rx2, ry2 = (int(v) / U for v in (x1, y1, x2, y2))
        pins.append((nm, d, (px + rx1, py + ry1, px + rx2, py + ry2)))
    return W, H, pins


def add_pin(cell, name, rect):
    x1, y1, x2, y2 = rect
    cell.add(gdstk.rectangle((x1, y1), (x2, y2), layer=M4[0], datatype=M4[1]))
    cell.add(gdstk.rectangle((x1, y1), (x2, y2), layer=M4PIN[0], datatype=M4PIN[1]))
    cell.add(gdstk.Label(name, ((x1 + x2) / 2, (y1 + y2) / 2), layer=M4PIN[0],
                         texttype=M4PIN[1]))


def via_stack_m4_m2(cell, x, y):
    """M4<->M2 via stack: M4/M3/M2 pads (0.6) enclosing Via3/Via2 cuts (0.26)."""
    s = VIA_SZ / 2
    pad = 0.3  # half-width of the metal landing pads -> 0.17um enclosure of the cut
    for lay in (M4, M3, M2):
        cell.add(gdstk.rectangle((x - pad, y - pad), (x + pad, y + pad), layer=lay[0], datatype=lay[1]))
    for lay in (VIA3, VIA2):
        cell.add(gdstk.rectangle((x - s, y - s), (x + s, y + s), layer=lay[0], datatype=lay[1]))


def via_m4_m3(cell, x, y):
    """M4<->M3 connection: M4 + M3 landing pads (1.0um) with a 2x2 Via3 array (0.26 cuts)."""
    s = VIA_SZ / 2
    pad = 0.7
    for lay in (M4, M3):
        cell.add(gdstk.rectangle((x - pad, y - pad), (x + pad, y + pad), layer=lay[0], datatype=lay[1]))
    for dx in (-0.28, 0.28):
        for dy in (-0.28, 0.28):
            cell.add(gdstk.rectangle((x + dx - s, y + dy - s), (x + dx + s, y + dy + s),
                                     layer=VIA3[0], datatype=VIA3[1]))


def _wire(cell, pts, w=0.4, layer=M4):
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        xa, xb = sorted((x0, x1)); ya, yb = sorted((y0, y1))
        cell.add(gdstk.rectangle((xa - w / 2, ya - w / 2), (xb + w / 2, yb + w / 2),
                                 layer=layer[0], datatype=layer[1]))


def _via(cell, x, y, layers, m1=True):
    """Stacked via through the given metal layers (e.g. [M1,M2,M3,M4]) at (x,y). Pads are
    small (0.46) to clear dense std-cell metal; set m1=False to skip the Metal1 pad when the
    landing is a std-cell pin that already provides Metal1."""
    cuts = {(M1, M2): VIA1, (M2, M3): VIA2, (M3, M4): VIA3}
    s, p = 0.13, 0.23
    for lay in layers:
        if lay == M1 and not m1:
            continue
        cell.add(gdstk.rectangle((x - p, y - p), (x + p, y + p), layer=lay[0], datatype=lay[1]))
    for a, b in zip(layers, layers[1:]):
        cut = cuts[(a, b)]
        cell.add(gdstk.rectangle((x - s, y - s), (x + s, y + s), layer=cut[0], datatype=cut[1]))


def _snap_top_grid(cell):
    """Snap every polygon/label drawn directly in this (top) cell to the 5nm grid. The placed
    ring/buffer/std-cell REFERENCES are not touched (already on-grid; the DEF pin rects are too, so
    this is a no-op for them)."""
    g = 0.005
    snap = lambda v: round(v / g) * g
    old = list(cell.polygons)
    new = [gdstk.Polygon([(snap(x), snap(y)) for x, y in p.points], layer=p.layer, datatype=p.datatype)
           for p in old]
    cell.remove(*old)
    for p in new:
        cell.add(p)
    for lb in cell.labels:
        lb.origin = (snap(lb.origin[0]), snap(lb.origin[1]))


def _exactify_vias(cell):
    """gf180 V*.1 requires every via to be an EXACT 0.26um square. Snapping wire-drawn cuts to the
    5nm grid can drift their size, so rebuild each top-level via cut (Via1/2/3) as a 0.26 square
    centred on the grid. Contacts only live inside the placed cells (already clean), not here."""
    g = 0.005
    snap = lambda v: round(v / g) * g
    cuts = [p for p in cell.polygons if (p.layer, p.datatype) in (VIA1, VIA2, VIA3)]
    spec = []
    for p in cuts:
        xs = p.points[:, 0]; ys = p.points[:, 1]
        spec.append(((p.layer, p.datatype), snap((xs.min() + xs.max()) / 2),
                     snap((ys.min() + ys.max()) / 2)))
    cell.remove(*cuts)
    for (lay, cx, cy) in spec:
        s = VIA_SZ / 2
        cell.add(gdstk.rectangle((cx - s, cy - s), (cx + s, cy + s), layer=lay[0], datatype=lay[1]))


SKULL_BUFFER_GDS = os.path.join(os.path.dirname(__file__), "..", "gds", "skull_buffer.gds")
# pin offsets relative to the placed skull-buffer origin (from the remapped cell)
BUF_A = (5.0, 0.29)         # input A  (land on the cell's Metal2 A-pad, clear of its gate vias)
BUF_Y = (-4.39, 0.29)       # output Y (Metal1 + Metal4 OSC tap)
BUF_VGND = (-4.46, 8.70)    # VGND pad (Metal3)
BUF_VDPWR = (-4.39, -8.45)  # VDPWR pad (Metal3)


# Buffer column, right of the ring: both SkullFET buffers share one x and stack vertically. The
# column sits so the UA buffer's Y is straight above the ua[0] pin (x = 327.32).
BUF_COL_X = 327.32 - BUF_Y[0]            # column centre (331.71)
UA_BUF_Y, CLK_BUF_Y = 15.0, 50.0         # buffer centres
VGND_RISER_X, VDPWR_RISER_X = BUF_COL_X - 12.0, BUF_COL_X - 14.0   # M4 power risers, left of it
OSC_RUN_Y = 30.0                         # OSC: M3 run between the buffers...
OSC_RISER_X = BUF_COL_X + 8.0            # ...and M4 climb right of them
CLK_RISER_X = BUF_COL_X + 11.5           # the clock riser, right of everything (3.2 um from the edge)


def add_buffers(lib, top, pins, osc_xy):
    """Two SkullFET inverters in series, as in the sky130 version, in one column right of the ring:

      CLK buffer (BUF_COL_X, CLK_BUF_Y): ring OSC -> A; Y -> internal clock net -> divider CLK and
                 the UA buffer's input. No pin.
      UA buffer  (BUF_COL_X, UA_BUF_Y):  internal clock -> A; Y -> ua[0] pin. This node drives the
                 pad and nothing else.

    Whatever loads ua[0] cannot reach the divider (DESIGN.md), and the ring sees one gate. ua[0]
    carries the inverted clock.

    Power comes from the bottom M3 straps (the UA buffer's) up two M4 risers left of the column.
    Signals stay right of the column (A pins are on the right); the only crossings are the OSC M3
    run under the power risers and the clock over the CLK buffer (M4 over a cell with no M4 there).
    Returns the point on the clock riser where the divider's clock route starts."""
    buf = gdstk.read_gds(SKULL_BUFFER_GDS).cells[0]
    lib.add(buf)

    def place(by):
        top.add(gdstk.Reference(buf, (BUF_COL_X, by)))
        return {k: (BUF_COL_X + o[0], by + o[1]) for k, o in
                (("A", BUF_A), ("Y", BUF_Y), ("VGND", BUF_VGND), ("VDPWR", BUF_VDPWR))}

    ua_buf, clk_buf = place(UA_BUF_Y), place(CLK_BUF_Y)
    ox, oy = osc_xy
    VGND_X, VDPWR_X = VGND_SX + STRIPE_W / 2, VDPWR_SX + STRIPE_W / 2

    # --- power: bottom straps from the left stripes to the UA buffer; M4 risers up to the CLK buffer
    for x, net in ((VGND_X, "VGND"), (VDPWR_X, "VDPWR")):
        _wire(top, [ua_buf[net], (x, ua_buf[net][1])], w=1.0, layer=M3)
        via_m4_m3(top, x, ua_buf[net][1])
    for x, net in ((VGND_RISER_X, "VGND"), (VDPWR_RISER_X, "VDPWR")):
        via_m4_m3(top, x, ua_buf[net][1])
        _wire(top, [(x, ua_buf[net][1]), (x, clk_buf[net][1])], w=0.6, layer=M4)
        via_m4_m3(top, x, clk_buf[net][1])
        _wire(top, [(x, clk_buf[net][1]), clk_buf[net]], w=1.0, layer=M3)

    # --- ring OSC -> CLK buffer A: down beside the ring, M3 between the buffers, up into A from the right
    _wire(top, [(ox, oy), (ox, OSC_RUN_Y)], w=0.4, layer=M4)
    _via(top, ox, OSC_RUN_Y, [M3, M4])
    _wire(top, [(ox, OSC_RUN_Y), (OSC_RISER_X, OSC_RUN_Y)], w=0.4, layer=M3)
    _via(top, OSC_RISER_X, OSC_RUN_Y, [M3, M4])
    _wire(top, [(OSC_RISER_X, OSC_RUN_Y), (OSC_RISER_X, clk_buf["A"][1]), clk_buf["A"]], w=0.4, layer=M4)
    _via(top, *clk_buf["A"], [M2, M3, M4])          # A already has a Metal2 pad

    # --- clock: CLK buffer Y up over its own buffer to the riser; the riser's foot feeds the UA buffer
    top_y = CLK_BUF_Y + 13.0
    _wire(top, [clk_buf["Y"], (clk_buf["Y"][0], top_y), (CLK_RISER_X, top_y)], w=0.4, layer=M4)
    _wire(top, [(CLK_RISER_X, top_y), (CLK_RISER_X, ua_buf["A"][1]), ua_buf["A"]], w=0.4, layer=M4)
    _via(top, *ua_buf["A"], [M2, M3, M4])

    # --- UA buffer Y -> ua[0] pin, straight down
    ua0 = next(r for (n, d, r) in pins if n == "ua[0]")
    ua0_cx = (ua0[0] + ua0[2]) / 2
    assert abs(ua_buf["Y"][0] - ua0_cx) < 1e-6
    _wire(top, [ua_buf["Y"], (ua0_cx, 0.5)], w=0.4, layer=M4)
    return (CLK_RISER_X, top_y)


def tie_unused_low(top, pins, H):
    """Drive every unused OUTPUT pin low. uo_out[0..7] are the divider taps (used); the unused
    outputs are uio_out[0..7] and the output-enables uio_oe[0..7]. They sit contiguously on the
    top edge (x ~ 33..142), so a Metal4 rail just below the pin row taps all 16 and ties them to
    the VGND stripe. Grounding the output-enables low also keeps the bidirectional pads in input
    (high-Z) mode."""
    pr = {n: r for (n, d, r) in pins}
    targets = [f"uio_out[{i}]" for i in range(8)] + [f"uio_oe[{i}]" for i in range(8)]
    xs = sorted((pr[t][0] + pr[t][2]) / 2 for t in targets)
    y_pin = pr[targets[0]][1]                      # pin bottom (~324.4)
    yr = 323.0                                     # rail: below the pins, above the divider routing
    VGND_X = VGND_SX + STRIPE_W / 2
    # Metal4 rail across the pins, on to the VGND stripe. The stripes end at y=H-5 (< yr), so the
    # rail passes safely over the VDPWR stripe; drop a short stub into the VGND stripe to connect.
    _wire(top, [(xs[-1] + 1.0, yr), (VGND_X, yr)], w=0.5, layer=M4)
    _wire(top, [(VGND_X, yr), (VGND_X, H - 7.0)], w=0.6, layer=M4)
    # tap each unused-output pin down to the rail
    for x in xs:
        _wire(top, [(x, y_pin), (x, yr)], w=0.4, layer=M4)


def add_divider(lib, top, pins, cx, cy, H, clk_tap):
    """Place the N-stage /2../256 std-cell ripple divider in the top strip and wire it up.

    The row is built /2-leftmost but placed MIRRORED, so /2 ends up rightmost (next to uo_out[0])
    and /256 leftmost. Mapping is LSB-first: stage j (DIV2^(j+1)) -> uo_out[j] (uo_out[0]=/2 ..
    uo_out[N-1]=/256). The stage order now matches the pin order, so the output routes DON'T cross,
    and CLK lands on the right, next to the clock route's riser (clk_tap). M3 = horizontal tracks
    (unique y), M4 = vertical risers (unique x).
    """
    pdk_root = os.environ.get("PDK_ROOT", "")
    divcell, dp, std_cells = BD.build_divider(BD.STD_GDS_DEFAULT, pdk_root)
    lib.add(divcell, *std_cells)
    W = dp["_width"]; N = dp["_nstages"]
    DX0, DY0 = round(cx - W / 2, 2), 300.0      # centred under the uo_out pins
    top.add(gdstk.Reference(divcell, (DX0 + W, DY0), rotation=math.pi, x_reflection=True))

    def P(name):
        v = dp[name]; return (DX0 + W - v[0], DY0 + v[1])   # mirror: x flips, y unchanged
    pinrect = {n: r for (n, d, r) in pins}
    pin_cx = lambda n: (pinrect[n][0] + pinrect[n][2]) / 2
    def mvia(x, y): _via(top, x, y, [M3, M4])

    def beefy(x, y, layers):
        """Low-R power tap: a 2-cut (vertically stacked) via per layer transition. The single
        0.26um cut was the tightest link in the divider supply; doubling the cuts is cheap EM/IR
        insurance, and a 1-wide x 2-tall stack still fits the narrow 1.12um filltie column."""
        s = VIA_SZ / 2
        cuts = {(M1, M2): VIA1, (M2, M3): VIA2, (M3, M4): VIA3}
        for lay in layers:
            top.add(gdstk.rectangle((x - 0.4, y - 0.55), (x + 0.4, y + 0.55), layer=lay[0], datatype=lay[1]))
        for a, b in zip(layers, layers[1:]):
            cut = cuts[(a, b)]
            for dy in (-0.3, 0.3):
                top.add(gdstk.rectangle((x - s, y + dy - s), (x + s, y + dy + s),
                                        layer=cut[0], datatype=cut[1]))

    VGND_X, VDPWR_X = VGND_SX + STRIPE_W / 2, VDPWR_SX + STRIPE_W / 2
    rail_vss, rail_vdd = DY0, DY0 + 3.9
    PW = 0.6                                     # power strap width (50% wider than the old 0.4um)
    # inter-cell filltie columns (clear of the DFF Q risers), mirrored; tap the two LEFTMOST ones
    # so the straps to the left-edge stripes stay short.
    ties = [DX0 + W - t for t in dp["_filltie_x"]]

    # --- power: VSS rail -> VGND stripe, VDD rail -> VDPWR stripe (both on the left edge). Tap VDD
    # at the LEFTMOST filltie (ties[-1]) so its M3 strap (run at the row's TOP rail, y=rail_vdd) sits
    # to the left of every divider-output flop -- otherwise it lies under the /256 flop riser and
    # forces that riser onto M4. VSS taps the next column; its strap runs at y=rail_vss=300, BELOW
    # the flop risers (which start at the Q row, y~303), so it is never in their way. ---
    vss_tap, vdd_tap = ties[-2], ties[-1]
    beefy(vss_tap, rail_vss, [M1, M2, M3])
    _wire(top, [(vss_tap, rail_vss), (VGND_X, rail_vss)], w=PW, layer=M3)
    beefy(VGND_X, rail_vss, [M3, M4])
    beefy(vdd_tap, rail_vdd, [M1, M2, M3])
    _wire(top, [(vdd_tap, rail_vdd), (VDPWR_X, rail_vdd)], w=PW, layer=M3)
    beefy(VDPWR_X, rail_vdd, [M3, M4])

    # track plan: N output tracks above the row (their order is solved below so flop risers don't
    # cross); clock and reset share the clear channel BELOW the row (between the row at y=300 and the
    # ring top at ~293) — both CLK and RN sit just below the row
    t_clk = DY0 - 3.0                                    # 297 (channel below the row, next to CLK)
    t_rn = DY0 - 5.0                                     # 295 (same channel, clear of t_clk)

    # --- clock: the buffered OSC node up the FREE right edge straight to CLK. The mirror put CLK on
    #     the rightmost stage (just below the row), so the riser jogs across in the bottom channel
    #     and lands directly -- no excursion above the row. ---
    tapx, tapy = clk_tap
    ck = P("CLK")
    _wire(top, [(tapx, tapy), (tapx, t_clk)], w=0.4, layer=M4)
    mvia(tapx, t_clk); _wire(top, [(tapx, t_clk), (ck[0], t_clk)], w=0.4, layer=M3)
    # CLK is only ~1um above the track in the clear channel — finish the short hop on M3, no M4 bounce
    _wire(top, [(ck[0], t_clk), (ck[0], ck[1])], w=0.4, layer=M3)
    _via(top, ck[0], ck[1], [M2, M3])

    # --- reset: rst_n pin -> RN, in the channel BELOW the row (clear of the outputs) ---
    rn = P("RN"); rx = pin_cx("rst_n")
    _wire(top, [(rx, pinrect["rst_n"][1]), (rx, t_rn)], w=0.4, layer=M4); mvia(rx, t_rn)
    _wire(top, [(rx, t_rn), (rn[0], t_rn)], w=0.4, layer=M3)
    # RN is just above the track in the clear channel — finish on M3, no M4 bounce
    _wire(top, [(rn[0], t_rn), (rn[0], rn[1])], w=0.4, layer=M3)
    _via(top, rn[0], rn[1], [M2, M3])

    # --- N outputs: stage j (DIV2^(j+1)) -> uo_out[j] (uo_out[0]=/2 .. uo_out[7]=/256). Each route
    # is Q -> riser -> M3 jog (at its own track) -> M4 pin-riser -> pin. The jog MUST be M3 (it
    # crosses other outputs' M4 pin-risers, and the pins are M4); the PIN-side riser MUST be M4 (it
    # climbs past higher M3 jogs). The FLOP-side riser we want on M3 — going up to M4 only to drop
    # straight back to M3 for the jog is a wasted hop. It can stay on M3 as long as its short climb
    # clears every lower jog. Whether it does is purely a question of TRACK ORDER: if flop a sits
    # under jog b, b's track must be above a's, so a's riser stops before reaching b. Those "a under
    # b" relations form a DAG for this fan, so a topological sort gives an order with ZERO flop-riser
    # crossings — every flop riser stays on M3. (flop_needs_m4 remains as a safety net: a cycle, or
    # the vdd strap, would fall back to M4 rather than short.) ---
    qxs = {j: P(f"DIV{2 ** (j + 1)}")[0] for j in range(N)}
    txs = {j: pin_cx(f"uo_out[{j}]") for j in range(N)}
    span = {j: (min(qxs[j], txs[j]), max(qxs[j], txs[j])) for j in range(N)}
    m = 0.5                                                      # clearance margin

    # order the tracks bottom->top so no flop riser crosses a lower output's jog
    under = {a: [b for b in range(N) if b != a and span[b][0] - m <= qxs[a] <= span[b][1] + m]
             for a in range(N)}                                 # b's jog covers a's flop -> b above a
    indeg = {b: sum(b in under[a] for a in range(N)) for b in range(N)}
    ready = sorted(j for j in range(N) if indeg[j] == 0)
    order = []
    while ready:
        n = ready.pop(0); order.append(n)
        for b in under[n]:
            indeg[b] -= 1
            if indeg[b] == 0:
                ready = sorted(ready + [b])
    order += [j for j in range(N) if j not in order]            # cycle remnants (none for this fan)
    t_out = {out: DY0 + 6.0 + 2.0 * i for i, out in enumerate(order)}

    vdd_strap = (min(VDPWR_X, vdd_tap), max(VDPWR_X, vdd_tap))   # M3 strap at rail_vdd
    def flop_needs_m4(j):
        """True only if the flop riser at qxs[j] (303 -> t_out[j]) still meets M3: the vdd strap, or
        a lower jog the track order couldn't lift clear (would only happen on a constraint cycle)."""
        if vdd_strap[0] - m <= qxs[j] <= vdd_strap[1] + m:
            return True
        return any(t_out[k] < t_out[j] and span[k][0] - m <= qxs[j] <= span[k][1] + m
                   for k in range(N) if k != j)

    for j in range(N):
        qx, qy = P(f"DIV{2 ** (j + 1)}")
        pin = f"uo_out[{j}]"
        tx, trk = pin_cx(pin), t_out[j]
        if flop_needs_m4(j):
            _via(top, qx, qy, [M2, M3, M4]); _wire(top, [(qx, qy), (qx, trk)], w=0.4, layer=M4)
            mvia(qx, trk)                                        # drop back to M3 for the jog
        else:
            _via(top, qx, qy, [M2, M3]); _wire(top, [(qx, qy), (qx, trk)], w=0.4, layer=M3)
        _wire(top, [(qx, trk), (tx, trk)], w=0.4, layer=M3)     # M3 jog to the pin's x
        mvia(tx, trk); _wire(top, [(tx, trk), (tx, pinrect[pin][1])], w=0.4, layer=M4)


def build(ring_gds, def_path, out_gds):
    W, H, pins = parse_def(def_path)
    cx, cy = W / 2, H / 2

    lib = gdstk.read_gds(ring_gds)
    ring = lib.cells[0]
    rb = ring.bounding_box()
    r_outer = (rb[1][0] - rb[0][0]) / 2          # ring half-extent (~130.5)

    top = lib.new_cell("tt_um_oscillating_bones")
    # place ring centred
    top.add(gdstk.Reference(ring, (cx, cy)))

    # PR boundary = die outline
    top.add(gdstk.rectangle((0, 0), (W, H), layer=PR_BNDRY[0], datatype=PR_BNDRY[1]))

    # signal pins from DEF
    for nm, d, rect in pins:
        add_pin(top, nm, rect)

    # --- power stripes + connections to the SkullFET supply pads ---
    # The inverters' VGND/VDPWR pads (Metal3, labelled in the ring) ARE the supply nets.
    # We connect a left-edge Metal4 stripe to one such pad per supply with a Metal4 connector
    # (which passes harmlessly over the Metal3 outer ring) + a via3 landing on the pad. Reading
    # the actual label positions guarantees we hit the correct net (no inner/outer guesswork).
    def supply_pad(text, target_angle):
        """The VGND/VDPWR pad nearest target_angle (deg), in macro coordinates."""
        cands = []
        for lb in ring.labels:
            if lb.text == text:
                a = math.degrees(math.atan2(lb.origin[1], lb.origin[0])) % 360
                da = min(abs(a - target_angle), 360 - abs(a - target_angle))
                cands.append((da, lb.origin[0] + cx, lb.origin[1] + cy))
        cands.sort()
        return cands[0][1], cands[0][2]

    # Both stripes on the LEFT edge: VGND leftmost, VDPWR just inside it (IHP arrangement). The
    # supply pads are picked on the left side at well-separated angles so their connectors sit at
    # different y. Each connector runs Metal4 OVER the Metal3 power rings to its pad; the VGND
    # connector also has to hop the VDPWR stripe, so it dips to Metal3 across it (outside the ring,
    # where there are no Metal3 rings to short against).
    supply = {"VGND": (VGND_SX + STRIPE_W / 2, 168.0), "VDPWR": (VDPWR_SX + STRIPE_W / 2, 192.0)}
    pad_pos = {}
    for name, (x, ang) in supply.items():
        x1, x2 = x - STRIPE_W / 2, x + STRIPE_W / 2
        top.add(gdstk.rectangle((x1, 5.0), (x2, H - 5.0), layer=M4[0], datatype=M4[1]))
        top.add(gdstk.rectangle((x1, 5.0), (x2, H - 5.0), layer=M4PIN[0], datatype=M4PIN[1]))
        top.add(gdstk.Label(name, (x, cy), layer=M4PIN[0], texttype=M4PIN[1]))
        px, py = supply_pad(name, ang)
        pad_pos[name] = (px, py)
        if name == "VGND":
            # Hop the VDPWR stripe on Metal3. Keep the two Metal4 landing pads (via_m4_m3, ±0.7) well
            # clear of the VDPWR stripe edges: a 1.7um inset leaves ~1.0um pad-to-stripe spacing vs
            # the 0.28um M4.2a / 0.30um M4.2b minimum — generous margin on the one VGND/VDPWR
            # (supply-to-supply) adjacency, where a process/mask shift closing the gap would be fatal.
            d0, d1 = VDPWR_SX - 1.7, VDPWR_SX + STRIPE_W + 1.7
            top.add(gdstk.rectangle((x2, py - 0.6), (d0, py + 0.6), layer=M4[0], datatype=M4[1]))
            via_m4_m3(top, d0, py)
            top.add(gdstk.rectangle((d0, py - 0.6), (d1, py + 0.6), layer=M3[0], datatype=M3[1]))
            via_m4_m3(top, d1, py)
            top.add(gdstk.rectangle((d1, py - 0.6), (px, py + 0.6), layer=M4[0], datatype=M4[1]))
        else:
            top.add(gdstk.rectangle((x2, py - 0.6), (px, py + 0.6), layer=M4[0], datatype=M4[1]))
        via_m4_m3(top, px, py)

    # --- the ring OSC node drives a SkullFET clock buffer; the clock drives the divider and a
    # second SkullFET that drives ua[0]. The pad never loads the clock (see DESIGN.md for why).
    osc_xy = next((lb.origin[0] + cx, lb.origin[1] + cy) for lb in ring.labels if lb.text == "OSC")
    clk_tap = add_buffers(lib, top, pins, osc_xy)

    # === 8-bit /2../256 divider (uo_out[0..7]) ===
    add_divider(lib, top, pins, cx, cy, H, clk_tap)

    # tie unused output pins (uio_out[0..7], uio_oe[0..7]) low
    tie_unused_low(top, pins, H)

    # gf180 sign-off geometry: snap this script's own routing to the 5nm grid and rebuild every
    # top-level via as an EXACT 0.26um square centred on-grid. Only the TOP cell is touched -- the
    # placed ring/buffer/std cells are already grid- and cut-clean, and re-snapping (or changing the
    # library precision) would perturb the PDK std cells enough that magic stops recognising them.
    _snap_top_grid(top)
    _exactify_vias(top)
    # Write at the STANDARD 1nm database precision. All geometry is already on the 5nm grid, so this
    # stays grid-clean -- but a 5nm file precision (inherited from reading the 5nm ring) makes magic
    # mis-read the PDK std cells and flatten them (LVS device-count blow-up), so force 1nm here.
    lib.precision = 1e-9
    lib.write_gds(out_gds)
    bb = top.bounding_box()
    print(f"wrote {out_gds}: tt_um_oscillating_bones {bb[1][0]-bb[0][0]:.2f} x {bb[1][1]-bb[0][1]:.2f} um, "
          f"{len(pins)} signal pins + VGND/VDPWR")

    # --- write the matching LEF (precheck wants correct SIZE + USE POWER/GROUND) ---
    lef_path = out_gds.replace("gds/", "lef/").replace(".gds", ".lef")
    write_lef(lef_path, W, H, pins,
              vdpwr=(VDPWR_SX, 5.0, VDPWR_SX + STRIPE_W, H - 5.0),
              vgnd=(VGND_SX, 5.0, VGND_SX + STRIPE_W, H - 5.0))
    print(f"wrote {lef_path}")


def write_lef(path, W, H, pins, vdpwr, vgnd):
    import os
    os.makedirs(os.path.dirname(path), exist_ok=True)
    use = {"INPUT": "SIGNAL", "OUTPUT": "SIGNAL", "INOUT": "SIGNAL"}
    lines = [
        "VERSION 5.7 ;", 'BUSBITCHARS "[]" ;', 'DIVIDERCHAR "/" ;', "",
        f"MACRO tt_um_oscillating_bones", "  CLASS BLOCK ;",
        "  FOREIGN tt_um_oscillating_bones 0 0 ;", "  ORIGIN 0 0 ;",
        f"  SIZE {W:.3f} BY {H:.3f} ;",
    ]

    def pin_block(name, direction, useclass, rect):
        x1, y1, x2, y2 = rect
        return [
            f"  PIN {name}",
            f"    DIRECTION {direction} ;",
            f"    USE {useclass} ;",
            "    PORT",
            "      LAYER Metal4 ;",
            f"        RECT {x1:.3f} {y1:.3f} {x2:.3f} {y2:.3f} ;",
            "    END",
            f"  END {name}",
        ]

    for nm, d, rect in pins:
        lines += pin_block(nm, d, use[d], rect)
    lines += pin_block("VDPWR", "INOUT", "POWER", vdpwr)
    lines += pin_block("VGND", "INOUT", "GROUND", vgnd)
    lines += [f"END tt_um_oscillating_bones", "", "END LIBRARY", ""]
    open(path, "w").write("\n".join(lines))


if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2], sys.argv[3])
