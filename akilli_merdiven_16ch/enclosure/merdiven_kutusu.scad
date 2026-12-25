// ============================================================================
// 16 KANALLI AKILLI MERDİVEN AYDINLATMA KONTROL KUTUSU (OpenSCAD)
// PCB Boyutu: 160.0 x 100.0 x 1.6 mm (4x M3 montaj deliği @ 5.5 mm köşe)
// 3D Yazıcı Uyumlu (Desteksiz / Support-Free FDM Baskı, PLA veya PETG)
// ============================================================================

$fn = 48;

// Seçim: "assembly" (önizleme), "bottom" (alt gövde STL), "lid" (kapak STL)
PART = "assembly";

// --- PCB Parametreleri (KiCad PCB koordinatlarıyla birebir uyumlu) ---
pcb_w = 160.0;
pcb_h = 100.0;
pcb_t = 1.6;
pcb_hole_off = 5.5;

// --- Kutu Parametreleri ---
wall = 2.6;
clear = 0.8;          // PCB ile iç duvar arası boşluk
in_w = pcb_w + 2 * clear;   // 161.6 mm
in_h = pcb_h + 2 * clear;   // 101.6 mm
out_w = in_w + 2 * wall;    // 166.8 mm
out_h = in_h + 2 * wall;    // 106.8 mm
corner_r = 4.5;

floor_t = 2.4;
standoff_h = 6.0;           // PCB alt yüzeyi z = floor_t + standoff_h = 8.4 mm
pcb_z = floor_t + standoff_h;
base_h = 32.0;              // Alt gövde toplam yüksekliği
lid_t = 2.6;
lid_lip = 2.2;

// PCB yerel koordinatını (0..160, 0..100) kutu merkezli koordinata çevir
// Not: KiCad Y ekseni aşağı doğrudur; burada kutu üstten bakışta
// x_box = x_pcb - pcb_w/2, y_box = pcb_h/2 - y_pcb
function px(x) = x - pcb_w / 2;
function py(y) = pcb_h / 2 - y;

// --- Yardımcı Yuvarlatılmış Dikdörtgen ---
module rounded_rect(w, h, r, center=true) {
    offset(r = r)
        square([w - 2*r, h - 2*r], center=center);
}

// ============================================================================
// 1. ALT GÖVDE (BOTTOM CASE)
// ============================================================================
module bottom_case() {
    difference() {
        union() {
            // Ana dış gövde
            linear_extrude(height = base_h)
                rounded_rect(out_w, out_h, corner_r);

            // 4 adet dış duvar montaj kulağı (merdiven altı / pano montajı)
            for (sx = [-1, 1], sy = [-1, 1]) {
                translate([sx * (out_w/2 + 7.0), sy * (out_h/2 - 18.0), 0])
                    linear_extrude(height = 4.0)
                        rounded_rect(18.0, 16.0, 3.0);
            }
        }

        // İç boşluk
        translate([0, 0, floor_t])
            linear_extrude(height = base_h + 1)
                rounded_rect(in_w, in_h, corner_r - wall/2);

        // Duvar montaj kulağı vida yuvaları (M4)
        for (sx = [-1, 1], sy = [-1, 1]) {
            translate([sx * (out_w/2 + 8.5), sy * (out_h/2 - 18.0), -1])
                cylinder(d = 4.4, h = 7.0);
        }

        // --- Klemens ve Kablo Giriş Pencereleri ---
        // Üst kenar (y_pcb = 0 -> +Y): CH1..CH8 LED şerit çıkışları
        translate([px(73.7), out_h/2, pcb_z + pcb_t + 6.5])
            cube([114.0, wall * 3, 13.5], center=true);

        // Alt kenar (y_pcb = 100 -> -Y): CH9..CH16 LED şerit çıkışları
        translate([px(73.7), -out_h/2, pcb_z + pcb_t + 6.5])
            cube([114.0, wall * 3, 13.5], center=true);

        // Sol kenar (x_pcb = 0 -> -X): ALT IR, UST IR, LDR sensör klemensleri
        translate([-out_w/2, py(46.0), pcb_z + pcb_t + 6.5])
            cube([wall * 3, 62.0, 13.5], center=true);

        // Sağ kenar (x_pcb = 160 -> +X): 12V 20A güç klemensi (J17 @ y=52.5)
        translate([out_w/2, py(52.5), pcb_z + pcb_t + 7.0])
            cube([wall * 3, 16.0, 14.5], center=true);

        // Sağ kenar üst havalandırma yarıkları (MOSFET/güç bölgesi soğutma)
        for (vy = [16, 22, 28, 74, 80]) {
            translate([out_w/2, py(vy), base_h - 6.0])
                cube([wall * 3, 2.4, 7.0], center=true);
        }
    }

