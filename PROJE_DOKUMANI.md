# 16 Kanallı Akıllı Merdiven Aydınlatma Sistemi — Teknik Proje Dokümanı

**Sürüm:** v1.0  
**Kontrolcü:** Arduino Nano v3 (ATmega328P) + PCA9685PW (16-Kanal 12-bit PWM)  
**Çıkış Kapasitesi:** 16 Kanal × 12V DC, Kanal Başına 1A Sürekli (Toplam 16A / 192W)  
**Sensörler:** Alt IR/PIR Sensör, Üst IR/PIR Sensör, Ortam Işığı (LDR) Sensörü  

---

## 1. Proje Klasör Yapısı

```text
akilli_merdiven_16ch/
├── firmware/
│   └── akilli_merdiven_16ch/
│       └── akilli_merdiven_16ch.ino      # Arduino Nano kaynak kodu (harici kütüphanesiz)
├── hardware/
│   ├── akilli_merdiven_16ch.kicad_pro    # KiCad 7 proje dosyası
│   ├── akilli_merdiven_16ch.kicad_sch    # Elektronik devre şeması (A3)
│   ├── akilli_merdiven_16ch.kicad_pcb    # 160x100 mm 2 katmanlı çizilmiş PCB
│   ├── akilli_merdiven_16ch.net          # KiCad netlist
│   └── fabrication/
│       ├── akilli_merdiven_16ch_gerbers.zip  # Üretime hazır Gerber + Drill paketi
│       ├── bom.csv                       # Malzeme listesi (BOM)
│       ├── cpl.csv                       # Dizgi koordinat listesi (Pick & Place)
│       ├── schematic.pdf                 # Yüksek çözünürlüklü PDF şema
│       ├── pcb_layers.pdf                # PCB katman çizimi (PDF)
│       ├── pcb_front.svg / pcb_back.svg  # Ön ve arka yüz bakır/serigrafi görselleri
├── enclosure/
│   ├── merdiven_kutusu.scad              # Parametrik OpenSCAD 3D kutu tasarımı
│   ├── merdiven_kutu_alt.stl             # 3D yazıcıya hazır alt gövde
│   ├── merdiven_kutu_kapak.stl           # 3D yazıcıya hazır üst kapak
│   └── render_kutu_patlatilmis.png       # 3D önizleme görselleri
└── docs/
    └── PROJE_DOKUMANI.md                 # Bu teknik doküman
```

---

## 2. Elektronik Devre Tasarımı ve Mühendislik Hesapları

### 2.1 Güç Katı (12V 20A → 16×1A LED + 5V Lojik)
- **Ana Giriş (`J17`):** 24A taşıma kapasiteli 5.08 mm vidalı klemens (`MKDS-3-2-5.08`). Önerilen güç kaynağı: **12V DC, 20A (240W)** regüleli SMPS (16A tam yükte %20 güvenlik payı).
- **Ana Sigorta (`F1`):** 20A standart ATO oto bıçak sigortası.
- **Aşırı Gerilim & Ters Kutuplama Koruması (`D1`):** `SMBJ15A` tek yönlü 600W TVS diyot. 15V üzeri gerilim sıçramalarını bastırır, ters bağlantıda `F1` sigortasını attırarak devreyi korur.
- **Giriş Filtreleme (`C5`, `C6`, `C7`):** 2 × `470 µF / 25V` Low-ESR elektrolitik + `100 nF` seramik kondansatör, PWM anahtarlama dalgalanmalarını (ripple) sönümler.
- **5V Lojik Regülatörü (`U2` + `D2`):** `RECOM R-78E5.0-0.5` anahtarlamalı buck regülatör (%91 verim, soğutucu gerektirmez; lineer 7805 gibi ısınmaz). Çıkışındaki `SS14` Schottky diyot (`D2`), Arduino Nano USB üzerinden programlanırken regülatöre ters akım gitmesini engeller.

