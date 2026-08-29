#pragma once
// Soft (bit-banged) I2C + SHT30 driver for the Broadlink RM4 mini.
//
// The RM4 mini has no onboard sensor — temperature/humidity comes from the
// Broadlink HTS2 sensor cable, whose SHT3x-class sensor talks I2C over the
// micro-USB connector's D+/D- lines. Stock firmware reports "th_support 1"
// with a soft I2C implementation; the RTL8720CF GPIOs routed to the USB data
// pins are not publicly documented, so this driver auto-detects them by
// probing every unused pin pair for a sensor ACK.
//
// LibreTiny's hardware Wire (I2C) is broken/unfinished on ambz2, hence the
// bit-bang approach — same reasoning as ir_tx.h for the IR transmitter.
//
// Open-drain emulation: a line is driven low with OUTPUT/LOW and released
// via INPUT_PULLUP, so probing a wrong pin pair can never short anything.

#include "esphome.h"

// Pins already claimed by the board (never probed):
//   PA0  boot strap / IOA0 pad     PA4  IR TX          PA7  status LED
//   PA13 boot strap / IOA13 pad    PA15 network button / UART2 RX
//   PA16 UART2 TX                  PA18 IR RX          PA19 keypad button
//
// PA0 and PA13 are the RTL8720CF strapping pins and are broken out as the
// IOA0/IOA13 test pads, so they are programming pins rather than sensor
// lines. Driving them low mid-scan would pick a different boot mode if a
// reset landed at the wrong moment, so they stay out of the list.
static const uint8_t I2C_CANDIDATE_PINS[] = {1, 2, 3, 8, 9, 10, 11, 12, 14, 17, 20, 23};
static const uint8_t I2C_CANDIDATE_COUNT = sizeof(I2C_CANDIDATE_PINS);

// I2C addresses to probe. Strings recovered from the stock firmware dump
// ("sht30" and "shtc3", adjacent at 0xcf4ce, alongside dna_i2csoft_master_init)
// show Broadlink supports BOTH sensor families, so the HTS2 cable may hold
// either: SHT3x at 0x44/0x45, or SHTC3 at 0x70. The rest are other common
// temp/humidity parts, probed last as a fallback.
#define ADDR_SHTC3 0x70
static const uint8_t I2C_PROBE_ADDRS[] = {0x44, 0x45, ADDR_SHTC3, 0x40, 0x38, 0x5C};

// Known-good mapping, found by the auto-scan on RM4_MINI-MAIN-V4.0.1 with a
// Broadlink HTS2 sensor cable:  SHTC3 @ 0x70, SDA = PA3, SCL = PA17.
// Seeding these skips the 132-pair scan on every boot. If the sensor ever
// stops ACKing (different cable, or none plugged in), sht30_read() resets
// these to -1 and i2c_autodetect() falls back to a full scan automatically.
static int i2c_sda = 3;
static int i2c_scl = 17;
static uint8_t i2c_addr = ADDR_SHTC3;

#define I2C_DELAY_US 10  // ~50kHz half-period — slow and reliable for soft I2C

static inline void i2c_release(int pin) { pinMode(pin, INPUT_PULLUP); }
static inline void i2c_drive_low(int pin) {
  digitalWrite(pin, LOW);
  pinMode(pin, OUTPUT);
  digitalWrite(pin, LOW);
}

static inline bool i2c_scl_high(int scl) {
  i2c_release(scl);
  delayMicroseconds(I2C_DELAY_US);
  // Allow clock stretching, with timeout
  for (int i = 0; i < 100 && digitalRead(scl) == LOW; i++)
    delayMicroseconds(10);
  return digitalRead(scl) != LOW;
}

static void i2c_start(int sda, int scl) {
  i2c_release(sda);
  i2c_scl_high(scl);
  i2c_drive_low(sda);
  delayMicroseconds(I2C_DELAY_US);
  i2c_drive_low(scl);
  delayMicroseconds(I2C_DELAY_US);
}

static void i2c_stop(int sda, int scl) {
  i2c_drive_low(sda);
  delayMicroseconds(I2C_DELAY_US);
  i2c_scl_high(scl);
  i2c_release(sda);
  delayMicroseconds(I2C_DELAY_US);
}

