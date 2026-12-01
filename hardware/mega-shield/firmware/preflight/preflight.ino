// XC2064 Mega Shield rev 0.1 - pre-flight for the XC2064
//
// 1. E-fuse: INA226 (1 ohm shunt) watches VCC_FPGA continuously; above
//    I_LIMIT_UA the TPS22917 is switched off via D4 and stays off (latched).
// 2. Socket test (meant for the EMPTY socket): every FPGA net reachable from
//    the Mega (64 nets via the 1k arrays) is checked for
//      T1 short to GND, T2 bridges to any other net,
//      T3 unexpected pull-up (VCC on), T4 short to +5V (VCC off).
//    All drive is through the 1k arrays, so it is also harmless with a chip in.
//    At power-up it is skipped when DONE/PROG reads LOW: an unconfigured
//    XC2064 holds it low, an empty socket leaves it on its pull-up.
// 3. Monitoring: VCC_FPGA voltage, mean and peak current once per second.
// 4. Bitstream loader (slave serial), fed by ../load_bitstream.py.
// 5. Test I/O for a loaded design (../test_examples.py): drive and read the
//    FPGA nets, clock on P9 from Timer1, pass SW1 on to an FPGA input.
//
// Serial 115200. Commands: s = socket test, c = configuration pin levels,
//                          b = load bitstream, p = power-cycle VCC_FPGA,
//                          o = VCC_FPGA off, r = re-arm e-fuse and power on.
// Test I/O, one line each: w P8 1|0|z   drive a net (z = release)
//                          n P9 256     pulses (low-high-low) on a net
//                          k 10000      clock on P9 in Hz (k 0 = off)
//                          t P8         SW1 pressed -> net High (t = off)
//                          g            read all nets

#include <Wire.h>
#include <util/delay.h>
#include "pins.h"

const uint8_t PIN_VCC_EN = 4;              // TPS22917 ON, 100k pull-up (R8)
const uint8_t PIN_DONE = 37;               // DONE/PROG (U1.45), 10k pull-up
const uint8_t PIN_HDC = 55, PIN_LDC = 57;  // A1 = U1.28, A3 = U1.30
const uint8_t PIN_CCLK = 52, PIN_DIN = 51; // U1.60 (10k pull-up), U1.58; PB1, PB2
const uint8_t PIN_CLK = 12;                // P9 (GCLK pad), OC1B of Timer1
const uint8_t PIN_BTN = 13;                // SW1 via R22, pressed = Low
int8_t fwdIdx = -1;                        // sock[] index SW1 is passed on to, -1 = off
const uint8_t INA = 0x40;
const long I_LIMIT_UA  = 50000;            // e-fuse trip level: 50 mA
const long I_INRUSH_UA = 400000;           // allowed while C1-C3 charge and the XC2064 starts
const unsigned long INRUSH_BLANK_US = 20000; // 5 ms was too short: 62 mA seen at the end of it

bool shield = true;                        // false: no INA226 -> bare Mega pin test
bool tripped = false;
bool vccIsOn = true;                       // R8 turns it on at power-up
unsigned long vccOnSinceUs = 0;
long lastUA = 0, peakUA = 0;
uint8_t inaFailCount = 0;
// Serial output only for a while: the Mega's USB-serial link has been
// failing when the port is closed while data is streaming.
unsigned long monitorUntil = 0;

// ------------------------------------------------------------------ INA226
bool inaWrite(uint8_t reg, uint16_t val) {
  Wire.beginTransmission(INA);
  Wire.write(reg);
  Wire.write((uint8_t)(val >> 8));
  Wire.write((uint8_t)(val & 0xFF));
  return Wire.endTransmission() == 0;
}

bool inaRead(uint8_t reg, uint16_t &val) {
  Wire.beginTransmission(INA);
  Wire.write(reg);
  if (Wire.endTransmission() != 0) return false;
  if (Wire.requestFrom(INA, (uint8_t)2) != 2) return false;
  uint8_t hi = Wire.read();
  uint8_t lo = Wire.read();
  val = ((uint16_t)hi << 8) | lo;
  return true;
}

bool readShuntUA(long &ua) {               // 2.5 uV/LSB over 1 ohm
  uint16_t v;
  if (!inaRead(0x01, v)) return false;
  ua = (long)(int16_t)v * 25 / 10;
  return true;
}

