/*
 * ============================================================================
 *  16 KANALLI AKILLI MERDİVEN AYDINLATMA SİSTEMİ (Arduino Nano + PCA9685)
 * ============================================================================
 *  Donanım Özellikleri:
 *   - MCU        : Arduino Nano v3 (ATmega328P, 5V / 16MHz)
 *   - PWM Sürücü : PCA9685 (16 Kanal, 12-bit PWM @ 1000 Hz, I2C Adres: 0x40)
 *   - Çıkış Katı : 16x AO3400A Logic-Level N-MOSFET (Kanal başı 1A sürekli,
 *                  1.5A PTC sigorta korumalı, 12V LED şerit uyumlu)
 *   - Sensörler  : Alt IR/PIR Sensör (D2), Üst IR/PIR Sensör (D3), LDR (A0)
 *   - Ayarlar    : RV1 Hız (A1), RV2 Yanma Süresi (A2), RV3 Parlaklık (A3)
 *   - Kontrol    : SW1 Mod/Test Butonu (D4), ~OE Güvenli Çıkış Aktif (D8)
 *   - Göstergeler: Durum LED (D5), Alt Sensör LED (D6), Üst Sensör LED (D7)
 *
 *  Özellikler:
 *   - Aşağıdan yukarı ve yukarıdan aşağı yönlü yumuşak (gamma düzeltmeli) geçiş
 *   - Karşılıklı geçiş desteği (iki sensör de tetiklenirse süre sıfırlanır)
 *   - Ortam ışığı (LDR) algılama ile sadece karanlıkta çalışma (opsiyonel)
 *   - Gece lambası modu (ilk ve son basamak kısık %5 parlaklıkta sürekli yanar)
 *   - Buton ile: Kısa basış = Manuel Sürekli Açık/Otomatik geçişi
 *                Uzun basış (2 sn) = 16 Kanal Sıralı Test Modu
 *   - Harici kütüphane gerektirmez (yalnızca standart Arduino Wire.h kullanır)
 * ============================================================================
 */

#include <Wire.h>

// ------------------------- KULLANICI YAPILANDIRMASI -------------------------
#define NUM_STEPS               16      // Toplam basamak sayısı (1..16)
#define PCA9685_ADDR            0x40    // PCA9685 I2C adresi (A0..A5 = GND)
#define PWM_FREQ_HZ             1000    // Titreşimsiz LED PWM frekansı (Hz)

// IR Sensör mantığı:
// E18-D80NK (NPN) veya çoğu IR engel sensörü algıladığında LOW (0V) verir -> true
// HC-SR501 PIR sensör algıladığında HIGH (3.3V/5V) verir -> false
#define SENSOR_ACTIVE_LOW       true

// Gece lambası modu: Bekleme durumunda 1. ve 16. basamak kısık yansın mı?
#define ENABLE_NIGHT_LIGHT      true
#define NIGHT_LIGHT_LEVEL       140     // 0..4095 arası (~%3.5 parlaklık)

// LDR (Ortam Işığı) eşiği: 0 = LDR devre dışı (her zaman çalışır)
// LDR bağlıysa karanlıkta ADC değeri düşer (ör. < 450 karanlık)
#define USE_LDR_SENSOR          false
#define LDR_DARK_THRESHOLD      450
#define LDR_HYSTERESIS          60

// ---------------------------- PIN TANIMLAMALARI -----------------------------
const uint8_t PIN_SENS_BOT = 2;   // Alt IR sensör (INT0)
const uint8_t PIN_SENS_TOP = 3;   // Üst IR sensör (INT1)
const uint8_t PIN_BTN_MODE = 4;   // Mod / Test butonu (dahili pull-up)
const uint8_t PIN_LED_STAT = 5;   // Durum gösterge LED'i
const uint8_t PIN_LED_BOT  = 6;   // Alt sensör gösterge LED'i
const uint8_t PIN_LED_TOP  = 7;   // Üst sensör gösterge LED'i
const uint8_t PIN_PCA_OE   = 8;   // PCA9685 ~OE (LOW = çıkışlar aktif)

const uint8_t PIN_LDR      = A0;  // Ortam ışık sensörü
const uint8_t PIN_POT_SPD  = A1;  // RV1: Basamak geçiş hızı
const uint8_t PIN_POT_HOLD = A2;  // RV2: Açık kalma süresi
const uint8_t PIN_POT_BRT  = A3;  // RV3: Maksimum parlaklık

