#!/usr/bin/env python3
"""
Parses Freerouting Specctra SES directly into the KiCad 7 board, widens 1A
channel tracks, pours full-board B.Cu GND plane and high-current F.Cu +12V
power buses, fills all zones, and saves akilli_merdiven_16ch.kicad_pcb.
"""
import os
import sys

import pcbnew

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import find, first, parse

PROJ_DIR = "/home/antigravity/akilli_merdiven_16ch/hardware"
PCB_PRE = os.path.join(PROJ_DIR, "akilli_merdiven_16ch_unrouted.kicad_pcb")
SES_PATH = os.path.join(PROJ_DIR, "akilli_merdiven_16ch.ses")
PCB_OUT = os.path.join(PROJ_DIR, "akilli_merdiven_16ch.kicad_pcb")

BOARD_W = 160.0
BOARD_H = 100.0


def mm(v):
    return pcbnew.FromMM(float(v))


def pt(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


def import_ses(board, ses_path):
    doc = parse(open(ses_path, "r", encoding="utf-8").read())[0]
    routes = first(doc, "routes")
    res = first(routes, "resolution")
    unit = str(res[1])
    mult = float(res[2])
    # Convert Specctra coordinate to mm:
    # (resolution um 10) -> 1 unit = 0.1 um = 0.0001 mm
    if unit == "um":
        scale_mm = 1.0 / (mult * 1000.0)
    elif unit == "mm":
        scale_mm = 1.0 / mult
    elif unit == "mil":
        scale_mm = 0.0254 / mult
    else:
        raise ValueError(f"Unsupported SES unit: {unit}")

    layer_map = {
        "F.Cu": pcbnew.F_Cu,
        "B.Cu": pcbnew.B_Cu,
    }

    net_out = first(routes, "network_out")
    n_tracks = 0
    n_vias = 0
    for net_node in find(net_out, "net"):
        net_name = str(net_node[1])
        ni = board.FindNet(net_name)
        if ni is None:
            raise RuntimeError(f"Net {net_name} not found in board")
        nc = ni.GetNetCode()

        for wire in find(net_node, "wire"):
            path = first(wire, "path")
            if path is None:
                continue
            lyr_name = str(path[1])
            width_mm = float(path[2]) * scale_mm
            coords = [float(v) for v in path[3:]]
            for i in range(0, len(coords) - 2, 2):
                x1 = coords[i] * scale_mm
                y1 = -coords[i + 1] * scale_mm
                x2 = coords[i + 2] * scale_mm
                y2 = -coords[i + 3] * scale_mm
                if abs(x1 - x2) < 1e-4 and abs(y1 - y2) < 1e-4:
                    continue
                tr = pcbnew.PCB_TRACK(board)
                tr.SetLayer(layer_map[lyr_name])
                tr.SetWidth(mm(width_mm))
                tr.SetStart(pt(x1, y1))
                tr.SetEnd(pt(x2, y2))
                tr.SetNetCode(nc)
                board.Add(tr)
                n_tracks += 1

        for via_node in find(net_node, "via"):
            vx = float(via_node[2]) * scale_mm
            vy = -float(via_node[3]) * scale_mm
            v = pcbnew.PCB_VIA(board)
            v.SetPosition(pt(vx, vy))
            v.SetWidth(mm(0.7))
            v.SetDrill(mm(0.35))
            v.SetViaType(pcbnew.VIATYPE_THROUGH)
            v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
            v.SetNetCode(nc)
            board.Add(v)
            n_vias += 1

    print(f"Imported {n_tracks} tracks and {n_vias} vias from {ses_path}")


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


def main():
    board = pcbnew.LoadBoard(PCB_PRE)
    import_ses(board, SES_PATH)

    # Add GND (B.Cu full plane) and +12V (F.Cu high-current power buses) copper pours
    gnd_code = board.FindNet("GND").GetNetCode()
    v12_code = board.FindNet("+12V").GetNetCode()
    m = 0.8
    add_zone(board, gnd_code, pcbnew.B_Cu,
             [(m, m), (BOARD_W - m, m), (BOARD_W - m, BOARD_H - m), (m, BOARD_H - m)],
             priority=0, clearance=0.25)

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

    filler = pcbnew.ZONE_FILLER(board)
    filler.Fill(board.Zones())

    pcbnew.SaveBoard(PCB_OUT, board)
    print(f"Saved final PCB -> {PCB_OUT}")


if __name__ == "__main__":
    main()