bool readBusMV(long &mv) {                 // 1.25 mV/LSB
  uint16_t v;
  if (!inaRead(0x02, v)) return false;
  mv = (long)v * 125 / 100;
  return true;
}

// ------------------------------------------------------------------ power
void vccOff() {
  clockOff();                              // never drive an unpowered XC2064
  fwdIdx = -1;
  allInput(false);
  digitalWrite(PIN_VCC_EN, LOW);
  pinMode(PIN_VCC_EN, OUTPUT);
  vccIsOn = false;
}

void vccOn() {
  if (tripped) return;
  digitalWrite(PIN_VCC_EN, HIGH);
  pinMode(PIN_VCC_EN, OUTPUT);
  vccIsOn = true;
  vccOnSinceUs = micros();
}

void trip(const __FlashStringHelper *why, long ua) {
  vccOff();
  tripped = true;
  Serial.print(F("!!! E-FUSE TRIPPED ("));
  Serial.print(why);
  Serial.print(F(") I="));
  Serial.print(ua / 1000.0, 2);
  Serial.println(F(" mA -> VCC_FPGA OFF. Send 'r' to re-arm."));
}

// Call as often as possible. Returns false once tripped.
bool guard() {
  if (!shield) return true;
  bool inrush = (micros() - vccOnSinceUs) < INRUSH_BLANK_US;   // time of the reading, not of the check
  long ua;
  if (!readShuntUA(ua)) {
    if (vccIsOn && ++inaFailCount >= 3) trip(F("INA226 not readable"), 0);
    return !tripped;
  }
  inaFailCount = 0;
  lastUA = ua;
  if (ua > peakUA) peakUA = ua;
  if (vccIsOn && !tripped) {
    if (ua > (inrush ? I_INRUSH_UA : I_LIMIT_UA)) trip(inrush ? F("inrush") : F("overcurrent"), ua);
  }
  return !tripped;
}

void guardDelay(unsigned long ms) {
  unsigned long t = millis();
  while (millis() - t < ms) guard();
}

void printPower(const __FlashStringHelper *tag) {
  if (!shield) return;
  long mv = 0, ua = 0;
  readBusMV(mv);
  readShuntUA(ua);
  Serial.print(tag);
  Serial.print(F(" VCC_FPGA="));
  Serial.print(mv / 1000.0, 3);
  Serial.print(F(" V  I="));
  Serial.print(ua / 1000.0, 3);
  Serial.println(F(" mA"));
}

// Off for 300 ms, then on with the e-fuse watching the ramp.
void powerCycle() {
  Serial.println(F("[power] VCC_FPGA off -> on, e-fuse armed"));
  tripped = false;
  vccOff();
  guardDelay(300);
  printPower(F("    off:"));
  peakUA = 0;
  vccOn();
  long inrushPeak = 0;
  while (micros() - vccOnSinceUs < INRUSH_BLANK_US) { guard(); if (lastUA > inrushPeak) inrushPeak = lastUA; }
  peakUA = 0;
  guardDelay(2000);
  Serial.print(F("    inrush peak (first 20 ms, averaged by INA) = "));
  Serial.print(inrushPeak / 1000.0, 2);
  Serial.println(F(" mA"));
  Serial.print(F("    peak 20 ms..2 s = "));
  Serial.print(peakUA / 1000.0, 3);
  Serial.println(F(" mA"));
  printPower(F("    on: "));
}

// ------------------------------------------------------------------ socket test
void allInput(bool pullup) {
  for (uint8_t i = 0; i < N_SOCK; i++) {
    if (!pullup) digitalWrite(sock[i].mega, LOW);    // pull-up off
    pinMode(sock[i].mega, pullup ? INPUT_PULLUP : INPUT);
  }
}

void pinLow(uint8_t i) {
  digitalWrite(sock[i].mega, LOW);                   // PORT=0 first, then drive
  pinMode(sock[i].mega, OUTPUT);
}

void printNet(uint8_t i) {
  Serial.print(sock[i].mname);
  Serial.print('/');
  Serial.print(sock[i].fname);
  Serial.print(F("(U1."));
  Serial.print(sock[i].u1);
  Serial.print(')');
}

// Drive LOW, release without pull-up, read after 20 us.
// A 10k pull-up recharges in < 1 us, a floating net stays LOW.
int dischargeRead(uint8_t i) {
  pinLow(i);
  delayMicroseconds(50);
  pinMode(sock[i].mega, INPUT);
  delayMicroseconds(20);
  return digitalRead(sock[i].mega);
}

