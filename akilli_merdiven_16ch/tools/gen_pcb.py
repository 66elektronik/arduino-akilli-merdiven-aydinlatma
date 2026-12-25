#!/usr/bin/env python3
"""
Builds the 160x100 mm 2-layer KiCad 7 PCB for the 16-Channel Smart Stair Lighting
Controller directly from the schematic netlist, exports Specctra DSN, runs
Freerouting, imports the routed SES, pours GND and +12V copper zones, and saves
the final DRC-ready .kicad_pcb.
"""
import math
import os
import subprocess
import sys

import pcbnew

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import find, first, parse

PROJ_DIR = "/home/antigravity/akilli_merdiven_16ch/hardware"
NET_PATH = os.path.join(PROJ_DIR, "akilli_merdiven_16ch.net")
PCB_PRE = os.path.join(PROJ_DIR, "akilli_merdiven_16ch_unrouted.kicad_pcb")
PCB_OUT = os.path.join(PROJ_DIR, "akilli_merdiven_16ch.kicad_pcb")
DSN_PATH = os.path.join(PROJ_DIR, "akilli_merdiven_16ch.dsn")
SES_PATH = os.path.join(PROJ_DIR, "akilli_merdiven_16ch.ses")
FP_BASE = "/usr/share/kicad/footprints"
FREEROUTING_JAR = "/home/antigravity/tools/freerouting.jar"

BOARD_W = 160.0
BOARD_H = 100.0
CORNER_R = 3.0


def mm(val):
    return pcbnew.FromMM(float(val))


