#!/usr/bin/env python3
"""
Generates a complete, ERC-clean KiCad 7 schematic (.kicad_sch) and project
files for the 16-Channel Smart Stair Lighting Controller (Arduino Nano + PCA9685).
"""
import copy
import json
import math
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import Sym, dump, find, first, parse

PROJ_DIR = "/home/antigravity/akilli_merdiven_16ch/hardware"
SYM_DIR = "/usr/share/kicad/symbols"
PROJ_NAME = "akilli_merdiven_16ch"


def uid():
    return str(uuid.uuid4())


class LibLoader:
    """Loads KiCad 7 symbols and flattens (extends ...) inheritance for embedding."""

    def __init__(self):
        self.files = {}
        self.embedded = {}
        self.pin_cache = {}

    def _load_file(self, lib):
        if lib not in self.files:
            path = os.path.join(SYM_DIR, f"{lib}.kicad_sym")
            with open(path, "r", encoding="utf-8") as f:
                self.files[lib] = parse(f.read())[0]
        return self.files[lib]

    def _find_sym(self, lib, name):
        root = self._load_file(lib)
        for s in find(root, "symbol"):
            if s[1] == name:
                return s
        raise KeyError(f"Symbol {lib}:{name} not found")

    def get(self, lib, name):
        key = f"{lib}:{name}"
        if key in self.embedded:
            return key
        raw = copy.deepcopy(self._find_sym(lib, name))
        ext = first(raw, "extends")
        if ext:
            parent_name = ext[1]
            parent = copy.deepcopy(self._find_sym(lib, parent_name))
            # Merge properties from child over parent, inherit graphics/pins from parent
            child_props = {p[1]: p for p in find(raw, "property")}
            merged = [Sym("symbol"), key]
            for item in parent[2:]:
                if isinstance(item, list) and item[0] == "property":
                    pname = item[1]
                    merged.append(child_props.get(pname, item))
                elif isinstance(item, list) and item[0] == "symbol":
                    sub = copy.deepcopy(item)
                    sub[1] = sub[1].replace(parent_name, name, 1)
                    merged.append(sub)
                else:
                    merged.append(item)
            sym = merged
        else:
            raw[1] = key
            sym = raw
        self.embedded[key] = sym
        # Extract pin local coordinates (KiCad sym Y is up; schematic Y is down -> negate Y)
        pins = {}

        def walk(n):
            for x in n:
                if isinstance(x, list) and x:
                    if x[0] == "pin":
                        at = first(x, "at")
                        num = first(x, "number")[1]
                        pins[num] = (float(at[1]), float(at[2]))
                    else:
                        walk(x)

        walk(sym)
        self.pin_cache[key] = pins
        return key

    def pin_pos(self, key, pin_num, sx, sy, angle=0, mirror=None):
        px, py = self.pin_cache[key][str(pin_num)]
        # In KiCad symbol space, Y points up. Mirroring/rotating happens in symbol space,
        # then Y is negated to schematic space.
        if mirror == "x":
            py = -py
        elif mirror == "y":
            px = -px
        rad = math.radians(angle)
        rx = px * math.cos(rad) - py * math.sin(rad)
        ry = px * math.sin(rad) + py * math.cos(rad)
        return (round(sx + rx, 4), round(sy - ry, 4))