int adcAvg(uint8_t p) {
  analogRead(p);
  analogRead(p);
  long s = 0;
  for (uint8_t k = 0; k < 16; k++) s += analogRead(p);
  return s / 16;
}

// Quantify a suspicious net. With the internal pull-up (~35k) a hard short
// to GND behind the 1k array reads ~0.14 V, directly at the Mega pin ~0 V.
void probe(uint8_t i) {
  uint8_t p = sock[i].mega;
  bool ana = p >= A0;
  Serial.print(F("    probe ")); printNet(i); Serial.println();
  pinMode(p, INPUT_PULLUP);
  delay(2);
  if (ana) {
    float v = adcAvg(p) * 5.0 / 1023.0;
    Serial.print(F("      INPUT_PULLUP: ")); Serial.print(v, 3); Serial.print(F(" V"));
    if (v < 4.5) {
      Serial.print(F("  -> ~")); Serial.print(35.0 * v / (5.0 - v), 2);
      Serial.print(F(" kOhm to GND (incl. 1k array if behind it)"));
    }
    Serial.println();
  } else {
    Serial.print(F("      INPUT_PULLUP reads ")); Serial.println(digitalRead(p) ? F("HIGH") : F("LOW"));
  }
  digitalWrite(p, LOW);
  pinMode(p, OUTPUT);
  delayMicroseconds(100);
  pinMode(p, INPUT);
  unsigned long t0 = micros();
  long tHigh = -1;
  while (micros() - t0 < 5000) { if (digitalRead(p)) { tHigh = micros() - t0; break; } }
  Serial.print(F("      released from LOW, no pull-up: "));
  if (tHigh < 0) Serial.println(F("stays LOW for 5 ms"));
  else { Serial.print(F("HIGH after ~")); Serial.print(tHigh); Serial.println(F(" us")); }
  if (ana) {
    delay(20);
    Serial.print(F("      floating after 20 ms: ")); Serial.print(adcAvg(p) * 5.0 / 1023.0, 3); Serial.println(F(" V"));
  }
  pinMode(p, INPUT);
}

