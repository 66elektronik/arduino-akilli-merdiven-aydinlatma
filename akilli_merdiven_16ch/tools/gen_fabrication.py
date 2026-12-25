#!/usr/bin/env python3
"""
Exports manufacturing outputs for akilli_merdiven_16ch:
  - Gerber files (F.Cu, B.Cu, F.Mask, B.Mask, F.SilkS, B.SilkS, F.Paste, Edge.Cuts)
  - Excellon drill files (.drl) + drill map
  - Zipped Gerber archive ready for JLCPCB / PCBWay / PCB Turkey
  - Grouped Bill of Materials (BOM CSV) with specs, quantities, and notes
  - Component Placement List (CPL / Pick-and-Place CSV)
  - SVG / PDF renders of PCB front & back layers
"""
import csv
import os
import subprocess
import zipfile
from collections import defaultdict

import pcbnew

HW_DIR = "/home/antigravity/akilli_merdiven_16ch/hardware"
FAB_DIR = os.path.join(HW_DIR, "fabrication")
GERBER_DIR = os.path.join(FAB_DIR, "gerbers")
PCB_PATH = os.path.join(HW_DIR, "akilli_merdiven_16ch.kicad_pcb")
ZIP_PATH = os.path.join(FAB_DIR, "akilli_merdiven_16ch_gerbers.zip")

PART_NOTES = {
    "Arduino_Nano_v3": ("Arduino Nano v3 (ATmega328P, 5V/16MHz) + 2x15 dişi header", "A000005 / Klon CH340"),
    "PCA9685PW": ("16-Kanal 12-bit I2C PWM LED Sürücü (TSSOP-28)", "NXP PCA9685PW,118"),
    "AO3400A": ("Logic-Level N-MOSFET 30V 5.7A 26mOhm (SOT-23)", "Alpha & Omega AO3400A"),
    "R-78E5.0-0.5": ("Anahtarlamalı Buck Regülatör 7-28V -> 5V 500mA", "RECOM R-78E5.0-0.5"),
    "20A_ATO": ("20A Oto Bıçak Sigorta + PCB Sigorta Yuvası", "Littelfuse ATO 20A + 01780001"),
    "1.5A_PTC": ("Kendini Sıfırlayan PTC Sigorta 1.5A Hold / 3A Trip (1812)", "Bourns MF-MSMF150/24"),
    "SMBJ15A": ("Tek Yönlü TVS Koruma Diyotu 15V 600W (SMB)", "Littelfuse SMBJ15A"),
    "SS14": ("Schottky Diyot 40V 1A Ters Besleme Koruması (SMA)", "ON Semi SS14"),
    "470uF/25V": ("Elektrolitik Kondansatör 470uF 25V Low-ESR (D10xP5)", "Nichicon / Panasonic 470uF 25V"),
    "12V_20A_IN": ("2-Pin 5.08mm Yüksek Akım Klemens (24A)", "Phoenix MKDS 3/2-5.08"),
    "ALT_IR_SENSOR": ("3-Pin 5.08mm Klemens (Alt IR/PIR Sensör: +5V/SIG/GND)", "Phoenix MKDS 1.5/3-5.08"),
    "UST_IR_SENSOR": ("3-Pin 5.08mm Klemens (Üst IR/PIR Sensör: +5V/SIG/GND)", "Phoenix MKDS 1.5/3-5.08"),
    "LDR_SENSOR": ("2-Pin 5.08mm Klemens (Ortam Işığı LDR Sensör)", "Phoenix MKDS 1.5/2-5.08"),
    "MOD_TEST": ("6x6mm Tactile Push Buton (Mod / Kanal Test)", "Omron B3F-1000"),
    "10k_HIZ": ("10k Çok Turlu Trimpot (Basamak Hızı)", "Bourns 3296W-1-103LF"),
    "10k_SURE": ("10k Çok Turlu Trimpot (Açık Kalma Süresi)", "Bourns 3296W-1-103LF"),
    "10k_PARLAKLIK": ("10k Çok Turlu Trimpot (Maks. Parlaklık)", "Bourns 3296W-1-103LF"),
    "YESIL_5V": ("0805 Yeşil LED (5V Güç Göstergesi)", "0805 Green LED"),
    "MAVI_DURUM": ("0805 Mavi LED (Sistem Durum Göstergesi)", "0805 Blue LED"),
    "KIRMIZI_ALT": ("0805 Kırmızı LED (Alt Sensör Göstergesi)", "0805 Red LED"),
    "KIRMIZI_UST": ("0805 Kırmızı LED (Üst Sensör Göstergesi)", "0805 Red LED"),
    "100R": ("100 Ohm %1 0805 SMD Direnç (MOSFET Gate)", "RC0805FR-07100RL"),
    "10k": ("10 kOhm %1 0805 SMD Direnç (Pull-Down / Pull-Up)", "RC0805FR-0710KL"),
    "4.7k": ("4.7 kOhm %1 0805 SMD Direnç (I2C Pull-Up)", "RC0805FR-074K7L"),
    "1k": ("1 kOhm %1 0805 SMD Direnç (LED / Sensör Seri)", "RC0805FR-071KL"),
    "100nF": ("100 nF 25V X7R 0805 SMD Kapasitör", "CL21B104KBCNNNC"),
    "10uF": ("10 uF 25V X5R 0805 SMD Kapasitör", "CL21A106KAYNNNE"),
}