// ---------------------------- PCA9685 KAYITLARI -----------------------------
#define PCA_MODE1       0x00
#define PCA_MODE2       0x01
#define PCA_LED0_ON_L   0x06
#define PCA_ALL_OFF_L   0xFC
#define PCA_PRESCALE    0xFE

// --------------------------- DURUM MAKİNESİ ---------------------------------
enum SystemState : uint8_t {
  STATE_IDLE = 0,
  STATE_FADING_IN_UP,     // Alt -> Üst sırayla yanıyor
  STATE_FADING_IN_DOWN,   // Üst -> Alt sırayla yanıyor
  STATE_HOLDING,          // Tüm basamaklar açık, süre bekleniyor
  STATE_FADING_OUT_UP,    // Alt -> Üst sırayla sönüyor
  STATE_FADING_OUT_DOWN,  // Üst -> Alt sırayla sönüyor
  STATE_MANUAL_ON,        // Manuel sürekli açık modu
  STATE_TEST_MODE         // 16 kanal sıralı donanım test modu
};

SystemState state = STATE_IDLE;
bool lastDirUp = true;                // Son tetikleme yönü (true = alttan üste)
bool isDark = true;                   // LDR karanlık bayrağı

// Kanal başına hedef ve anlık doğrusal parlaklık (0.0 .. 1.0)
float chCurrent[NUM_STEPS];
float chTarget[NUM_STEPS];
uint16_t chLastPwm[NUM_STEPS];

// Zamanlayıcılar
unsigned long stateStartMs = 0;
unsigned long holdStartMs  = 0;
unsigned long lastFrameMs  = 0;
unsigned long lastPotMs    = 0;
unsigned long lastBlinkMs  = 0;

// Trimpotlardan okunan canlı parametreler
uint16_t stepDelayMs  = 180;   // Basamaklar arası gecikme (50 .. 450 ms)
uint16_t fadeTimeMs   = 450;   // Tek basamağın 0->100% yanma süresi (ms)
uint32_t holdTimeMs   = 12000; // Tüm basamakların açık kalma süresi (3 .. 45 sn)
uint16_t maxPwmValue  = 4095;  // Maksimum PWM parlaklık (600 .. 4095)

// Buton debounce değişkenleri
bool btnPrev = HIGH;
unsigned long btnPressMs = 0;
bool btnLongHandled = false;

// ============================================================================
//  PCA9685 SÜRÜCÜ FONKSİYONLARI
// ============================================================================

void pcaWrite8(uint8_t reg, uint8_t val) {
  Wire.beginTransmission(PCA9685_ADDR);
  Wire.write(reg);
  Wire.write(val);
  Wire.endTransmission();
}

uint8_t pcaRead8(uint8_t reg) {
  Wire.beginTransmission(PCA9685_ADDR);
  Wire.write(reg);
  Wire.endTransmission();
  Wire.requestFrom((uint8_t)PCA9685_ADDR, (uint8_t)1);
  return Wire.available() ? Wire.read() : 0;
}

void pcaInit(uint16_t freqHz) {
  Wire.begin();
  Wire.setClock(400000UL); // 400 kHz Fast-Mode I2C

  // Yazılımsal reset / uyku
  pcaWrite8(PCA_MODE1, 0x10); // SLEEP = 1
  delay(5);

  // Prescale hesabı: round(25MHz / (4096 * freq)) - 1
  float prescaleVal = (25000000.0f / (4096.0f * (float)freqHz)) - 1.0f;
  uint8_t prescale = (uint8_t)(prescaleVal + 0.5f);
  if (prescale < 3) prescale = 3;

  pcaWrite8(PCA_PRESCALE, prescale);
  // OUTDRV = 1 (totem-pole çıkış, MOSFET gate sürmek için gerekli)
  pcaWrite8(PCA_MODE2, 0x04);
  // AI = 1 (auto-increment), SLEEP = 0
  pcaWrite8(PCA_MODE1, 0x20);
  delay(5);
  // RESTART = 1
  pcaWrite8(PCA_MODE1, 0xA0);

  // Başlangıçta tüm kanalları kapat
  for (uint8_t i = 0; i < NUM_STEPS; i++) {
    chCurrent[i] = 0.0f;
    chTarget[i]  = 0.0f;
    chLastPwm[i] = 0xFFFF;
    pcaSetPwm(i, 0);
  }
}