    // --- 4x M3 PCB Yükseltme Ayakları (Standoff) ---
    for (hx = [pcb_hole_off, pcb_w - pcb_hole_off],
         hy = [pcb_hole_off, pcb_h - pcb_hole_off]) {
        translate([px(hx), py(hy), floor_t]) {
            difference() {
                cylinder(d = 7.2, h = standoff_h);
                translate([0, 0, -0.5])
                    cylinder(d = 2.8, h = standoff_h + 1.5); // M3 vida / insert
            }
        }
    }

    // --- 4x Köşe Kapak Vida Kuleleri ---
    for (sx = [-1, 1], sy = [-1, 1]) {
        cx = sx * (in_w/2 - 3.6);
        cy = sy * (in_h/2 - 3.6);
        translate([cx, cy, floor_t + standoff_h + pcb_t + 1.5]) {
            difference() {
                cylinder(d = 6.8, h = base_h - (floor_t + standoff_h + pcb_t + 1.5));
                translate([0, 0, 2.0])
                    cylinder(d = 2.8, h = 25.0);
            }
        }
    }
}

// ============================================================================
// 2. ÜST KAPAK (TOP LID)
// ============================================================================
module top_lid() {
    difference() {
        union() {
            // Dış kapak plakası
            linear_extrude(height = lid_t)
                rounded_rect(out_w, out_h, corner_r);

            // İç geçme dudağı (stepped lip)
            translate([0, 0, -lid_lip])
                linear_extrude(height = lid_lip)
                    difference() {
                        rounded_rect(in_w - 0.5, in_h - 0.5, corner_r - wall/2);
                        rounded_rect(in_w - 4.5, in_h - 4.5, max(1.0, corner_r - wall/2 - 2.0));
                    }
        }

        // 4x Köşe M3 kapak montaj deliği (havşa başlı)
        for (sx = [-1, 1], sy = [-1, 1]) {
            cx = sx * (in_w/2 - 3.6);
            cy = sy * (in_h/2 - 3.6);
            translate([cx, cy, -lid_lip - 1])
                cylinder(d = 3.4, h = lid_t + lid_lip + 2);
            translate([cx, cy, lid_t - 1.4])
                cylinder(d1 = 3.4, d2 = 6.2, h = 1.6);
        }

        // 3x Trimpot tornavida ayar delikleri (RV1 HIZ, RV2 SURE, RV3 PARLAKLIK)
        // 3296W vida merkezi: x_ref - 2.54 mm civarı -> x = 104.5, 114.5, 124.5, y = 35.0
        for (tx = [104.5, 114.5, 124.5]) {
            translate([px(tx), py(35.0), -lid_lip - 1])
                cylinder(d = 4.6, h = lid_t + lid_lip + 2);
        }

        // MOD / TEST Butonu erişim deliği (SW1 merkezi x=109.25, y=49.75)
        translate([px(109.25), py(49.75), -lid_lip - 1])
            cylinder(d = 8.0, h = lid_t + lid_lip + 2);

        // 4x Durum LED penceresi (D3 5V, D4 DURUM, D5 ALT, D6 UST @ y=62.0)
        for (lx = [103.0, 109.0, 115.0, 121.0]) {
            translate([px(lx), py(62.0), -lid_lip - 1])
                cylinder(d = 3.2, h = lid_t + lid_lip + 2);
        }

        // Üst havalandırma yarıkları (Arduino & MOSFET ısı tahliyesi)
        for (vx = [32, 39, 46, 53, 60, 67, 74, 81, 88]) {
            translate([px(vx), py(26.0), -1])
                linear_extrude(height = lid_t + 2)
                    rounded_rect(3.0, 14.0, 1.2);
            translate([px(vx), py(74.0), -1])
                linear_extrude(height = lid_t + 2)
                    rounded_rect(3.0, 14.0, 1.2);
        }

        // Kabartma (oyma) Türkçe etiketler (0.6 mm derinlik, hızlı render için $fn=8)
        union() {
            $fn = 8;
            translate([px(55.0), py(50.0), lid_t - 0.6])
                linear_extrude(height = 1.0)
                    text("AKILLI MERDIVEN 16CH", size = 5.2, halign = "center", valign = "center", font = "Liberation Sans:style=Bold");

            translate([px(55.0), py(58.0), lid_t - 0.6])
                linear_extrude(height = 1.0)
                    text("12V DC | 16x 1A PWM | ARDUINO NANO", size = 2.8, halign = "center", valign = "center", font = "Liberation Sans:style=Bold");

            // Trimpot etiketleri
            for (item = [[104.5, "HIZ"], [114.5, "SURE"], [124.5, "PARL"]]) {
                translate([px(item[0]), py(28.5), lid_t - 0.6])
                    linear_extrude(height = 1.0)
                        text(item[1], size = 2.4, halign = "center", valign = "center", font = "Liberation Sans:style=Bold");
            }

            // Buton & LED etiketleri
            translate([px(120.0), py(49.75), lid_t - 0.6])
                linear_extrude(height = 1.0)
                    text("MOD/TEST", size = 2.5, halign = "left", valign = "center", font = "Liberation Sans:style=Bold");

            for (item = [[103.0, "5V"], [109.0, "ST"], [115.0, "AL"], [121.0, "US"]]) {
                translate([px(item[0]), py(67.0), lid_t - 0.6])
                    linear_extrude(height = 1.0)
                        text(item[1], size = 2.2, halign = "center", valign = "center", font = "Liberation Sans:style=Bold");
            }

            // Kanal numaraları CH1..CH8 (üst kenar) ve CH9..CH16 (alt kenar)
            for (i = [0:7]) {
                xc = 24.0 + i * 14.2;
                translate([px(xc), py(7.0), lid_t - 0.6])
                    linear_extrude(height = 1.0)
                        text(str("CH", i + 1), size = 2.8, halign = "center", valign = "center", font = "Liberation Sans:style=Bold");
                translate([px(xc), py(93.0), lid_t - 0.6])
                    linear_extrude(height = 1.0)
                        text(str("CH", i + 9), size = 2.8, halign = "center", valign = "center", font = "Liberation Sans:style=Bold");
            }

            // Güç ve sensör kenar etiketleri
            translate([px(148.0), py(52.5), lid_t - 0.6])
                linear_extrude(height = 1.0)
                    rotate([0, 0, 90])
                        text("12V 20A IN", size = 2.8, halign = "center", valign = "center", font = "Liberation Sans:style=Bold");

            translate([px(12.0), py(46.0), lid_t - 0.6])
                linear_extrude(height = 1.0)
                    rotate([0, 0, 90])
                        text("ALT IR   UST IR   LDR", size = 2.6, halign = "center", valign = "center", font = "Liberation Sans:style=Bold");
        }
    }
}

// ============================================================================
// 3. ÖNİZLEME / EXPORT SEÇİMİ
// ============================================================================
if (PART == "bottom") {
    bottom_case();
} else if (PART == "lid") {
    // 3D yazıcı tablası için düz çevrilmiş (ters) konum
    rotate([180, 0, 0])
        translate([0, 0, -lid_t])
            top_lid();
} else {
    // Montajlı 3D önizleme (PCB temsili yeşil plaka ile)
    color("#2b3440") bottom_case();
    color("#1b6b3a", 0.85)
        translate([0, 0, pcb_z])
            linear_extrude(height = pcb_t)
                rounded_rect(pcb_w, pcb_h, 3.0);
    color("#3c4858", 0.92)
        translate([0, 0, base_h + 14.0]) // Patlatılmış görünüm
            top_lid();
}