def run_cmd(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"Command failed: {' '.join(cmd)}\n{r.stderr}")
    return r.stdout


def export_all():
    os.makedirs(GERBER_DIR, exist_ok=True)

    # 1. Export Gerbers via kicad-cli
    run_cmd([
        "kicad-cli", "pcb", "export", "gerbers",
        "-o", GERBER_DIR + "/",
        "-l", "F.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts",
        PCB_PATH,
    ])

    # 2. Export Excellon Drill files
    run_cmd([
        "kicad-cli", "pcb", "export", "drill",
        "-o", GERBER_DIR + "/",
        "--format", "excellon",
        "--drill-origin", "absolute",
        "--excellon-units", "mm",
        "--generate-map",
        "--map-format", "gerberx2",
        PCB_PATH,
    ])

    # 3. Zip Gerbers + Drill files
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED) as zf:
        for fn in sorted(os.listdir(GERBER_DIR)):
            zf.write(os.path.join(GERBER_DIR, fn), arcname=fn)
    print(f"Created Gerber ZIP -> {ZIP_PATH}")

    # 4. Export PCB PDF & SVG previews (Front and Back)
    run_cmd([
        "kicad-cli", "pcb", "export", "svg",
        "-o", os.path.join(FAB_DIR, "pcb_front.svg"),
        "-l", "F.Cu,F.SilkS,Edge.Cuts",
        "--page-size-mode", "2",
        PCB_PATH,
    ])
    run_cmd([
        "kicad-cli", "pcb", "export", "svg",
        "-o", os.path.join(FAB_DIR, "pcb_back.svg"),
        "-l", "B.Cu,B.SilkS,Edge.Cuts",
        "--page-size-mode", "2",
        PCB_PATH,
    ])
    run_cmd([
        "kicad-cli", "pcb", "export", "pdf",
        "-o", os.path.join(FAB_DIR, "pcb_layers.pdf"),
        "-l", "F.Cu,B.Cu,F.SilkS,Edge.Cuts",
        PCB_PATH,
    ])

    # 5. Generate BOM CSV and CPL (Pick-and-Place) CSV from routed PCB
    board = pcbnew.LoadBoard(PCB_PATH)
    groups = defaultdict(list)
    cpl_rows = []

    for fp in sorted(board.GetFootprints(), key=lambda f: f.GetReference()):
        ref = fp.GetReference()
        val = fp.GetValue()
        fp_id = str(fp.GetFPID().GetLibItemName())
        pos = fp.GetPosition()
        x_mm = round(pcbnew.ToMM(pos.x), 3)
        y_mm = round(pcbnew.ToMM(pos.y), 3)
        rot = round(fp.GetOrientationDegrees(), 1)
        side = "bottom" if fp.IsFlipped() else "top"

        if ref.startswith("H"):
            continue  # Mounting holes are mechanical

        key_val = "CH_LED_TERM" if val.startswith("CH") and val.endswith("_LED") else val
        groups[(key_val, fp_id)].append(ref)
        cpl_rows.append([ref, val, fp_id, x_mm, y_mm, rot, side])

    bom_path = os.path.join(FAB_DIR, "bom.csv")
    with open(bom_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Sira", "Adet", "Deger", "Referanslar", "Kilin/Footprint", "Aciklama", "Onerilen_Parca_No"])
        for idx, ((kval, fp_id), refs) in enumerate(sorted(groups.items()), start=1):
            if kval == "CH_LED_TERM":
                desc = "2-Pin 5.08mm Vidalı Klemens (CH1..CH16 LED Şerit Çıkışları)"
                mpn = "Phoenix MKDS 1.5/2-5.08"
                disp_val = "2-Pin 5.08mm Klemens"
            else:
                desc, mpn = PART_NOTES.get(kval, (kval, "-"))
                disp_val = kval
            w.writerow([idx, len(refs), disp_val, ", ".join(refs), fp_id, desc, mpn])
    print(f"Wrote BOM -> {bom_path} ({len(groups)} unique lines)")

    cpl_path = os.path.join(FAB_DIR, "cpl.csv")
    with open(cpl_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Designator", "Val", "Package", "Mid X (mm)", "Mid Y (mm)", "Rotation", "Layer"])
        w.writerows(cpl_rows)
    print(f"Wrote CPL -> {cpl_path} ({len(cpl_rows)} placements)")


if __name__ == "__main__":
    export_all()