def pt(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


def parse_netlist(path):
    root = parse(open(path, "r", encoding="utf-8").read())[0]
    comps = {}
    for c in find(first(root, "components"), "comp"):
        ref = first(c, "ref")[1]
        val = first(c, "value")[1]
        fp = first(c, "footprint")[1]
        comps[ref] = {"val": val, "fp": fp}
    nets = {}
    for n in find(first(root, "nets"), "net"):
        name = first(n, "name")[1]
        nodes = []
        for nd in find(n, "node"):
            r = first(nd, "ref")[1]
            p = first(nd, "pin")[1]
            nodes.append((r, p))
        if len(nodes) >= 2:
            nets[name] = nodes
    return comps, nets


def add_rounded_outline(board, w, h, r):
    # Draw rounded rectangle on Edge.Cuts
    segs = [
        ((r, 0), (w - r, 0)),
        ((w, r), (w, h - r)),
        ((w - r, h), (r, h)),
        ((0, h - r), (0, r)),
    ]
    for (x1, y1), (x2, y2) in segs:
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetLayer(pcbnew.Edge_Cuts)
        s.SetWidth(mm(0.15))
        s.SetStart(pt(x1, y1))
        s.SetEnd(pt(x2, y2))
        board.Add(s)

    # 4 corner arcs (start, mid, end)
    k = r * (1.0 - math.sqrt(2.0) / 2.0)
    arcs = [
        ((w - r, 0), (w - k, k), (w, r)),
        ((w, h - r), (w - k, h - k), (w - r, h)),
        ((r, h), (k, h - k), (0, h - r)),
        ((0, r), (k, k), (r, 0)),
    ]
    for p1, pm, p2 in arcs:
        a = pcbnew.PCB_SHAPE(board)
        a.SetShape(pcbnew.SHAPE_T_ARC)
        a.SetLayer(pcbnew.Edge_Cuts)
        a.SetWidth(mm(0.15))
        a.SetArcGeometry(pt(*p1), pt(*pm), pt(*p2))
        board.Add(a)


def add_silk_text(board, text, x, y, size=1.2, thickness=0.18, angle=0, layer=pcbnew.F_SilkS):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(text)
    t.SetPosition(pt(x, y))
    t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
    t.SetTextThickness(mm(thickness))
    t.SetTextAngle(pcbnew.EDA_ANGLE(angle, pcbnew.DEGREES_T))
    board.Add(t)


def get_placement():
    """Returns dict: ref -> (x_mm, y_mm, angle_deg, hide_val)"""
    pos = {}

    # 4 corner M3 mounting holes
    pos["H1"] = (5.5, 5.5, 0, True)
    pos["H2"] = (BOARD_W - 5.5, 5.5, 0, True)
    pos["H3"] = (5.5, BOARD_H - 5.5, 0, True)
    pos["H4"] = (BOARD_W - 5.5, BOARD_H - 5.5, 0, True)

    # Top row: Channels 1..8 (J1..J8) along top edge, wire entry UP (angle=180)
    # Terminal pad 1 is at (0,0), pad 2 at (5.08,0). With angle=180, pad 1 is at x, pad 2 at x-5.08.
    # Let's place x so terminals are neatly centered at x_c = 22 + i*14.5
    for i in range(8):
        ch = i + 1
        xc = 24.0 + i * 14.2
        pos[f"J{ch}"] = (xc + 2.54, 6.2, 180, True)       # Pin 1 (+12V) at xc+2.54, Pin 2 (DRAIN) at xc-2.54
        pos[f"F{ch + 1}"] = (xc + 2.8, 15.0, 90, True)    # 1.5A PTC right under Pin 1
        pos[f"Q{ch}"] = (xc - 2.8, 16.0, 90, True)        # AO3400A right under Pin 2
        pos[f"R{ch}"] = (xc - 2.8, 22.0, 0, True)         # 100R gate resistor
        pos[f"R{ch + 16}"] = (xc + 2.8, 22.0, 0, True)    # 10k gate pull-down

    # Bottom row: Channels 9..16 (J9..J16) along bottom edge, wire entry DOWN (angle=0)
    for i in range(8):
        ch = i + 9
        xc = 24.0 + i * 14.2
        pos[f"J{ch}"] = (xc - 2.54, BOARD_H - 6.2, 0, True)   # Pin 1 (+12V) at xc-2.54, Pin 2 (DRAIN) at xc+2.54
        pos[f"F{ch + 1}"] = (xc - 2.8, BOARD_H - 15.0, 90, True)
        pos[f"Q{ch}"] = (xc + 2.8, BOARD_H - 16.0, 270, True)
        pos[f"R{ch}"] = (xc + 2.8, BOARD_H - 22.0, 0, True)
        pos[f"R{ch + 16}"] = (xc - 2.8, BOARD_H - 22.0, 0, True)

    # Left edge: Sensor terminals (wire entry facing LEFT, angle=270? Let's check:
    # MKDS-1,5-3-5.08 has wire entry at +Y. Rotating 270 deg CW (= -90 deg, or +90 CCW in KiCad)
    # In KiCad, positive rotation is CCW: (0, +4.6) rotated +90 becomes (+4.6, 0)? Wait:
    # KiCad Y points DOWN. CCW rotation of vector (0, +1) [down] by -90 deg = (-1, 0) [left],
    # by +90 deg = (+1, 0) [right]! Let's verify: (x', y') = (x cos a + y sin a, -x sin a + y cos a)
    # For a = +90: (0, +4.6) -> (+4.6, 0) [RIGHT]. For a = -90 (270): (0, +4.6) -> (-4.6, 0) [LEFT]!
    # So LEFT edge needs angle = 270, RIGHT edge needs angle = 90!
    pos["J18"] = (6.2, 24.0, 270, True)   # ALT_IR_SENSOR (3-pin)
    pos["J19"] = (6.2, 46.0, 270, True)   # UST_IR_SENSOR (3-pin)
    pos["J20"] = (6.2, 68.0, 270, True)   # LDR_SENSOR (2-pin)

    # Sensor RC filters right behind J18, J19, J20
    pos["R34"] = (16.5, 29.0, 0, True)
    pos["R35"] = (16.5, 25.5, 0, True)
    pos["C8"]  = (16.5, 32.5, 0, True)

    pos["R36"] = (16.5, 51.0, 0, True)
    pos["R37"] = (16.5, 47.5, 0, True)
    pos["C9"]  = (16.5, 54.5, 0, True)

    pos["R38"] = (16.5, 68.0, 0, True)
    pos["C10"] = (16.5, 71.5, 0, True)

    # Arduino Nano A1 (horizontal in center-left, angle=90 -> pads run left-to-right, USB on right or left)
    # Pad 1 at (0,0), Pad 15 at (0, 35.56), Pad 30 at (15.24, 0).
    # With angle=90: (x, y) -> (y, -x). So Pad 1 at (cx, cy), Pad 15 at (cx+35.56, cy), Pad 30 at (cx, cy-15.24).
    # USB is at local y=-4.08 -> world x = cx - 4.08 (facing LEFT!).
    pos["A1"] = (32.0, 57.5, 90, True)    # occupies x=[28..74], y=[41..59]

    # PCA9685PW U1 right in the center!
    pos["U1"] = (87.0, 50.0, 0, True)
    pos["C1"] = (87.0, 41.5, 0, True)
    pos["R42"] = (79.5, 44.0, 90, True)   # SDA pullup
    pos["R43"] = (79.5, 47.5, 90, True)   # SCL pullup
    pos["R44"] = (79.5, 52.5, 90, True)   # ~OE pullup

    # 3x Trimpots RV1, RV2, RV3 (Bourns 3296W) in neat row
    pos["RV1"] = (107.0, 35.0, 0, True)   # HIZ
    pos["RV2"] = (117.0, 35.0, 0, True)   # SURE
    pos["RV3"] = (127.0, 35.0, 0, True)   # PARLAKLIK

    # Mode / Test push button SW1
    pos["SW1"] = (106.0, 47.5, 0, True)

    # 4 Status LEDs + series resistors in neat row
    pos["D3"]  = (103.0, 62.0, 0, True)   # 5V PWR (Green)
    pos["R33"] = (103.0, 66.0, 0, True)
    pos["D4"]  = (109.0, 62.0, 0, True)   # STAT (Blue)
    pos["R39"] = (109.0, 66.0, 0, True)
    pos["D5"]  = (115.0, 62.0, 0, True)   # ALT IR (Red)
    pos["R40"] = (115.0, 66.0, 0, True)
    pos["D6"]  = (121.0, 62.0, 0, True)   # UST IR (Red)
    pos["R41"] = (121.0, 66.0, 0, True)

    # Power section on the RIGHT side
    # J17 (12V 20A IN, MKDS-3-2-5.08) wire entry facing RIGHT (angle=90)
    pos["J17"] = (BOARD_W - 6.8, 52.5, 90, True)
    # F1 (20A ATO Fuse) vertical right next to J17
    pos["F1"]  = (146.5, 31.0, 90, True)
    # D1 (SMBJ15A TVS)
    pos["D1"]  = (136.0, 26.0, 0, True)
    # C5, C6 (470uF/25V electrolytic bulk caps) & C7 (100nF)
    pos["C5"]  = (142.0, 66.0, 0, True)
    pos["C6"]  = (142.0, 78.0, 0, True)
    pos["C7"]  = (136.0, 47.0, 0, True)
    # U2 (R-78E5.0-0.5 Buck), C2, D2 (SS14), C3, C4
    pos["U2"]  = (130.0, 56.0, 90, True)
    pos["C2"]  = (136.0, 51.0, 0, True)
    pos["D2"]  = (130.0, 66.0, 180, True)
    pos["C3"]  = (130.0, 72.0, 0, True)
    pos["C4"]  = (125.0, 72.0, 0, True)

    return pos


def add_zone(board, net_code, layer, poly_pts, priority=0, clearance=0.25, min_thick=0.25):
    z = pcbnew.ZONE(board)
    z.SetNetCode(net_code)
    z.SetLayer(layer)
    z.SetAssignedPriority(priority)
    z.SetLocalClearance(mm(clearance))
    z.SetMinThickness(mm(min_thick))
    z.SetThermalReliefGap(mm(0.3))
    z.SetThermalReliefSpokeWidth(mm(0.5))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    outline = z.Outline()
    outline.NewOutline()
    for x, y in poly_pts:
        outline.Append(mm(x), mm(y))
    board.Add(z)
    return z


def build_pcb():
    comps, nets = parse_netlist(NET_PATH)
    placement = get_placement()

    missing = set(comps.keys()) - set(placement.keys())
    if missing:
        raise RuntimeError(f"Unplaced components: {sorted(missing)}")

    board = pcbnew.BOARD()
    ds = board.GetDesignSettings()
    ds.m_CopperEdgeClearance = mm(0.5)
    ds.m_MinClearance = mm(0.2)
    ds.m_TrackMinWidth = mm(0.2)
    ds.m_ViasMinSize = mm(0.6)
    ds.m_ViasMinAnnularWidth = mm(0.15)
    ds.m_HoleClearance = mm(0.25)
    ds.m_HoleToHoleMin = mm(0.25)

    # Board outline
    add_rounded_outline(board, BOARD_W, BOARD_H, CORNER_R)

    # Create nets
    net_map = {}
    for net_name in sorted(nets.keys()):
        ni = pcbnew.NETINFO_ITEM(board, net_name)
        board.Add(ni)
        net_map[net_name] = ni

    # Configure default netclass (KiCad 7 API)
    nc_def = board.GetDesignSettings().m_NetSettings.m_DefaultNetClass
    nc_def.SetTrackWidth(mm(0.35))
    nc_def.SetClearance(mm(0.2))
    nc_def.SetViaDiameter(mm(0.7))
    nc_def.SetViaDrill(mm(0.35))

    # Place footprints
    fp_map = {}
    for ref, info in sorted(comps.items()):
        lib_name, fp_name = info["fp"].split(":", 1)
        fp = pcbnew.FootprintLoad(os.path.join(FP_BASE, f"{lib_name}.pretty"), fp_name)
        if fp is None:
            raise RuntimeError(f"Failed to load footprint {info['fp']} for {ref}")
        x, y, ang, hide_val = placement[ref]
        fp.SetReference(ref)
        fp.SetValue(info["val"])
        fp.SetPosition(pt(x, y))
        fp.SetOrientation(pcbnew.EDA_ANGLE(ang, pcbnew.DEGREES_T))
        fp.Value().SetVisible(not hide_val)
        fp.Reference().SetTextSize(pcbnew.VECTOR2I(mm(0.9), mm(0.9)))
        fp.Reference().SetTextThickness(mm(0.15))
        board.Add(fp)
        fp_map[ref] = fp

    # Connect pads to nets
    for net_name, nodes in nets.items():
        ni = net_map[net_name]
        for ref, pin in nodes:
            fp = fp_map[ref]
            matched = False
            for pad in fp.Pads():
                if pad.GetNumber() == str(pin):
                    pad.SetNet(ni)
                    matched = True
            if not matched:
                raise RuntimeError(f"Pad {pin} not found on {ref} ({comps[ref]['fp']})")

    # Silkscreen labels
    add_silk_text(board, "AKILLI MERDIVEN 16CH v1.0", 52.0, 32.5, size=1.6, thickness=0.25)
    add_silk_text(board, "12V 20A IN", 145.5, 42.5, size=1.1, thickness=0.18)
    add_silk_text(board, "20A FUSE", 144.0, 17.5, size=1.0, thickness=0.15)
    add_silk_text(board, "ALT IR", 14.5, 19.5, size=1.0, thickness=0.16)
    add_silk_text(board, "UST IR", 14.5, 41.5, size=1.0, thickness=0.16)
    add_silk_text(board, "LDR", 14.5, 62.0, size=1.0, thickness=0.16)
    add_silk_text(board, "HIZ", 104.5, 29.5, size=1.0, thickness=0.15)
    add_silk_text(board, "SURE", 114.5, 29.5, size=1.0, thickness=0.15)
    add_silk_text(board, "PARL", 124.5, 29.5, size=1.0, thickness=0.15)
    add_silk_text(board, "MOD/TEST", 109.0, 56.0, size=0.95, thickness=0.15)
    add_silk_text(board, "5V ST BT TP", 112.0, 59.5, size=0.9, thickness=0.15)
    for i in range(8):
        xc = 24.0 + i * 14.2
        add_silk_text(board, f"CH{i+1}", xc, 12.2, size=1.0, thickness=0.16)
        add_silk_text(board, f"CH{i+9}", xc, BOARD_H - 12.2, size=1.0, thickness=0.16)

    # Save unrouted board and export Specctra DSN
    pcbnew.SaveBoard(PCB_PRE, board)
    if not pcbnew.ExportSpecctraDSN(board, DSN_PATH):
        raise RuntimeError("ExportSpecctraDSN failed")
    print(f"Exported DSN -> {DSN_PATH}")

    # Run Freerouting headless
    cmd = ["java", "-jar", FREEROUTING_JAR, "-de", DSN_PATH, "-do", SES_PATH, "-mp", "30"]
    print("Running Freerouting:", " ".join(cmd))
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if res.returncode != 0 or not os.path.exists(SES_PATH):
        print("STDOUT:", res.stdout[-1500:])
        print("STDERR:", res.stderr[-1500:])
        raise RuntimeError(f"Freerouting failed (rc={res.returncode})")
    print("Freerouting completed successfully!")

    # Import routed SES back into board
    if not pcbnew.ImportSpecctraSES(board, SES_PATH):
        raise RuntimeError("ImportSpecctraSES failed")

    # Add copper pours:
    # 1. Full B.Cu GND plane
    gnd_code = net_map["GND"].GetNetCode()
    v12_code = net_map["+12V"].GetNetCode()
    m = 0.8
    add_zone(board, gnd_code, pcbnew.B_Cu,
             [(m, m), (BOARD_W - m, m), (BOARD_W - m, BOARD_H - m), (m, BOARD_H - m)],
             priority=0, clearance=0.25)

    # 2. High-current +12V top-layer pours along top channel bus, bottom channel bus, and right feed
    add_zone(board, v12_code, pcbnew.F_Cu,
             [(18.0, 12.5), (154.0, 12.5), (154.0, 21.0), (18.0, 21.0)],
             priority=1, clearance=0.3)
    add_zone(board, v12_code, pcbnew.F_Cu,
             [(18.0, BOARD_H - 21.0), (154.0, BOARD_H - 21.0),
              (154.0, BOARD_H - 12.5), (18.0, BOARD_H - 12.5)],
             priority=1, clearance=0.3)
    add_zone(board, v12_code, pcbnew.F_Cu,
             [(133.0, 12.5), (154.0, 12.5), (154.0, BOARD_H - 12.5), (133.0, BOARD_H - 12.5)],
             priority=1, clearance=0.3)

    # Fill all copper zones
    filler = pcbnew.ZONE_FILLER(board)
    filler.Fill(board.Zones())

    pcbnew.SaveBoard(PCB_OUT, board)
    print(f"Saved routed PCB -> {PCB_OUT}")


if __name__ == "__main__":
    build_pcb()