void pcaSetPwm(uint8_t ch, uint16_t val) {
  if (ch >= 16) return;
  if (val > 4095) val = 4095;
  if (chLastPwm[ch] == val) return;
  chLastPwm[ch] = val;

  uint16_t onVal = 0;
  uint16_t offVal = 0;

  if (val == 0) {
    onVal = 0;
    offVal = 4096; // FULL_OFF biti
  } else if (val >= 4095) {
    onVal = 4096;  // FULL_ON biti
    offVal = 0;
  } else {
    // Faz kaydırma (staggering): 16 kanal aynı anda anahtarlama yapmasın,
    // 12V hattındaki ani akım darbelerini (EMI/ripple) azaltır.
    onVal  = (uint16_t)ch * 256U;
    offVal = (onVal + val) & 0x0FFF;
  }

  Wire.beginTransmission(PCA9685_ADDR);
  Wire.write(PCA_LED0_ON_L + 4 * ch);
  Wire.write(onVal & 0xFF);
  Wire.write((onVal >> 8) & 0x1F);
  Wire.write(offVal & 0xFF);
  Wire.write((offVal >> 8) & 0x1F);
  Wire.endTransmission();
}

// İnsan gözü için Gamma 2.2 düzeltmesi (doğal yumuşak geçiş)
uint16_t linearToGammaPwm(float x, uint16_t maxVal) {
  if (x <= 0.0f) return 0;
  if (x >= 1.0f) return maxVal;
  // Hızlı gamma ~2.2 yaklaşımı: x^2.2 ~= x * x * sqrt(x)^0.4 -> x*x*(0.8 + 0.2*x)
  float g = x * x * (0.75f + 0.25f * x);
  uint16_t pwm = (uint16_t)(g * (float)maxVal + 0.5f);
  return (pwm > maxVal) ? maxVal : pwm;
}

// ============================================================================
//  SENSÖR VE GİRİŞ OKUMA
// ============================================================================

bool readSensor(uint8_t pin) {
  bool raw = digitalRead(pin);
  return SENSOR_ACTIVE_LOW ? (!raw) : raw;
}

void updateControls(unsigned long now) {
  if (now - lastPotMs < 150) return;
  lastPotMs = now;

  int rawSpd  = analogRead(PIN_POT_SPD);
  int rawHold = analogRead(PIN_POT_HOLD);
  int rawBrt  = analogRead(PIN_POT_BRT);

  stepDelayMs = (uint16_t)map(rawSpd, 0, 1023, 60, 420);
  fadeTimeMs  = stepDelayMs * 2 + 180;
  holdTimeMs  = (uint32_t)map(rawHold, 0, 1023, 3000, 45000);
  maxPwmValue = (uint16_t)map(rawBrt, 0, 1023, 600, 4095);

  if (USE_LDR_SENSOR) {
    int ldr = analogRead(PIN_LDR);
    if (isDark && ldr > (LDR_DARK_THRESHOLD + LDR_HYSTERESIS)) {
      isDark = false;
    } else if (!isDark && ldr < (LDR_DARK_THRESHOLD - LDR_HYSTERESIS)) {
      isDark = true;
    }
  } else {
    isDark = true;
  }
}

void handleButton(unsigned long now) {
  bool cur = digitalRead(PIN_BTN_MODE);

  if (btnPrev == HIGH && cur == LOW) {
    btnPressMs = now;
    btnLongHandled = false;
  } else if (cur == LOW && !btnLongHandled && (now - btnPressMs >= 2000)) {
    // Uzun basış: 16 Kanal Test Modu
    btnLongHandled = true;
    state = STATE_TEST_MODE;
    stateStartMs = now;
  } else if (btnPrev == LOW && cur == HIGH) {
    if (!btnLongHandled && (now - btnPressMs >= 40)) {
      // Kısa basış: Manuel Sürekli Açık <-> Otomatik geçişi
      if (state == STATE_MANUAL_ON || state == STATE_TEST_MODE) {
        state = STATE_IDLE;
      } else {
        state = STATE_MANUAL_ON;
      }
      stateStartMs = now;
    }
  }
  btnPrev = cur;
}

// ============================================================================
//  ANİMASYON VE DURUM MAKİNESİ
// ============================================================================