### 2.2 16-Kanal PWM ve MOSFET Sürücü Katı
- **PWM Kontrolcü (`U1` - `PCA9685PW`):** I2C üzerinden (adres `0x40`, `A0..A5 = GND`) 16 bağımsız kanalda **12-bit (4096 adım) 1000 Hz** PWM üretir. Yazılımda kanallar 256'şar adım **faz kaydırmalı (staggered)** sürülür; bu sayede 16 kanal aynı mikrosaniyede anahtarlama yapmaz ve 12V hattındaki ani akım darbeleri en aza iner.
- **Güvenli Başlangıç (`~OE` - Pin `D8`):** `R44` (`10 kΩ`) pull-up direnci sayesinde Arduino reset veya açılış anında `PCA9685` çıkışları donanımsal olarak kapalı tutulur; yazılım tüm kanalları sıfırladıktan sonra `D8 = LOW` yaparak çıkışları açar.
- **MOSFET Seçimi (`Q1..Q16` - `AO3400A`):**
  - $V_{DS} = 30\text{ V}$, $I_D = 5.7\text{ A}$, $R_{DS(on)} \approx 26\text{ m}\Omega$ ($V_{GS} = 4.5\text{ V}$).
  - Kanal başına `1A` sürekli akımda güç kaybı:
    $$P = I^2 \cdot R_{DS(on)} = (1\text{ A})^2 \times 0.026\,\Omega = 0.026\text{ W}$$
  - SOT-23 kılıfında ısınma $\Delta T < 4^\circ\text{C}$ — ek soğutucu gerekmez, 16 kanal tam yükte toplam MOSFET kaybı yalnızca **0.42 W**'tır!
  - Her MOSFET gate ucunda `100 Ω` seri direnç (`R1..R16`) ve `10 kΩ` pull-down direnç (`R17..R32`) bulunur.
- **Kanal Başına Kısa Devre Koruması (`F2..F17`):** Her basamak şeridinin `+12V` beslemesinde `1.5A` tutma / `3.0A` açma akımlı `1812` SMD **PTC (kendini sıfırlayan) sigorta** yer alır. Tek bir basamakta kısa devre olsa bile diğer 15 basamak güvenle çalışmaya devam eder.

### 2.3 Sensör Girişleri ve Gürültü Filtreleme
Merdiven kabloları 5–15 metre uzunlukta olabildiğinden, alt (`J18`) ve üst (`J19`) sensör sinyal hatlarında `10 kΩ` pull-up + `1 kΩ` seri direnç + `100 nF` RC alçak geçiren filtre bulunur. Bu filtre, uzun kablo kaynaklı EMI/parazit tetiklenmelerini önler.

---

## 3. Arduino Nano Pin Bağlantı Tablosu

| Arduino Pin | Bağlantı / Net | Görevi |
| :--- | :--- | :--- |
| `D2` (`INT0`) | `SENS_BOT` (`J18`) | Alt merdiven IR / PIR sensörü |
| `D3` (`INT1`) | `SENS_TOP` (`J19`) | Üst merdiven IR / PIR sensörü |
| `D4` | `BTN_MODE` (`SW1`) | Kısa basış: Manuel Açık/Oto, Uzun basış (2 sn): 16 Kanal Test |
| `D5` | `LED_STAT` (`D4`) | Mavi durum LED'i (beklemede kalp atışı, aktifte sabit) |
| `D6` | `LED_BOT` (`D5`) | Kırmızı alt sensör tetikleme LED'i |
| `D7` | `LED_TOP` (`D6`) | Kırmızı üst sensör tetikleme LED'i |
| `D8` | `PCA_OE` (`U1 ~OE`) | PCA9685 güvenli çıkış aktif/pasif kontrolü (`LOW` = aktif) |
| `A0` | `LDR_IN` (`J20`) | Ortam ışığı sensörü (LDR, 10k gerilim bölücü) |
| `A1` | `POT_SPD` (`RV1`) | Basamak geçiş hızı trimpotu (60 – 420 ms/basamak) |
| `A2` | `POT_HOLD` (`RV2`) | Açık kalma süresi trimpotu (3 – 45 sn) |
| `A3` | `POT_BRT` (`RV3`) | Maksimum parlaklık trimpotu (%15 – %100) |
| `A4` / `A5` | `SDA` / `SCL` | PCA9685 I2C veri yolu (400 kHz, 4.7k pull-up) |

---

## 4. PCB Üretim ve Sipariş Bilgileri