void socketTest() {
  uint16_t fails = 0;
  Serial.println();
  Serial.println(shield ? F("===== Socket test (meant for the EMPTY socket) =====")
                        : F("===== Pin test, bare Mega (no shield) ====="));
  if (tripped) { Serial.println(F("e-fuse tripped - skipped")); return; }
  vccOn();
  guardDelay(100);

  bool bad[N_SOCK];                   // nets to probe afterwards
  bool stuckLow[N_SOCK];
  for (uint8_t i = 0; i < N_SOCK; i++) { bad[i] = false; stuckLow[i] = false; }

  // T1
  Serial.println(F("[T1] INPUT_PULLUP, VCC_FPGA on: all 64 nets must read HIGH"));
  allInput(true);
  guardDelay(5);
  for (uint8_t i = 0; i < N_SOCK; i++) {
    if (digitalRead(sock[i].mega) == LOW) {
      Serial.print(F("  [FAIL] ")); printNet(i); Serial.println(F(" reads LOW -> short to GND?"));
      fails++;
      bad[i] = stuckLow[i] = true;
    }
  }

  // T2 (nets stuck LOW in T1 are left out, they would pair with everything)
  Serial.println(F("[T2] Bridge matrix: one net LOW, all others must stay HIGH"));
  uint8_t pa[24], pb[24], np = 0;
  for (uint8_t i = 0; i < N_SOCK; i++) {
    if (stuckLow[i]) continue;
    pinLow(i);
    delayMicroseconds(30);
    for (uint8_t j = 0; j < N_SOCK; j++) {
      if (j == i || stuckLow[j] || digitalRead(sock[j].mega) == HIGH) continue;
      bad[i] = bad[j] = true;
      uint8_t a = min(i, j), b = max(i, j);
      bool known = false;
      for (uint8_t k = 0; k < np; k++) if (pa[k] == a && pb[k] == b) known = true;
      if (known) continue;
      if (np < sizeof(pa)) { pa[np] = a; pb[np] = b; np++; }
      Serial.print(F("  [FAIL] BRIDGE ")); printNet(a); Serial.print(F(" <-> ")); printNet(b); Serial.println();
      fails++;
    }
    pinMode(sock[i].mega, INPUT_PULLUP);
    delayMicroseconds(30);
    if ((i & 7) == 7 && !guard()) return;
  }

  // T3
  Serial.println(shield ? F("[T3] Discharge test, VCC_FPGA on: only the 7 pull-up nets may read HIGH")
                        : F("[T3] Discharge test, bare Mega: every pin must stay LOW"));
  allInput(false);
  for (uint8_t i = 0; i < N_SOCK; i++) {
    int v = dischargeRead(i);
    bool expectHigh = shield && sock[i].pullup;
    if (v == HIGH && !expectHigh) {
      Serial.print(F("  [FAIL] ")); printNet(i); Serial.println(F(" pulled HIGH -> short to VCC/+5V?"));
      fails++;
      bad[i] = true;
    } else if (v == LOW && expectHigh) {
      Serial.print(F("  [FAIL] ")); printNet(i); Serial.println(F(" pull-up to VCC_FPGA missing"));
      fails++;
      bad[i] = true;
    }
  }
  if (!guard()) return;

  // T4
  bool badOff[N_SOCK];
  for (uint8_t i = 0; i < N_SOCK; i++) badOff[i] = false;
  if (shield) {
    Serial.println(F("[T4] Discharge test, VCC_FPGA OFF: every net must read LOW"));
    vccOff();
    guardDelay(100);
    printPower(F("    "));
  }
  for (uint8_t i = 0; shield && i < N_SOCK; i++) {
    if (dischargeRead(i) == HIGH) {
      Serial.print(F("  [FAIL] ")); printNet(i); Serial.println(F(" HIGH with VCC_FPGA off -> short to +5V?"));
      fails++;
      bad[i] = badOff[i] = true;
    }
  }
  if (fails) {
    Serial.println(F("[T5] Probing the failing nets, VCC_FPGA OFF"));
    allInput(false);
    for (uint8_t i = 0; i < N_SOCK; i++) if (badOff[i]) probe(i);
  }
  vccOn();
  guardDelay(100);

  if (fails) {
    Serial.println(F("[T5] Probing the failing nets, VCC_FPGA ON (A13 = good reference)"));
    allInput(false);
    for (uint8_t i = 0; i < N_SOCK; i++) {
      if (bad[i] || sock[i].mega == A13) { probe(i); guard(); }
    }
  }

  allInput(false);                    // leave the socket high-impedance
  printPower(F("[end]"));
  Serial.println(F("===== Socket test summary ====="));
  if (fails == 0) {
    Serial.print(F("SOCKET TEST PASSED: "));
    Serial.print(N_SOCK);
    Serial.println(F(" nets, no short to GND/VCC, no bridges"));
  } else {
    Serial.print(fails);
    Serial.println(F(" PROBLEM(S) FOUND - do not insert the XC2064"));
  }
  Serial.println();
}

// Levels of the configuration pins while the XC2064 waits for its bitstream.
// DONE, HDC and LDC are driven by the chip, the others only by 10k pull-ups.
void configPins() {
  struct CfgPin { uint8_t mega; const char *name; uint8_t expect; };
  const CfgPin cp[] = {
    {PIN_DONE, "DONE/PROG", LOW}, {PIN_HDC, "HDC (A1)", HIGH}, {PIN_LDC, "LDC (A3)", LOW},
    {36, "M0", HIGH}, {50, "M1", HIGH}, {54, "M2 (A0)", HIGH},
    {22, "PWRDWN_N", HIGH}, {53, "RESET_N", HIGH},
  };
  uint8_t bad = 0;
  Serial.println(F("Configuration pins:"));
  for (const CfgPin &p : cp) {
    int v = digitalRead(p.mega);
    Serial.print(F("  ")); Serial.print(p.name); Serial.print(F(" = "));
    Serial.print(v ? F("HIGH") : F("LOW"));
    if (v != p.expect) { Serial.print(F("   <-- expected ")); Serial.print(p.expect ? F("HIGH") : F("LOW")); bad++; }
    Serial.println();
  }
  Serial.println(bad ? F("Unexpected levels, see above.") : F("All as expected for an unconfigured XC2064."));
}

// ------------------------------------------------------------------ bitstream loader
// Slave serial mode (M0 = M1 = M2 = High via the pull-ups): the XC2064 takes
// DIN on each rising edge of CCLK. The XC2000 data book allows a CCLK low time
// of 0.25..5 us, so CCLK idles High and each Low pulse runs with interrupts off.
const uint16_t BS_MAX = 1600;              // XC2064: 12048 bits = 1506 bytes
uint8_t bsBuf[BS_MAX];