// Returns true if the slave ACKed
static bool i2c_write_byte(int sda, int scl, uint8_t b) {
  for (int i = 7; i >= 0; i--) {
    if (b & (1 << i))
      i2c_release(sda);
    else
      i2c_drive_low(sda);
    delayMicroseconds(I2C_DELAY_US);
    i2c_scl_high(scl);
    i2c_drive_low(scl);
    delayMicroseconds(I2C_DELAY_US);
  }
  // ACK bit: release SDA, clock once, low = ACK
  i2c_release(sda);
  delayMicroseconds(I2C_DELAY_US);
  i2c_scl_high(scl);
  bool ack = digitalRead(sda) == LOW;
  i2c_drive_low(scl);
  delayMicroseconds(I2C_DELAY_US);
  return ack;
}

static uint8_t i2c_read_byte(int sda, int scl, bool ack) {
  uint8_t b = 0;
  i2c_release(sda);
  for (int i = 7; i >= 0; i--) {
    i2c_scl_high(scl);
    if (digitalRead(sda) != LOW)
      b |= (1 << i);
    i2c_drive_low(scl);
    delayMicroseconds(I2C_DELAY_US);
  }
  if (ack)
    i2c_drive_low(sda);
  else
    i2c_release(sda);
  delayMicroseconds(I2C_DELAY_US);
  i2c_scl_high(scl);
  i2c_drive_low(scl);
  i2c_release(sda);
  delayMicroseconds(I2C_DELAY_US);
  return b;
}

// Probe: does any device ACK its address on this pin pair?
static bool i2c_probe(int sda, int scl, uint8_t addr) {
  i2c_start(sda, scl);
  bool ack = i2c_write_byte(sda, scl, (addr << 1) | 0);
  i2c_stop(sda, scl);
  return ack;
}

// Leave both pins as harmless inputs after touching them
static void i2c_release_pair(int sda, int scl) {
  pinMode(sda, INPUT);
  pinMode(scl, INPUT);
}

// Scan all candidate pin pairs for a sensor. Logs and remembers the first hit.
// Returns true if a sensor was found (now or previously).
static bool i2c_autodetect() {
  if (i2c_sda >= 0)
    return true;
  ESP_LOGI("sht30", "Scanning %d candidate pin pairs for I2C sensor...", I2C_CANDIDATE_COUNT * (I2C_CANDIDATE_COUNT - 1));
  for (uint8_t a = 0; a < I2C_CANDIDATE_COUNT; a++) {
    for (uint8_t b = 0; b < I2C_CANDIDATE_COUNT; b++) {
      if (a == b)
        continue;
      int sda = I2C_CANDIDATE_PINS[a], scl = I2C_CANDIDATE_PINS[b];
      // Skip pairs where the "bus" reads stuck low (not pulled up / in use)
      i2c_release(sda);
      i2c_release(scl);
      delayMicroseconds(50);
      if (digitalRead(sda) == LOW || digitalRead(scl) == LOW) {
        i2c_release_pair(sda, scl);
        continue;
      }
      for (uint8_t k = 0; k < sizeof(I2C_PROBE_ADDRS); k++) {
        if (i2c_probe(sda, scl, I2C_PROBE_ADDRS[k])) {
          // False positives happen if SDA is shorted/stuck — verify the
          // sensor does NOT ack a bogus address too.
          if (i2c_probe(sda, scl, 0x0B)) {
            ESP_LOGW("sht30", "Pins SDA=PA%d SCL=PA%d ack every address — ignoring", sda, scl);
            break;
          }
          i2c_sda = sda;
          i2c_scl = scl;
          i2c_addr = I2C_PROBE_ADDRS[k];
          const char *kind = (i2c_addr == ADDR_SHTC3) ? "SHTC3" : (i2c_addr <= 0x45 ? "SHT3x" : "unknown");
          ESP_LOGI("sht30", "*** SENSOR FOUND: %s addr 0x%02X on SDA=PA%d SCL=PA%d ***", kind, i2c_addr, i2c_sda,
                   i2c_scl);
          return true;
        }
      }
      i2c_release_pair(sda, scl);
    }
    App.feed_wdt();
  }
  ESP_LOGW("sht30", "No I2C sensor found. Is the HTS2 sensor cable plugged in and powering the device?");
  return false;
}