void setIdleTargets() {
  for (uint8_t i = 0; i < NUM_STEPS; i++) {
    chTarget[i] = 0.0f;
  }
  if (ENABLE_NIGHT_LIGHT && isDark) {
    float nl = (float)NIGHT_LIGHT_LEVEL / (float)maxPwmValue;
    if (nl > 0.25f) nl = 0.25f;
    chTarget[0] = nl;
    chTarget[NUM_STEPS - 1] = nl;
  }
}

void triggerUp(unsigned long now) {
  lastDirUp = true;
  state = STATE_FADING_IN_UP;
  stateStartMs = now;
}

void triggerDown(unsigned long now) {
  lastDirUp = false;
  state = STATE_FADING_IN_DOWN;
  stateStartMs = now;
}

void updateStateMachine(unsigned long now, bool botTrig, bool topTrig) {
  switch (state) {
    case STATE_IDLE:
      setIdleTargets();
      if (isDark) {
        if (botTrig)      triggerUp(now);
        else if (topTrig) triggerDown(now);
      }
      break;

    case STATE_FADING_IN_UP: {
      unsigned long elapsed = now - stateStartMs;
      bool allActive = true;
      for (uint8_t i = 0; i < NUM_STEPS; i++) {
        unsigned long tOn = (unsigned long)i * stepDelayMs;
        if (elapsed >= tOn) {
          chTarget[i] = 1.0f;
        } else {
          allActive = false;
        }
      }
      if (allActive && chCurrent[NUM_STEPS - 1] >= 0.99f) {
        state = STATE_HOLDING;
        holdStartMs = now;
      }
      break;
    }

    case STATE_FADING_IN_DOWN: {
      unsigned long elapsed = now - stateStartMs;
      bool allActive = true;
      for (uint8_t i = 0; i < NUM_STEPS; i++) {
        uint8_t idx = (NUM_STEPS - 1) - i;
        unsigned long tOn = (unsigned long)i * stepDelayMs;
        if (elapsed >= tOn) {
          chTarget[idx] = 1.0f;
        } else {
          allActive = false;
        }
      }
      if (allActive && chCurrent[0] >= 0.99f) {
        state = STATE_HOLDING;
        holdStartMs = now;
      }
      break;
    }

    case STATE_HOLDING:
      for (uint8_t i = 0; i < NUM_STEPS; i++) chTarget[i] = 1.0f;
      // Sensör tekrar tetiklenirse bekleme süresini yenile
      if (botTrig || topTrig) {
        holdStartMs = now;
      }
      if (now - holdStartMs >= holdTimeMs) {
        state = lastDirUp ? STATE_FADING_OUT_UP : STATE_FADING_OUT_DOWN;
        stateStartMs = now;
      }
      break;

    case STATE_FADING_OUT_UP: {
      if (botTrig) { triggerUp(now); break; }
      if (topTrig) { triggerDown(now); break; }
      unsigned long elapsed = now - stateStartMs;
      bool allOff = true;
      for (uint8_t i = 0; i < NUM_STEPS; i++) {
        unsigned long tOff = (unsigned long)i * stepDelayMs;
        if (elapsed >= tOff) {
          float idleLvl = (ENABLE_NIGHT_LIGHT && isDark && (i == 0 || i == NUM_STEPS - 1))
                          ? min(0.25f, (float)NIGHT_LIGHT_LEVEL / (float)maxPwmValue)
                          : 0.0f;
          chTarget[i] = idleLvl;
        } else {
          allOff = false;
        }
      }
      if (allOff && chCurrent[NUM_STEPS - 1] <= chTarget[NUM_STEPS - 1] + 0.01f) {
        state = STATE_IDLE;
      }
      break;
    }

    case STATE_FADING_OUT_DOWN: {
      if (botTrig) { triggerUp(now); break; }
      if (topTrig) { triggerDown(now); break; }
      unsigned long elapsed = now - stateStartMs;
      bool allOff = true;
      for (uint8_t i = 0; i < NUM_STEPS; i++) {
        uint8_t idx = (NUM_STEPS - 1) - i;
        unsigned long tOff = (unsigned long)i * stepDelayMs;
        if (elapsed >= tOff) {
          float idleLvl = (ENABLE_NIGHT_LIGHT && isDark && (idx == 0 || idx == NUM_STEPS - 1))
                          ? min(0.25f, (float)NIGHT_LIGHT_LEVEL / (float)maxPwmValue)
                          : 0.0f;
          chTarget[idx] = idleLvl;
        } else {
          allOff = false;
        }
      }
      if (allOff && chCurrent[0] <= chTarget[0] + 0.01f) {
        state = STATE_IDLE;
      }
      break;
    }

    case STATE_MANUAL_ON:
      for (uint8_t i = 0; i < NUM_STEPS; i++) chTarget[i] = 1.0f;
      break;

    case STATE_TEST_MODE: {
      unsigned long elapsed = now - stateStartMs;
      uint16_t stepIdx = (uint16_t)(elapsed / 350UL);
      if (stepIdx >= NUM_STEPS) {
        state = STATE_IDLE;
      } else {
        for (uint8_t i = 0; i < NUM_STEPS; i++) {
          chTarget[i] = (i == stepIdx) ? 1.0f : 0.0f;
        }
      }
      break;
    }
  }
}