void cclkBit(bool din) {
  if (din) PORTB |= _BV(PB2); else PORTB &= ~_BV(PB2);
  _delay_us(1);                            // DIN setup, CCLK high time
  uint8_t s = SREG;
  cli();
  PORTB &= ~_BV(PB1);
  _delay_us(1);                            // CCLK low time
  PORTB |= _BV(PB1);                       // rising edge: DIN is taken
  SREG = s;
}

void loadFail(const __FlashStringHelper *why) {
  Serial.print(F("LOAD FAILED: "));
  Serial.println(why);
}

void loadBitstream() {
  Serial.println(F("[load] send: length (2 bytes, little endian), data, checksum (sum of data bytes)"));
  Serial.setTimeout(3000);
  uint8_t h[2], ck;
  if (Serial.readBytes(h, 2) != 2) return loadFail(F("no length received"));
  uint16_t n = h[0] | (uint16_t)h[1] << 8;
  if (n == 0 || n > BS_MAX) return loadFail(F("length out of range"));
  if (Serial.readBytes(bsBuf, n) != n || Serial.readBytes(&ck, 1) != 1) return loadFail(F("data incomplete"));
  uint8_t sum = 0;
  for (uint16_t i = 0; i < n; i++) sum += bsBuf[i];
  if (sum != ck) return loadFail(F("checksum wrong"));
  Serial.print(F("[load] ")); Serial.print(n); Serial.println(F(" bytes received"));

  // Fresh start: power off clears the configuration (data book: cycle VCC below 0.1 V).
  allInput(false);
  powerCycle();
  if (tripped) return loadFail(F("e-fuse tripped at power-up"));
  if (digitalRead(PIN_DONE) != LOW || digitalRead(PIN_HDC) != HIGH || digitalRead(PIN_LDC) != LOW) {
    configPins();
    return loadFail(F("XC2064 is not waiting for configuration"));
  }

  digitalWrite(PIN_CCLK, HIGH); pinMode(PIN_CCLK, OUTPUT);   // idle High, no edge
  digitalWrite(PIN_DIN, HIGH);  pinMode(PIN_DIN, OUTPUT);
  unsigned long t0 = millis();
  bool ok = true;
  for (uint16_t i = 0; i < n && ok; i++) {
    for (uint8_t m = 0x80; m; m >>= 1) cclkBit(bsBuf[i] & m);   // first bit of the file first
    ok = guard();
  }
  uint8_t extra = 0;                       // start-up needs 3 clocks beyond the length count
  while (ok && digitalRead(PIN_DONE) == LOW && extra < 64) { cclkBit(true); extra++; ok = guard(); }
  unsigned long ms = millis() - t0;
  pinMode(PIN_CCLK, INPUT); digitalWrite(PIN_CCLK, LOW);     // release, the 10k keeps CCLK High
  pinMode(PIN_DIN, INPUT);  digitalWrite(PIN_DIN, LOW);
  if (tripped) return loadFail(F("e-fuse tripped while loading"));

  Serial.print(F("[load] ")); Serial.print((unsigned long)n * 8); Serial.print(F(" bits in "));
  Serial.print(ms); Serial.print(F(" ms, then ")); Serial.print(extra); Serial.println(F(" extra clocks"));
  Serial.print(F("[load] DONE=")); Serial.print(digitalRead(PIN_DONE) ? F("HIGH") : F("LOW"));
  Serial.print(F("  HDC=")); Serial.print(digitalRead(PIN_HDC) ? F("HIGH") : F("LOW"));
  Serial.print(F("  LDC=")); Serial.println(digitalRead(PIN_LDC) ? F("HIGH") : F("LOW"));
  peakUA = 0;
  guardDelay(500);
  if (tripped) return loadFail(F("e-fuse tripped after start-up"));
  printPower(F("[load] running:"));
  Serial.print(F("[load] peak in the first 0.5 s: ")); Serial.print(peakUA / 1000.0, 3); Serial.println(F(" mA"));
  if (digitalRead(PIN_DONE) == LOW) return loadFail(F("DONE stayed LOW"));
  Serial.println(F("LOAD OK: DONE is HIGH, the XC2064 is configured"));
  monitorUntil = millis() + 8000;
}