static uint8_t sht30_crc(const uint8_t *data, int len) {
  uint8_t crc = 0xFF;
  for (int i = 0; i < len; i++) {
    crc ^= data[i];
    for (int b = 0; b < 8; b++)
      crc = (crc & 0x80) ? (crc << 1) ^ 0x31 : (crc << 1);
  }
  return crc;
}

// Single-shot SHT30 measurement (high repeatability, no clock stretching).
// Returns true and fills temp (°C) / hum (%RH) on success.
static bool sht30_read(float *temp, float *hum) {
  if (!i2c_autodetect())
    return false;

  // SHTC3 sits in sleep between readings and ignores commands until woken.
  if (i2c_addr == ADDR_SHTC3) {
    i2c_start(i2c_sda, i2c_scl);
    i2c_write_byte(i2c_sda, i2c_scl, (i2c_addr << 1) | 0);
    i2c_write_byte(i2c_sda, i2c_scl, 0x35);
    i2c_write_byte(i2c_sda, i2c_scl, 0x17);
    i2c_stop(i2c_sda, i2c_scl);
    delayMicroseconds(500);  // datasheet t_WAKE is 240us
  }

  // Measurement command, temperature first, clock stretching disabled:
  //   SHT3x  0x2400 single shot, high repeatability
  //   SHTC3  0x7866 normal mode
  const bool is_shtc3 = (i2c_addr == ADDR_SHTC3);
  i2c_start(i2c_sda, i2c_scl);
  bool ok = i2c_write_byte(i2c_sda, i2c_scl, (i2c_addr << 1) | 0) &&
            i2c_write_byte(i2c_sda, i2c_scl, is_shtc3 ? 0x78 : 0x24) &&
            i2c_write_byte(i2c_sda, i2c_scl, is_shtc3 ? 0x66 : 0x00);
  i2c_stop(i2c_sda, i2c_scl);
  if (!ok) {
    ESP_LOGW("sht30", "Sensor stopped ACKing on SDA=PA%d SCL=PA%d — will re-scan", i2c_sda, i2c_scl);
    i2c_release_pair(i2c_sda, i2c_scl);
    i2c_sda = i2c_scl = -1;  // cable may have been unplugged; re-detect next time
    return false;
  }

  delay(16);  // measurement duration, high repeatability

  i2c_start(i2c_sda, i2c_scl);
  if (!i2c_write_byte(i2c_sda, i2c_scl, (i2c_addr << 1) | 1)) {
    i2c_stop(i2c_sda, i2c_scl);
    return false;
  }
  uint8_t d[6];
  for (int i = 0; i < 6; i++)
    d[i] = i2c_read_byte(i2c_sda, i2c_scl, i < 5);
  i2c_stop(i2c_sda, i2c_scl);

  if (is_shtc3) {  // back to sleep, ~0.6uA instead of ~45uA idle
    i2c_start(i2c_sda, i2c_scl);
    i2c_write_byte(i2c_sda, i2c_scl, (i2c_addr << 1) | 0);
    i2c_write_byte(i2c_sda, i2c_scl, 0xB0);
    i2c_write_byte(i2c_sda, i2c_scl, 0x98);
    i2c_stop(i2c_sda, i2c_scl);
  }

  if (sht30_crc(d, 2) != d[2] || sht30_crc(d + 3, 2) != d[5]) {
    ESP_LOGW("sht30", "CRC mismatch (%02X%02X %02X | %02X%02X %02X)", d[0], d[1], d[2], d[3], d[4], d[5]);
    return false;
  }

  uint16_t traw = (d[0] << 8) | d[1];
  uint16_t hraw = (d[3] << 8) | d[4];
  *temp = -45.0f + 175.0f * traw / 65535.0f;
  *hum = 100.0f * hraw / 65535.0f;
  return true;
}