void renderChannels(unsigned long now) {
  const unsigned long dt = now - lastFrameMs;
  if (dt < 10) return; // ~100 FPS yumuşak güncelleme
  lastFrameMs = now;

  float maxDelta = (float)dt / (float)fadeTimeMs;
  if (maxDelta > 0.25f) maxDelta = 0.25f;

  for (uint8_t i = 0; i < NUM_STEPS; i++) {
    float diff = chTarget[i] - chCurrent[i];
    if (diff > maxDelta)       chCurrent[i] += maxDelta;
    else if (diff < -maxDelta) chCurrent[i] -= maxDelta;
    else                       chCurrent[i]  = chTarget[i];

    uint16_t pwm = linearToGammaPwm(chCurrent[i], maxPwmValue);
    pcaSetPwm(i, pwm);
  }
}

void updateStatusLed(unsigned long now) {
  if (state == STATE_IDLE) {
    // Beklemede yavaş kalp atışı
    if (now - lastBlinkMs >= 1500) {
      lastBlinkMs = now;
      digitalWrite(PIN_LED_STAT, !digitalRead(PIN_LED_STAT));
    }
  } else if (state == STATE_TEST_MODE) {
    if (now - lastBlinkMs >= 150) {
      lastBlinkMs = now;
      digitalWrite(PIN_LED_STAT, !digitalRead(PIN_LED_STAT));
    }
  } else {
    digitalWrite(PIN_LED_STAT, HIGH);
  }
}

// ============================================================================
//  SETUP & LOOP
// ============================================================================

void setup() {
  // Güvenlik: Başlangıçta PCA9685 çıkışlarını donanımsal olarak kapalı tut (~OE = HIGH)
  pinMode(PIN_PCA_OE, OUTPUT);
  digitalWrite(PIN_PCA_OE, HIGH);

  pinMode(PIN_SENS_BOT, INPUT_PULLUP);
  pinMode(PIN_SENS_TOP, INPUT_PULLUP);
  pinMode(PIN_BTN_MODE, INPUT_PULLUP);

  pinMode(PIN_LED_STAT, OUTPUT);
  pinMode(PIN_LED_BOT,  OUTPUT);
  pinMode(PIN_LED_TOP,  OUTPUT);

  digitalWrite(PIN_LED_STAT, HIGH);
  digitalWrite(PIN_LED_BOT,  LOW);
  digitalWrite(PIN_LED_TOP,  LOW);

  pcaInit(PWM_FREQ_HZ);

  // İlk trimpot değerlerini oku
  lastPotMs = 0;
  updateControls(millis() + 200);

  // Tüm çıkışlar 0'landıktan sonra PCA9685 çıkışlarını aktif et (~OE = LOW)
  digitalWrite(PIN_PCA_OE, LOW);
  digitalWrite(PIN_LED_STAT, LOW);
}

void loop() {
  unsigned long now = millis();

  updateControls(now);
  handleButton(now);

  bool botTrig = readSensor(PIN_SENS_BOT);
  bool topTrig = readSensor(PIN_SENS_TOP);

  digitalWrite(PIN_LED_BOT, botTrig ? HIGH : LOW);
  digitalWrite(PIN_LED_TOP, topTrig ? HIGH : LOW);

  updateStateMachine(now, botTrig, topTrig);
  renderChannels(now);
  updateStatusLed(now);
}