// ------------------------------------------------------------------ test I/O
int8_t netIndex(String name) {             // "P9" -> index in sock[], -1 if not reachable
  name.trim();
  if (name[0] == 'P' || name[0] == 'p') name.remove(0, 1);
  int u1 = name.toInt();
  for (uint8_t i = 0; i < N_SOCK; i++)
    if (sock[i].u1 == u1) return i;
  return -1;
}

void clockOff() {
  TCCR1A = 0;
  TCCR1B = 0;
  pinMode(PIN_CLK, INPUT);
  digitalWrite(PIN_CLK, LOW);
}

// CTC mode, OC1B toggles once per period: f = 16 MHz / (2 * prescaler * (OCR1A + 1))
bool clockOn(unsigned long hz) {
  const uint16_t pre[] = {1, 8, 64, 256, 1024};
  for (uint8_t k = 0; k < 5; k++) {
    unsigned long top = F_CPU / (2UL * pre[k] * hz);
    if (top < 1 || top > 65536UL) continue;
    TCCR1B = 0;
    TCCR1A = _BV(COM1B0);
    OCR1A = top - 1;
    OCR1B = 0;
    TCNT1 = 0;
    TCCR1B = _BV(WGM12) | (k + 1);
    pinMode(PIN_CLK, OUTPUT);
    Serial.print(F("OK clock on P9: "));
    Serial.print(F_CPU / (2.0 * pre[k] * top), 1);
    Serial.println(F(" Hz"));
    return true;
  }
  return false;
}

void testCommand(char c) {
  String a = Serial.readStringUntil('\n');
  a.trim();
  int sp = a.indexOf(' ');
  String net = sp < 0 ? a : a.substring(0, sp);
  String arg = sp < 0 ? String() : a.substring(sp + 1);
  arg.trim();
  int8_t i = netIndex(net);
  if (!vccIsOn && c != 'g') { Serial.println(F("ERR VCC_FPGA is off")); return; }

  if (c == 'g') {
    Serial.print(F("NETS"));
    for (uint8_t j = 0; j < N_SOCK; j++) {
      Serial.print(F(" P")); Serial.print(sock[j].u1); Serial.print('=');
      Serial.print(digitalRead(sock[j].mega));
    }
    Serial.println();
  } else if (c == 'k') {
    unsigned long hz = a.toInt();
    if (sock[netIndex(F("P9"))].mega != PIN_CLK) { Serial.println(F("ERR P9 is not on D12")); return; }
    clockOff();
    if (hz == 0) Serial.println(F("OK clock off"));
    else if (!clockOn(hz)) Serial.println(F("ERR frequency out of range"));
  } else if (c == 't') {
    if (a.length() == 0) { fwdIdx = -1; Serial.println(F("OK SW1 not passed on")); return; }
    if (i < 0) { Serial.println(F("ERR unknown net")); return; }
    fwdIdx = i;
    pinMode(PIN_BTN, INPUT_PULLUP);
    digitalWrite(sock[i].mega, digitalRead(PIN_BTN) == LOW ? HIGH : LOW);
    pinMode(sock[i].mega, OUTPUT);
    Serial.print(F("OK SW1 -> ")); Serial.println(sock[i].fname);
  } else if (i < 0) {
    Serial.println(F("ERR unknown net"));
  } else if (c == 'w') {
    uint8_t p = sock[i].mega;
    if (i == fwdIdx) fwdIdx = -1;
    if (arg == "z") { pinMode(p, INPUT); digitalWrite(p, LOW); }
    else { digitalWrite(p, arg.toInt() ? HIGH : LOW); pinMode(p, OUTPUT); }
    Serial.println(F("OK"));
  } else if (c == 'n') {
    uint8_t p = sock[i].mega;
    long count = arg.toInt();
    digitalWrite(p, LOW);
    pinMode(p, OUTPUT);
    for (long k = 0; k < count; k++) {
      digitalWrite(p, HIGH);
      delayMicroseconds(2);
      digitalWrite(p, LOW);
      delayMicroseconds(2);
      if ((k & 255) == 255 && !guard()) break;
    }
    Serial.println(tripped ? F("ERR e-fuse tripped") : F("OK"));
  }
}