- **Boyut:** `160.0 × 100.0 mm` (köşeler R3 mm yuvarlatılmış, 4× Ø3.2 mm M3 montaj deliği)
- **Katman Sayısı:** 2 Katman (`F.Cu` + `B.Cu`), FR-4, `1.6 mm` kalınlık
- **Bakır Kalınlığı:** **2 oz (70 µm) önerilir** (16A toplam yük için üst `+12V` baraları ve alt tam yüzey `GND` düzleminde sıcaklık artışı < 5°C). 1 oz bakır ile de çalışır ancak tam yükte sürekli kullanım için 2 oz tavsiye edilir.
- **Yüzey Kaplama:** HASL (kurşunsuz) veya ENIG
- **Üretim Dosyası:** `hardware/fabrication/akilli_merdiven_16ch_gerbers.zip` doğrudan JLCPCB, PCBWay veya yerel PCB üreticilerine yüklenebilir.

---

## 5. 3D Kutu Tasarımı ve Baskı Ayarları

- **Dosyalar:** `enclosure/merdiven_kutu_alt.stl` ve `enclosure/merdiven_kutu_kapak.stl`
- **Dış Ölçüler:** `166.8 × 106.8 × 34.6 mm` (+ 4 adet M4 duvar montaj kulağı)
- **Önerilen Filament:** **PETG** veya **ABS** (ısıya dayanım için; PLA da kullanılabilir)
- **Baskı Ayarları:**
  - Katman yüksekliği: `0.20 mm`
  - Doluluk (Infill): `%20 – %25` (Gyroid veya Grid)
  - Duvar sayısı: `3 – 4`
  - **Destek (Support): GEREKMEZ** (kapak ters çevrilmiş olarak dışa aktarılmıştır)
- **Gerekli Hırdavat:**
  - 4 adet `M3 × 6 mm` vida (PCB'yi alt gövdeye sabitlemek için)
  - 4 adet `M3 × 10 mm` havşa başlı vida (kapağı alt gövdeye kapatmak için)
  - 4 adet `M4` duvar vidası ve dübel (duvar/pano montaj kulakları için)

---

## 6. Montaj, Kurulum ve İlk Test Prosedürü

1. **Yazılım Yükleme:** Arduino Nano'yu karta takmadan önce (veya 12V kapalıyken) USB ile bilgisayara bağlayın ve `firmware/akilli_merdiven_16ch/akilli_merdiven_16ch.ino` dosyasını Arduino IDE üzerinden yükleyin.
   - E18-D80NK gibi NPN IR sensör kullanıyorsanız `SENSOR_ACTIVE_LOW true` kalsın.
   - HC-SR501 PIR sensör kullanıyorsanız `SENSOR_ACTIVE_LOW false` yapın.
   - LDR bağladıysanız `USE_LDR_SENSOR true` yapın.
2. **Güç Bağlantısı:** `J17` klemensine **12V DC 20A** güç kaynağını `+` ve `-` (GND) kutuplarına dikkat ederek bağlayın (en az `2.5 mm²` kablo önerilir).
3. **Şerit LED Bağlantısı:** 1. basamak şerit LED'ini `J1 (CH1)`, 16. basamağı `J16 (CH16)` klemensine bağlayın (`Pin 1 = +12V`, `Pin 2 = - / Drain`). Her şerit için `0.5 – 0.75 mm²` kablo yeterlidir.
4. **Sensör Bağlantısı:** Alt sensörü `J18`, üst sensörü `J19` klemensine bağlayın (`Pin 1 = +5V`, `Pin 2 = Sinyal`, `Pin 3 = GND`).
5. **İlk Test:** Enerji verildiğinde yeşil `5V` LED'i yanar ve mavi `ST` LED'i yavaşça yanıp söner. Kapaktaki `MOD/TEST` butonuna **2 saniye** basılı tutarak 16 kanalın sırayla (`CH1 → CH16`) sorunsuz yandığını doğrulayın.
6. **İnce Ayar:** Küçük düz tornavida ile kapak üzerindeki `HIZ`, `SURE` ve `PARL` deliklerinden geçiş hızını, yanma süresini ve maksimum parlaklığı dilediğiniz gibi ayarlayın.