class Schematic:
    def __init__(self):
        self.loader = LibLoader()
        self.root_uuid = uid()
        self.elements = []
        self.pwr_idx = 1

    def wire(self, x1, y1, x2, y2):
        if abs(x1 - x2) < 1e-4 and abs(y1 - y2) < 1e-4:
            return
        self.elements.append([
            Sym("wire"),
            [Sym("pts"), [Sym("xy"), x1, y1], [Sym("xy"), x2, y2]],
            [Sym("stroke"), [Sym("width"), 0], [Sym("type"), Sym("default")]],
            [Sym("uuid"), uid()],
        ])

    def junction(self, x, y):
        self.elements.append([
            Sym("junction"), [Sym("at"), x, y],
            [Sym("diameter"), 0], [Sym("color"), 0, 0, 0, 0],
            [Sym("uuid"), uid()],
        ])

    def no_connect(self, x, y):
        self.elements.append([
            Sym("no_connect"), [Sym("at"), x, y],
            [Sym("uuid"), uid()],
        ])

    def label(self, name, x, y, angle=0, justify="left"):
        self.elements.append([
            Sym("label"), name, [Sym("at"), x, y, angle],
            [Sym("fields_autoplaced")],
            [Sym("effects"), [Sym("font"), [Sym("size"), 1.27, 1.27]],
             [Sym("justify"), Sym(justify), Sym("bottom")]],
            [Sym("uuid"), uid()],
        ])

    def text(self, s, x, y, size=2.2, bold=True):
        font = [Sym("font"), [Sym("size"), size, size]]
        if bold:
            font.append(Sym("bold"))
        self.elements.append([
            Sym("text"), s,
            [Sym("at"), x, y, 0],
            [Sym("effects"), font, [Sym("justify"), Sym("left"), Sym("bottom")]],
            [Sym("uuid"), uid()],
        ])

    def rect(self, x1, y1, x2, y2):
        # Use 4 polyline/graphic lines? In KiCad 7 sch, use polyline with stroke
        pts = [Sym("pts"),
               [Sym("xy"), x1, y1], [Sym("xy"), x2, y1],
               [Sym("xy"), x2, y2], [Sym("xy"), x1, y2],
               [Sym("xy"), x1, y1]]
        self.elements.append([
            Sym("polyline"), pts,
            [Sym("stroke"), [Sym("width"), 0.25], [Sym("type"), Sym("dash")],
             [Sym("color"), 90, 110, 140, 1]],
            [Sym("uuid"), uid()],
        ])

    def add_sym(self, lib, name, ref, val, x, y, angle=0, mirror=None,
                fp="", in_bom="yes", on_board="yes", hide_ref=False, hide_val=False,
                ref_off=(0, -3.5), val_off=(0, 3.5)):
        key = self.loader.get(lib, name)
        at = [Sym("at"), x, y, angle]
        node = [
            Sym("symbol"), [Sym("lib_id"), key], at,
        ]
        if mirror:
            node.append([Sym("mirror"), Sym(mirror)])
        node.extend([
            [Sym("unit"), 1],
            [Sym("in_bom"), Sym(in_bom)],
            [Sym("on_board"), Sym(on_board)],
            [Sym("dnp"), Sym("no")],
            [Sym("uuid"), uid()],
        ])

        def prop(pname, pval, px, py, hide=False):
            eff = [Sym("effects"), [Sym("font"), [Sym("size"), 1.27, 1.27]]]
            if hide:
                eff.append(Sym("hide"))
            return [Sym("property"), pname, pval, [Sym("at"), px, py, 0], eff]

        node.append(prop("Reference", ref, round(x + ref_off[0], 2), round(y + ref_off[1], 2), hide_ref))
        node.append(prop("Value", val, round(x + val_off[0], 2), round(y + val_off[1], 2), hide_val))
        node.append(prop("Footprint", fp, x, y, True))
        node.append(prop("Datasheet", "~", x, y, True))

        for pnum in sorted(self.loader.pin_cache[key].keys()):
            node.append([Sym("pin"), pnum, [Sym("uuid"), uid()]])

        node.append([
            Sym("instances"),
            [Sym("project"), PROJ_NAME,
             [Sym("path"), f"/{self.root_uuid}",
              [Sym("reference"), ref], [Sym("unit"), 1]]]
        ])
        self.elements.append(node)
        return lambda p: self.loader.pin_pos(key, p, x, y, angle, mirror)

    def power(self, name, x, y, angle=0):
        ref = f"#PWR{self.pwr_idx:03d}"
        self.pwr_idx += 1
        return self.add_sym("power", name, ref, name, x, y, angle=angle,
                            in_bom="yes", on_board="yes", hide_ref=True,
                            hide_val=False, val_off=(0, -2.5 if name != "GND" else 3.2))

    def pwr_flag(self, x, y):
        ref = f"#FLG{self.pwr_idx:03d}"
        self.pwr_idx += 1
        return self.add_sym("power", "PWR_FLAG", ref, "PWR_FLAG", x, y, angle=0,
                            in_bom="yes", on_board="yes", hide_ref=True, hide_val=False,
                            val_off=(0, -2.0))

    def build(self):
        lib_syms = [Sym("lib_symbols")] + list(self.loader.embedded.values())
        doc = [
            Sym("kicad_sch"),
            [Sym("version"), 20230121],
            [Sym("generator"), "akilli_merdiven_gen"],
            [Sym("uuid"), self.root_uuid],
            [Sym("paper"), "A3"],
            [Sym("title_block"),
             [Sym("title"), "16 Kanalli Akilli Merdiven Aydinlatma Kontrol Karti"],
             [Sym("date"), "2026-12-25"],
             [Sym("rev"), "v1.0"],
             [Sym("company"), "Arduino Nano + PCA9685 + 16x 1A MOSFET"],
             [Sym("comment"), 1, "Giris: 12V DC 20A | Cikis: 16x 12V 1A PWM (1.5A PTC Korumali)"],
             [Sym("comment"), 2, "Sensorler: Alt IR (D2), Ust IR (D3), LDR (A0) | Ayar: RV1-RV3, SW1"]],
            lib_syms,
        ]
        doc.extend(self.elements)
        doc.append([
            Sym("sheet_instances"),
            [Sym("path"), "/", [Sym("page"), "1"]],
        ])
        return dump(doc)