// SW1 (active Low, 20 ms debounce) -> FPGA net High while pressed.
void forwardButton() {
  static uint8_t raw = HIGH, stable = HIGH;
  static unsigned long since = 0;
  if (fwdIdx < 0) return;
  uint8_t r = digitalRead(PIN_BTN);
  if (r != raw) { raw = r; since = millis(); return; }
  if (r == stable || millis() - since < 20) return;
  stable = r;
  digitalWrite(sock[fwdIdx].mega, stable == LOW ? HIGH : LOW);
  if (stable == LOW) { Serial.print(F("SW1 pressed -> ")); Serial.println(sock[fwdIdx].fname); }
}

// ------------------------------------------------------------------ main
void setup() {
  // Socket nets high-impedance without pull-ups: never back-feed the FPGA.
  allInput(false);
  pinMode(PIN_VCC_EN, INPUT);         // as during the bootloader: R8 keeps it on

  Serial.begin(115200);
  Wire.begin();
  Wire.setClock(400000);
  Wire.setWireTimeout(5000, true);
  inaWrite(0x00, 0x8000);             // reset
  delay(2);
  inaWrite(0x00, 0x4207);             // AVG=4, 140 us + 140 us, continuous (~1.1 ms)
  delay(3);

  Serial.println();
  Serial.println(F("===== XC2064 pre-flight ====="));
  Wire.beginTransmission(INA);
  shield = (Wire.endTransmission() == 0);
  if (!shield) {
    Serial.println(F("NO SHIELD (INA226 not found): testing the bare Mega pins"));
    pinMode(PIN_VCC_EN, INPUT);
    socketTest();
    Serial.println(F("Done. Send s to repeat."));
    return;
  }
  Serial.print(F("e-fuse limit "));
  Serial.print(I_LIMIT_UA / 1000);
  Serial.println(F(" mA"));
  printPower(F("[boot] on since power-up (R8):"));
  vccOn();
  vccOnSinceUs = micros() - INRUSH_BLANK_US;   // already charged, no blanking
  guard();

  powerCycle();
  if (digitalRead(PIN_DONE) == LOW) {
    Serial.println(F("DONE/PROG is LOW: XC2064 inserted, waiting for configuration."));
    Serial.println(F("Socket test skipped (meant for the empty socket, s runs it anyway)."));
    configPins();
  } else {
    socketTest();
  }
  Serial.println(F("Monitoring 8 s (then quiet; m = 30 s more)."));
  Serial.println(F("Commands: s=socket test  c=config pins  b=load bitstream  p=power-cycle  o=off  r=re-arm  m=monitor"));
  Serial.println(F("Test I/O: w P8 1|0|z  n P9 256  k 10000  t P8  g"));
  monitorUntil = millis() + 8000;
}

void loop() {
  static unsigned long tPrint = 0;
  static long sumUA = 0, pkUA = 0;
  static uint16_t n = 0;

  guard();
  sumUA += lastUA;
  n++;
  if (lastUA > pkUA) pkUA = lastUA;

  if (Serial.available()) {
    char c = Serial.read() | 0x20;
    if (c == 's') socketTest();
    else if (c == 'p') powerCycle();
    else if (c == 'o') { vccOff(); Serial.println(F("VCC_FPGA off")); }
    else if (c == 'r') { tripped = false; powerCycle(); }
    else if (c == 'm') monitorUntil = millis() + 30000;
    else if (c == 'c') configPins();
    else if (c == 'b') loadBitstream();
    else if (c == 'w' || c == 'n' || c == 'k' || c == 't' || c == 'g') testCommand(c);
    sumUA = 0; pkUA = 0; n = 0;
  }
  forwardButton();

  if (millis() - tPrint >= 1000) {
    if (!shield || (long)(millis() - monitorUntil) >= 0) { tPrint = millis(); sumUA = 0; pkUA = 0; n = 0; return; }
    tPrint = millis();
    long mv = 0;
    readBusMV(mv);
    Serial.print(F("VCC_FPGA="));
    Serial.print(mv / 1000.0, 3);
    Serial.print(F(" V  I_avg="));
    Serial.print(n ? (sumUA / n) / 1000.0 : 0, 3);
    Serial.print(F(" mA  I_peak="));
    Serial.print(pkUA / 1000.0, 3);
    Serial.print(F(" mA"));
    if (tripped) Serial.print(F("  [E-FUSE TRIPPED]"));
    else if (!vccIsOn) Serial.print(F("  [OFF]"));
    Serial.println();
    sumUA = 0; pkUA = 0; n = 0;
  }
}