def generate():
    os.makedirs(PROJ_DIR, exist_ok=True)
    sch = Schematic()

    # =========================================================================
    # 1. GÜÇ KATI (Power Input 12V 20A + Fuse + TVS + Bulk Caps + 5V Buck)
    # =========================================================================
    sch.rect(14, 14, 152, 108)
    sch.text("1. GUC KATI (12V 20A GIRIS, KORUMA VE 5V BUCK REGULATOR)", 17, 20, size=2.0)

    # J17 (12V DC main input)
    jpwr = sch.add_sym("Connector", "Screw_Terminal_01x02", "J17", "12V_20A_IN",
                       28, 42, angle=180,
                       fp="TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-3-2-5.08_1x02_P5.08mm_Horizontal",
                       ref_off=(-5, -4), val_off=(-5, 6))
    p1 = jpwr(1)  # +12V_RAW
    p2 = jpwr(2)  # GND

    # Fuse F1 (20A ATO Blade) horizontal (angle=90)
    f1 = sch.add_sym("Device", "Fuse", "F1", "20A_ATO", 48, p1[1], angle=90,
                     fp="Fuse:Fuseholder_Blade_ATO_Littelfuse_Pudenz_2_Pin",
                     ref_off=(0, -3.5), val_off=(0, 4.0))
    sch.wire(p1[0], p1[1], f1(1)[0], f1(1)[1])

    # +12V bus rail after fuse
    v12_y = f1(2)[1]
    gnd_y = 80.0
    sch.wire(p2[0], p2[1], p2[0] + 4, p2[1])
    sch.wire(p2[0] + 4, p2[1], p2[0] + 4, gnd_y)
    sch.wire(p2[0] + 4, gnd_y, 144, gnd_y)
    sch.power("GND", 42, gnd_y)
    sch.junction(42, gnd_y)
    sch.pwr_flag(42, gnd_y + 5.08)
    sch.wire(42, gnd_y, 42, gnd_y + 5.08)

    # +12V rail from F1(2) to U2(IN)
    sch.wire(f1(2)[0], v12_y, 100, v12_y)
    sch.power("+12V", 60, v12_y - 5.08)
    sch.wire(60, v12_y, 60, v12_y - 5.08)
    sch.junction(60, v12_y)
    sch.pwr_flag(66, v12_y - 5.08)
    sch.wire(66, v12_y, 66, v12_y - 5.08)
    sch.junction(66, v12_y)

    # D1 TVS SMBJ15A across +12V and GND
    d1 = sch.add_sym("Device", "D_TVS", "D1", "SMBJ15A", 64, 60, angle=90,
                     fp="Diode_SMD:D_SMB", ref_off=(4.5, -1.5), val_off=(4.5, 1.5))
    sch.wire(64, v12_y, d1(2)[0], d1(2)[1])
    sch.junction(64, v12_y)
    sch.wire(d1(1)[0], d1(1)[1], 64, gnd_y)
    sch.junction(64, gnd_y)

    # Bulk capacitors C5, C6 (470uF 25V) and C7 (100nF)
    for cx, ref, val, sym, fp in [
        (76, "C5", "470uF/25V", "C_Polarized", "Capacitor_THT:CP_Radial_D10.0mm_P5.00mm"),
        (86, "C6", "470uF/25V", "C_Polarized", "Capacitor_THT:CP_Radial_D10.0mm_P5.00mm"),
        (94, "C7", "100nF", "C", "Capacitor_SMD:C_0805_2012Metric"),
    ]:
        c = sch.add_sym("Device", sym, ref, val, cx, 60, angle=0, fp=fp,
                        ref_off=(3.5, -1.5), val_off=(3.5, 1.5))
        sch.wire(cx, v12_y, c(1)[0], c(1)[1])
        sch.junction(cx, v12_y)
        sch.wire(c(2)[0], c(2)[1], cx, gnd_y)
        sch.junction(cx, gnd_y)

    # U2 R-78E5.0-0.5 Switching Buck Regulator (12V -> 5V)
    u2 = sch.add_sym("Regulator_Switching", "R-78E5.0-0.5", "U2", "R-78E5.0-0.5",
                     112, v12_y, angle=0,
                     fp="Converter_DCDC:Converter_DCDC_RECOM_R-78E-0.5_THT",
                     ref_off=(0, -6.5), val_off=(0, -4.0))
    sch.wire(100, v12_y, u2(1)[0], u2(1)[1])
    sch.wire(u2(2)[0], u2(2)[1], u2(2)[0], gnd_y)
    sch.junction(u2(2)[0], gnd_y)

    # Input 10uF C2
    c2 = sch.add_sym("Device", "C", "C2", "10uF", 102, 60, angle=0,
                     fp="Capacitor_SMD:C_0805_2012Metric", ref_off=(2.8, -1.5), val_off=(2.8, 1.5))
    sch.wire(102, v12_y, c2(1)[0], c2(1)[1])
    sch.junction(102, v12_y)
    sch.wire(c2(2)[0], c2(2)[1], 102, gnd_y)
    sch.junction(102, gnd_y)

    # D2 SS14 Schottky backfeed protection from U2 OUT to +5V
    d2 = sch.add_sym("Device", "D_Schottky", "D2", "SS14", 126, v12_y, angle=180,
                     fp="Diode_SMD:D_SMA", ref_off=(0, -3.8), val_off=(0, 3.8))
    sch.wire(u2(3)[0], u2(3)[1], d2(2)[0], d2(2)[1])

    # +5V rail
    sch.wire(d2(1)[0], v12_y, 146, v12_y)
    sch.power("+5V", 136, v12_y - 5.08)
    sch.wire(136, v12_y, 136, v12_y - 5.08)
    sch.junction(136, v12_y)
    sch.pwr_flag(142, v12_y - 5.08)
    sch.wire(142, v12_y, 142, v12_y - 5.08)
    sch.junction(142, v12_y)

    # C3 (10uF), C4 (100nF), Power LED D3 + R33
    c3 = sch.add_sym("Device", "C", "C3", "10uF", 132, 60, angle=0,
                     fp="Capacitor_SMD:C_0805_2012Metric", ref_off=(2.5, -1.5), val_off=(2.5, 1.5))
    sch.wire(132, v12_y, c3(1)[0], c3(1)[1])
    sch.junction(132, v12_y)
    sch.wire(c3(2)[0], c3(2)[1], 132, gnd_y)
    sch.junction(132, gnd_y)

    c4 = sch.add_sym("Device", "C", "C4", "100nF", 140, 60, angle=0,
                     fp="Capacitor_SMD:C_0805_2012Metric", ref_off=(2.5, -1.5), val_off=(2.5, 1.5))
    sch.wire(140, v12_y, c4(1)[0], c4(1)[1])
    sch.junction(140, v12_y)
    sch.wire(c4(2)[0], c4(2)[1], 140, gnd_y)
    sch.junction(140, gnd_y)

    rpwr = sch.add_sym("Device", "R", "R33", "1k", 146, 54, angle=0,
                       fp="Resistor_SMD:R_0805_2012Metric", ref_off=(2.5, -1.2), val_off=(2.5, 1.2))
    dpwr = sch.add_sym("Device", "LED", "D3", "YESIL_5V", 146, 68, angle=270,
                       fp="LED_SMD:LED_0805_2012Metric", ref_off=(3.0, -1.2), val_off=(3.0, 1.2))
    sch.wire(146, v12_y, rpwr(1)[0], rpwr(1)[1])
    sch.wire(rpwr(2)[0], rpwr(2)[1], dpwr(2)[0], dpwr(2)[1])
    sch.wire(dpwr(1)[0], dpwr(1)[1], 146, gnd_y)
    sch.wire(144, gnd_y, 146, gnd_y)

    # =========================================================================
    # 2. KONTROL KATI (Arduino Nano v3 + IR Sensörler + LDR + Trimpot + Buton)
    # =========================================================================
    sch.rect(14, 114, 152, 282)
    sch.text("2. KONTROL KATI (ARDUINO NANO v3, SENSORLER VE AYARLAR)", 17, 120, size=2.0)

    # Arduino Nano v3
    nano = sch.add_sym("MCU_Module", "Arduino_Nano_v3.x", "A1", "Arduino_Nano_v3",
                       82, 165, angle=0, fp="Module:Arduino_Nano",
                       ref_off=(-8, -28), val_off=(4, -28))

    # Power pins on Nano
    sch.power("+5V", nano(27)[0], nano(27)[1] - 5.08)
    sch.wire(nano(27)[0], nano(27)[1], nano(27)[0], nano(27)[1] - 5.08)
    sch.wire(nano(4)[0], nano(4)[1], nano(4)[0], nano(4)[1] + 5.08)
    sch.wire(nano(29)[0], nano(29)[1], nano(29)[0], nano(29)[1] + 5.08)
    sch.wire(nano(4)[0], nano(4)[1] + 5.08, nano(29)[0], nano(29)[1] + 5.08)
    sch.power("GND", nano(4)[0], nano(4)[1] + 5.08)
    sch.junction(nano(4)[0], nano(4)[1] + 5.08)

    # No-connect unused Nano pins
    for unused_p in [1, 2, 3, 12, 13, 14, 15, 16, 17, 18, 25, 26, 28, 30]:
        px, py = nano(unused_p)
        sch.no_connect(px, py)

    # Connected left-side Nano pins (D2..D8 -> pins 5..11)
    left_nets = {
        5: "SENS_BOT",
        6: "SENS_TOP",
        7: "BTN_MODE",
        8: "LED_STAT",
        9: "LED_BOT",
        10: "LED_TOP",
        11: "PCA_OE",
    }
    for pnum, net in left_nets.items():
        px, py = nano(pnum)
        sch.wire(px, py, px - 10.16, py)
        sch.label(net, px - 10.16, py, angle=180, justify="right")

    # Connected right-side Nano pins (A0..A5 -> pins 19..24)
    right_nets = {
        19: "LDR_IN",
        20: "POT_SPD",
        21: "POT_HOLD",
        22: "POT_BRT",
        23: "SDA",
        24: "SCL",
    }
    for pnum, net in right_nets.items():
        px, py = nano(pnum)
        sch.wire(px, py, px + 10.16, py)
        sch.label(net, px + 10.16, py, angle=0, justify="left")

    # --- Alt & Üst IR Sensör Girişleri + RC Filtreler ---
    for idx, (sy, jref, jval, net, r1ref, r2ref, cref) in enumerate([
        (216, "J18", "ALT_IR_SENSOR", "SENS_BOT", "R34", "R35", "C8"),
        (246, "J19", "UST_IR_SENSOR", "SENS_TOP", "R36", "R37", "C9"),
    ]):
        js = sch.add_sym("Connector", "Screw_Terminal_01x03", jref, jval,
                         26, sy, angle=180,
                         fp="TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-3-5.08_1x03_P5.08mm_Horizontal",
                         ref_off=(-5, -6), val_off=(-5, 7))
        # Pin 1 = +5V, Pin 2 = SIG, Pin 3 = GND
        sch.power("+5V", js(1)[0] + 5.08, js(1)[1])
        sch.wire(js(1)[0], js(1)[1], js(1)[0] + 5.08, js(1)[1])
        sch.power("GND", js(3)[0] + 5.08, js(3)[1])
        sch.wire(js(3)[0], js(3)[1], js(3)[0] + 5.08, js(3)[1])

        # Series resistor 1k
        rs = sch.add_sym("Device", "R", r1ref, "1k", 44, js(2)[1], angle=90,
                         fp="Resistor_SMD:R_0805_2012Metric", ref_off=(0, -3.0), val_off=(0, 3.0))
        sch.wire(js(2)[0], js(2)[1], rs(1)[0], rs(1)[1])
        # Pull-up 10k on sensor side
        rpu = sch.add_sym("Device", "R", r2ref, "10k", 38, js(2)[1] - 7.62, angle=0,
                          fp="Resistor_SMD:R_0805_2012Metric", ref_off=(2.5, 0), val_off=(2.5, 2.2))
        sch.wire(38, js(2)[1], rpu(2)[0], rpu(2)[1])
        sch.junction(38, js(2)[1])
        sch.power("+5V", rpu(1)[0], rpu(1)[1] - 2.54)
        sch.wire(rpu(1)[0], rpu(1)[1], rpu(1)[0], rpu(1)[1] - 2.54)
        # Filter cap 100nF on MCU side
        cf = sch.add_sym("Device", "C", cref, "100nF", 52, js(2)[1] + 7.62, angle=0,
                         fp="Capacitor_SMD:C_0805_2012Metric", ref_off=(2.5, 0), val_off=(2.5, 2.2))
        sch.wire(rs(2)[0], rs(2)[1], 56, js(2)[1])
        sch.wire(52, js(2)[1], cf(1)[0], cf(1)[1])
        sch.junction(52, js(2)[1])
        sch.power("GND", cf(2)[0], cf(2)[1] + 2.54)
        sch.wire(cf(2)[0], cf(2)[1], cf(2)[0], cf(2)[1] + 2.54)
        sch.label(net, 56, js(2)[1], angle=0, justify="left")

    # --- LDR Ortam Işık Sensörü Girişi ---
    jldr = sch.add_sym("Connector", "Screw_Terminal_01x02", "J20", "LDR_SENSOR",
                       26, 270, angle=180,
                       fp="TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
                       ref_off=(-5, -5), val_off=(-5, 5))
    sch.power("+5V", jldr(1)[0] + 5.08, jldr(1)[1])
    sch.wire(jldr(1)[0], jldr(1)[1], jldr(1)[0] + 5.08, jldr(1)[1])
    sch.wire(jldr(2)[0], jldr(2)[1], 56, jldr(2)[1])
    rldr = sch.add_sym("Device", "R", "R38", "10k", 44, jldr(2)[1] + 6.35, angle=0,
                       fp="Resistor_SMD:R_0805_2012Metric", ref_off=(2.5, 0), val_off=(2.5, 2.2))
    sch.wire(44, jldr(2)[1], rldr(1)[0], rldr(1)[1])
    sch.junction(44, jldr(2)[1])
    sch.power("GND", rldr(2)[0], rldr(2)[1] + 1.27)
    sch.wire(rldr(2)[0], rldr(2)[1], rldr(2)[0], rldr(2)[1] + 1.27)
    cldr = sch.add_sym("Device", "C", "C10", "100nF", 52, jldr(2)[1] + 6.35, angle=0,
                       fp="Capacitor_SMD:C_0805_2012Metric", ref_off=(2.5, 0), val_off=(2.5, 2.2))
    sch.wire(52, jldr(2)[1], cldr(1)[0], cldr(1)[1])
    sch.junction(52, jldr(2)[1])
    sch.power("GND", cldr(2)[0], cldr(2)[1] + 1.27)
    sch.wire(cldr(2)[0], cldr(2)[1], cldr(2)[0], cldr(2)[1] + 1.27)
    sch.label("LDR_IN", 56, jldr(2)[1], angle=0, justify="left")

    # --- 3x Trimpot (RV1 Hız, RV2 Süre, RV3 Parlaklık) ---
    for rx, ref, val, net in [
        (76, "RV1", "10k_HIZ", "POT_SPD"),
        (96, "RV2", "10k_SURE", "POT_HOLD"),
        (116, "RV3", "10k_PARLAKLIK", "POT_BRT"),
    ]:
        rv = sch.add_sym("Device", "R_Potentiometer_Trim", ref, val, rx, 224, angle=0,
                         fp="Potentiometer_THT:Potentiometer_Bourns_3296W_Vertical",
                         ref_off=(-3, -5.5), val_off=(-3, 6.5))
        sch.power("+5V", rv(1)[0], rv(1)[1] - 2.54)
        sch.wire(rv(1)[0], rv(1)[1], rv(1)[0], rv(1)[1] - 2.54)
        sch.power("GND", rv(3)[0], rv(3)[1] + 2.54)
        sch.wire(rv(3)[0], rv(3)[1], rv(3)[0], rv(3)[1] + 2.54)
        sch.wire(rv(2)[0], rv(2)[1], rv(2)[0] + 5.08, rv(2)[1])
        sch.label(net, rv(2)[0] + 5.08, rv(2)[1], angle=0, justify="left")

    # --- Mod / Test Butonu SW1 ---
    sw1 = sch.add_sym("Switch", "SW_Push", "SW1", "MOD_TEST", 86, 250, angle=0,
                      fp="Button_Switch_THT:SW_PUSH_6mm", ref_off=(0, -3.5), val_off=(0, 3.5))
    sch.wire(sw1(1)[0], sw1(1)[1], sw1(1)[0] - 5.08, sw1(1)[1])
    sch.label("BTN_MODE", sw1(1)[0] - 5.08, sw1(1)[1], angle=180, justify="right")
    sch.power("GND", sw1(2)[0] + 2.54, sw1(2)[1])
    sch.wire(sw1(2)[0], sw1(2)[1], sw1(2)[0] + 2.54, sw1(2)[1])

    # --- Durum ve Sensör Gösterge LED'leri (D4, D5, D6) ---
    for lx, rref, dref, dval, net in [
        (110, "R39", "D4", "MAVI_DURUM", "LED_STAT"),
        (124, "R40", "D5", "KIRMIZI_ALT", "LED_BOT"),
        (138, "R41", "D6", "KIRMIZI_UST", "LED_TOP"),
    ]:
        r = sch.add_sym("Device", "R", rref, "1k", lx, 250, angle=0,
                        fp="Resistor_SMD:R_0805_2012Metric", ref_off=(2.5, -1.0), val_off=(2.5, 1.5))
        d = sch.add_sym("Device", "LED", dref, dval, lx, 264, angle=270,
                        fp="LED_SMD:LED_0805_2012Metric", ref_off=(2.8, -1.0), val_off=(2.8, 1.5))
        sch.wire(r(1)[0], r(1)[1], r(1)[0], r(1)[1] - 3.81)
        sch.label(net, r(1)[0], r(1)[1] - 3.81, angle=90, justify="left")
        sch.wire(r(2)[0], r(2)[1], d(2)[0], d(2)[1])
        sch.power("GND", d(1)[0], d(1)[1] + 2.54)
        sch.wire(d(1)[0], d(1)[1], d(1)[0], d(1)[1] + 2.54)

    # --- I2C Pull-Up Dirençleri (4.7k) + ~OE Pull-Up (10k) ---
    for ix, ref, val, net in [
        (126, "R42", "4.7k", "SDA"),
        (136, "R43", "4.7k", "SCL"),
        (146, "R44", "10k",  "PCA_OE"),
    ]:
        r = sch.add_sym("Device", "R", ref, val, ix, 134, angle=0,
                        fp="Resistor_SMD:R_0805_2012Metric", ref_off=(2.2, -1.0), val_off=(2.2, 1.5))
        sch.power("+5V", r(1)[0], r(1)[1] - 2.54)
        sch.wire(r(1)[0], r(1)[1], r(1)[0], r(1)[1] - 2.54)
        sch.wire(r(2)[0], r(2)[1], r(2)[0], r(2)[1] + 2.54)
        sch.label(net, r(2)[0], r(2)[1] + 2.54, angle=270, justify="left")

    # =========================================================================
    # 3. 16-KANAL PWM SÜRÜCÜ (PCA9685PW) + MONTAJ DELİKLERİ
    # =========================================================================
    sch.rect(158, 14, 224, 152)
    sch.text("3. 16-KANAL PWM SURUCU (PCA9685)", 161, 20, size=1.8)

    u1 = sch.add_sym("Driver_LED", "PCA9685PW", "U1", "PCA9685PW", 190, 74, angle=0,
                     fp="Package_SO:TSSOP-28_4.4x9.7mm_P0.65mm",
                     ref_off=(-12, -28), val_off=(4, -28))
    # VDD & decoupling C1
    sch.power("+5V", u1(28)[0], u1(28)[1] - 5.08)
    sch.wire(u1(28)[0], u1(28)[1], u1(28)[0], u1(28)[1] - 5.08)
    c1 = sch.add_sym("Device", "C", "C1", "100nF", 206, 44, angle=0,
                     fp="Capacitor_SMD:C_0805_2012Metric", ref_off=(2.5, -1.0), val_off=(2.5, 1.5))
    sch.power("+5V", c1(1)[0], c1(1)[1] - 2.54)
    sch.wire(c1(1)[0], c1(1)[1], c1(1)[0], c1(1)[1] - 2.54)
    sch.power("GND", c1(2)[0], c1(2)[1] + 2.54)
    sch.wire(c1(2)[0], c1(2)[1], c1(2)[0], c1(2)[1] + 2.54)

    # VSS -> GND
    sch.power("GND", u1(14)[0], u1(14)[1] + 5.08)
    sch.wire(u1(14)[0], u1(14)[1], u1(14)[0], u1(14)[1] + 5.08)

    # Left control pins: SCL(26), SDA(27), EXTCLK(25), ~OE(23)
    for pnum, net in [(26, "SCL"), (27, "SDA"), (23, "PCA_OE")]:
        px, py = u1(pnum)
        sch.wire(px, py, px - 7.62, py)
        sch.label(net, px - 7.62, py, angle=180, justify="right")

    # EXTCLK(25) and A0..A5(1,2,3,4,5,24) tied to GND (Address 0x40)
    gnd_bus_x = u1(1)[0] - 5.08
    addr_pins = [25, 1, 2, 3, 4, 5, 24]
    ys = []
    for pnum in addr_pins:
        px, py = u1(pnum)
        sch.wire(px, py, gnd_bus_x, py)
        ys.append(py)
    sch.wire(gnd_bus_x, min(ys), gnd_bus_x, max(ys) + 5.08)
    for py in ys[1:]:
        sch.junction(gnd_bus_x, py)
    sch.power("GND", gnd_bus_x, max(ys) + 5.08)

    # 16 PWM outputs (LED0..LED15) -> pins 6..13 and 15..22
    pwm_pin_map = [6, 7, 8, 9, 10, 11, 12, 13, 15, 16, 17, 18, 19, 20, 21, 22]
    for ch, pnum in enumerate(pwm_pin_map):
        px, py = u1(pnum)
        sch.wire(px, py, px + 7.62, py)
        sch.label(f"PWM{ch}", px + 7.62, py, angle=0, justify="left")

    # Mechanical Mounting Holes (H1..H4, M3 tied to GND)
    sch.rect(158, 158, 224, 196)
    sch.text("MONTAJ DELIKLERI (4x M3)", 161, 164, size=1.8)
    for idx, hx in enumerate([168, 184, 200, 214], start=1):
        h = sch.add_sym("Mechanical", "MountingHole_Pad", f"H{idx}", "M3", hx, 176, angle=0,
                        fp="MountingHole:MountingHole_3.2mm_M3_Pad_Via",
                        ref_off=(0, -4.0), val_off=(0, 3.5))
        sch.power("GND", h(1)[0], h(1)[1] + 5.08)
        sch.wire(h(1)[0], h(1)[1], h(1)[0], h(1)[1] + 5.08)

    # =========================================================================
    # 4. 16x MOSFET ÇIKIŞ KATI (4 sütun x 4 satır, her kanal 12V 1A + 1.5A PTC)
    # =========================================================================
    sch.rect(230, 14, 412, 282)
    sch.text("4. 16 KANAL MOSFET CIKIS KATI (HER KANAL 12V 1A SUREKLI, 1.5A PTC KORUMALI)", 233, 20, size=1.8)

    for ch in range(16):
        col = ch % 2        # 2 columns x 8 rows fits cleanly with plenty of space!
        row = ch // 2       # 0..7
        ox = 238 + col * 86
        oy = 36 + row * 31

        ch_num = ch + 1
        # Gate series resistor R1..R16 (100R, horizontal)
        rg = sch.add_sym("Device", "R", f"R{ch_num}", "100R", ox + 10, oy + 6, angle=90,
                         fp="Resistor_SMD:R_0805_2012Metric", ref_off=(0, -2.8), val_off=(0, 2.8))
        sch.wire(ox + 2, oy + 6, rg(1)[0], rg(1)[1])
        sch.label(f"PWM{ch}", ox + 2, oy + 6, angle=180, justify="right")

        # AO3400A N-MOSFET Q1..Q16
        q = sch.add_sym("Transistor_FET", "AO3400A", f"Q{ch_num}", "AO3400A", ox + 28, oy + 6, angle=0,
                        fp="Package_TO_SOT_SMD:SOT-23", ref_off=(5.0, -2.5), val_off=(5.0, 0.5))
        sch.wire(rg(2)[0], rg(2)[1], q(1)[0], q(1)[1])

        # Gate pull-down R17..R32 (10k, vertical)
        rpd = sch.add_sym("Device", "R", f"R{ch_num + 16}", "10k", ox + 19, oy + 14, angle=0,
                          fp="Resistor_SMD:R_0805_2012Metric", ref_off=(-4.5, -1.0), val_off=(-4.5, 1.5))
        sch.wire(ox + 19, oy + 6, rpd(1)[0], rpd(1)[1])
        sch.junction(ox + 19, oy + 6)
        sch.power("GND", rpd(2)[0], rpd(2)[1] + 2.54)
        sch.wire(rpd(2)[0], rpd(2)[1], rpd(2)[0], rpd(2)[1] + 2.54)

        # Source -> GND
        sch.power("GND", q(2)[0], q(2)[1] + 5.08)
        sch.wire(q(2)[0], q(2)[1], q(2)[0], q(2)[1] + 5.08)

        # PTC Polyfuse F2..F17 (1.5A 1812) between +12V and Terminal Pin 1
        ptc = sch.add_sym("Device", "Polyfuse", f"F{ch_num + 1}", "1.5A_PTC", ox + 48, oy - 3.0, angle=90,
                          fp="Fuse:Fuse_1812_4532Metric", ref_off=(0, -3.0), val_off=(0, 3.0))
        sch.power("+12V", ptc(1)[0] - 2.54, ptc(1)[1])
        sch.wire(ptc(1)[0], ptc(1)[1], ptc(1)[0] - 2.54, ptc(1)[1])

        # Screw terminal J1..J16 (Pin 1 = +12V_CHx, Pin 2 = DRAIN_CHx)
        jt = sch.add_sym("Connector", "Screw_Terminal_01x02", f"J{ch_num}", f"CH{ch_num}_LED",
                         ox + 68, oy - 3.0, angle=0,
                         fp="TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
                         ref_off=(5, -3.0), val_off=(5, 3.5))
        # Wire PTC(2) -> J(1)
        sch.wire(ptc(2)[0], ptc(2)[1], jt(1)[0], jt(1)[1])
        # Wire Q(3) Drain -> J(2)
        dx, dy = q(3)
        tx, ty = jt(2)
        sch.wire(dx, dy, dx, ty)
        sch.wire(dx, ty, tx, ty)

    # Write schematic
    sch_path = os.path.join(PROJ_DIR, f"{PROJ_NAME}.kicad_sch")
    with open(sch_path, "w", encoding="utf-8") as f:
        f.write(sch.build())
    print(f"Wrote {sch_path}")

    # Write KiCad 7 project file (.kicad_pro)
    pro = {
        "board": {
            "design_settings": {
                "defaults": {
                    "board_outline_line_width": 0.1,
                    "copper_line_width": 0.25,
                    "copper_text_size_h": 1.5,
                    "copper_text_size_v": 1.5,
                    "silk_line_width": 0.15,
                    "silk_text_size_h": 1.0,
                    "silk_text_size_v": 1.0,
                },
                "rules": {
                    "min_clearance": 0.2,
                    "min_copper_edge_clearance": 0.5,
                    "min_hole_clearance": 0.25,
                    "min_hole_to_hole": 0.25,
                    "min_track_width": 0.2,
                    "min_via_annular_width": 0.15,
                    "min_via_diameter": 0.6,
                },
            },
            "layer_presets": [],
        },
        "meta": {"filename": f"{PROJ_NAME}.kicad_pro", "version": 1},
        "net_settings": {
            "classes": [
                {
                    "bus_width": 12,
                    "clearance": 0.2,
                    "diff_pair_gap": 0.25,
                    "diff_pair_via_gap": 0.25,
                    "diff_pair_width": 0.2,
                    "line_style": 0,
                    "microvia_diameter": 0.3,
                    "microvia_drill": 0.1,
                    "name": "Default",
                    "pcb_color": "rgba(0, 0, 0, 0.000)",
                    "schematic_color": "rgba(0, 0, 0, 0.000)",
                    "track_width": 0.3,
                    "via_diameter": 0.7,
                    "via_drill": 0.35,
                    "wire_width": 6,
                },
                {
                    "bus_width": 12,
                    "clearance": 0.25,
                    "diff_pair_gap": 0.25,
                    "diff_pair_via_gap": 0.25,
                    "diff_pair_width": 0.2,
                    "line_style": 0,
                    "microvia_diameter": 0.3,
                    "microvia_drill": 0.1,
                    "name": "Power_1A",
                    "pcb_color": "rgba(0, 0, 0, 0.000)",
                    "schematic_color": "rgba(0, 0, 0, 0.000)",
                    "track_width": 1.0,
                    "via_diameter": 1.0,
                    "via_drill": 0.5,
                    "wire_width": 6,
                },
            ],
            "meta": {"version": 3},
        },
        "schematic": {"legacy_lib_dir": "", "legacy_lib_list": []},
        "sheets": [[sch.root_uuid, ""]],
        "text_variables": {},
    }
    pro_path = os.path.join(PROJ_DIR, f"{PROJ_NAME}.kicad_pro")
    with open(pro_path, "w", encoding="utf-8") as f:
        json.dump(pro, f, indent=2)
    print(f"Wrote {pro_path}")

    # Empty local lib tables (use global KiCad libraries)
    with open(os.path.join(PROJ_DIR, "sym-lib-table"), "w") as f:
        f.write("(sym_lib_table\n  (version 7)\n)\n")
    with open(os.path.join(PROJ_DIR, "fp-lib-table"), "w") as f:
        f.write("(fp_lib_table\n  (version 7)\n)\n")


if __name__ == "__main__":
    generate()
