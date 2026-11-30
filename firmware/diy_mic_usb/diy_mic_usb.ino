// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 reo-agi
//
// ============================================================
// DIY desktop microphone · USB audio device v1.0
// (internal iterations reached v3.0; published as 1.0)
// INMP441 -> denoise chain -> USB Audio Class 2.0
//
// Chain:
//   1. Fixed digital gain 12x (calibrate once per mic; do NOT use AGC)
//   2. Band-pass 110-7000 Hz, two cascaded biquads (RBJ)
//   3. Noise gate: threshold = 2.2 x noise floor, fast attack (10ms), slow release (250ms)
//   4. Output limiting +-32000
//
// Hardware mute: illuminated rocker switch wired to GPIO2.
//   I (lamp on)  = live audio;  O (lamp off) = output is exactly zero
//
// Depends on: arduino-audio-tools 1.2.6
// Build: FQBN esp32:esp32:esp32s3:USBMode=default,CDCOnBoot=default,PSRAM=disabled,FlashSize=4M
//        (USBMode=default means USB-OTG TinyUSB; CDCOnBoot=default means Disabled)
// Wiring: VDD->3V3 GND->GND L/R->GND WS->4 SCK->5 SD->6
//        Switch: high -> 3V3, load -> GPIO2, low -> GND
// Flashing: BOOT+RST to enter download mode; press RST once more after flashing
// ============================================================
#include "AudioTools.h"
#include "AudioTools/CoreAudio/I2SStream.h"
#include "AudioTools/Communication/USB/USBAudioStream.h"
#include <math.h>
#include "USB.h"

#define PIN_WS   4
#define PIN_SCK  5
#define PIN_SD   6
#define PIN_LED  48      // on-board RGB (documented as GPIO48)

// Status LED: white = booting  red = I2S init failed  green = idle  blue = sound detected
void led(int r, int g, int b) { neopixelWrite(PIN_LED, r, g, b); }

// Mute switch (3-terminal illuminated rocker, measured structure):
//   high -> lamp -> load; switch contact sits between load and low (GND)
//   Position I: load is hard-shorted to GND           -> live audio
//   Position O: load floats (only leaks through lamp) -> muted
// The three terminals are named by function, not by colour or silkscreen:
// every manufacturer differs, so identify them by measurement (see references/wiring.md).
// Digital read with internal pull-up, never ADC:
//   an ADC on a high-impedance node gets dragged down by the sample capacitor.
//   With a pull-up, hard-grounded vs floating is a clean 0/3.3V split.
#define PIN_MUTE 2
#define MUTE_HOLDS 5          // require 5 consecutive equal reads before switching (debounce)
bool mutedState = false;

#define SR        44100
#define BLOCK     256          // samples per block (~5.8ms)

// Gain 12 was set by measurement: normal-distance speech peaks around 30% FS.
// Too quiet -> raise. Clipping on shouts -> lower.
#define MIC_GAIN  12

// Band-pass
// High-pass 110Hz: attenuates low-frequency rumble conducted through the desk
// (traffic, building vibration). Deliberately conservative - above this you start
// cutting male chest resonance and the voice turns telephone-like.
#define HP_FREQ   110.0f
#define LP_FREQ   7000.0f
#define Q_VALUE   0.7071f

// Noise gate
#define GATE_FLOOR   0.10f     // muted state is attenuated to 10%, not fully cut
#define GATE_MULT    2.2f      // threshold = noise floor x 2.2
#define ATTACK_MS    10.0f
#define RELEASE_MS   250.0f

I2SStream i2s;
USBAudioStream usbOut;

static int16_t buf[BLOCK];

// ---------- Biquad ----------
struct Biquad {
  float b0, b1, b2, a1, a2;
  float x1 = 0, x2 = 0, y1 = 0, y2 = 0;

  void setHighPass(float fc, float sr, float q) {
    float w0 = 2.0f * PI * fc / sr;
    float alpha = sinf(w0) / (2.0f * q);
    float c = cosf(w0);
    float a0 = 1.0f + alpha;
    b0 = (1.0f + c) / 2.0f / a0;
    b1 = -(1.0f + c) / a0;
    b2 = (1.0f + c) / 2.0f / a0;
    a1 = -2.0f * c / a0;
    a2 = (1.0f - alpha) / a0;
  }

  void setLowPass(float fc, float sr, float q) {
    float w0 = 2.0f * PI * fc / sr;
    float alpha = sinf(w0) / (2.0f * q);
    float c = cosf(w0);
    float a0 = 1.0f + alpha;
    b0 = (1.0f - c) / 2.0f / a0;
    b1 = (1.0f - c) / a0;
    b2 = (1.0f - c) / 2.0f / a0;
    a1 = -2.0f * c / a0;
    a2 = (1.0f - alpha) / a0;
  }

  inline float process(float x) {
    float y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2;
    x2 = x1; x1 = x;
    y2 = y1; y1 = y;
    return y;
  }
};

// Limiter: soft clipping alone only flattens the peaks, it does not lower the gain,
// so loud input still rides the ceiling and sounds like a bang. This one measures the
// block peak and pulls the whole block down instantly, then releases slowly;
// the soft clipper stays as a last-resort safety net.
#define LIMIT_TH     28000.0f   // 85% FS; speech never reaches it, shouting does
#define LIMIT_ATTACK 0.9f       // almost instant within one block
#define LIMIT_RELEASE 0.03f     // slow recovery to avoid pumping
float limiterGain = 1.0f;

// Soft clipper as the final guard (the limiter normally keeps it far away)
#define CLIP_KNEE 31130.0f          // 0.95 x 32767
#define CLIP_RANGE (32767.0f - CLIP_KNEE)

static inline float softClip(float v) {
  float a = fabsf(v);
  if (a <= CLIP_KNEE) return v;
  float over = (a - CLIP_KNEE) / CLIP_RANGE;
  float y = CLIP_KNEE + CLIP_RANGE * tanhf(over);
  return (v < 0) ? -y : y;
}

Biquad hp, lp;
bool i2s_ok = false;

// ---------- Noise gate ----------
float noiseFloor = 20.0f;   // start low; a high initial value swallows word onsets
                            // (measured: with 200 the first syllable disappeared)
float gateGain = 1.0f;
uint32_t bootMs = 0;        // 1s grace period so the first word is not gated away
const float attackCoef  = 1.0f - expf(-5.8f / ATTACK_MS);    // one block = 5.8ms
const float releaseCoef = 1.0f - expf(-5.8f / RELEASE_MS);

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println("\n=== USB mic v1.0 (denoised) ===");

  hp.setHighPass(HP_FREQ, (float)SR, Q_VALUE);
  lp.setLowPass(LP_FREQ, (float)SR, Q_VALUE);
  bootMs = millis();

  pinMode(PIN_MUTE, INPUT_PULLUP);
  led(20, 20, 20);   // white: booting

  // RF interference: this firmware never initialises WiFi or Bluetooth, so the radio
  // stays off after reset. Do NOT call WiFi.begin / esp_wifi_init / BT init here:
  // once the radio is up it couples straight into the mic and is very hard to debug.
  // If you need networking, make it a separate project - do not add it here.

  // Order matters: bring USB up first, then I2S.
  // The other way round, a stuck or failing I2S means USB never enumerates and the
  // host never sees a device at all.
  auto ucfg = usbOut.defaultConfig(TX_MODE);
  ucfg.sample_rate = SR;
  ucfg.channels = 1;
  ucfg.bits_per_sample = 16;
  if (!usbOut.begin(ucfg)) Serial.println("[usb] begin FAILED");
  // Start TinyUSB explicitly: the stack only comes up after the interface is registered
  USB.begin();
  Serial.println("[usb] USB.begin called");

  auto icfg = i2s.defaultConfig(RX_MODE);
  icfg.pin_ws = PIN_WS;
  icfg.pin_bck = PIN_SCK;
  icfg.pin_data = PIN_SD;
  icfg.pin_data_rx = PIN_SD;
  icfg.sample_rate = SR;
  icfg.channels = 1;
  icfg.bits_per_sample = 16;
  if (!i2s.begin(icfg)) {
    Serial.println("[i2s] begin FAILED");
    i2s_ok = false;
    led(40, 0, 0);   // red: I2S failed
  } else {
    i2s_ok = true;
    led(0, 30, 0);   // green: running, waiting for sound
  }

  Serial.println("[usb] ready");
}

void loop() {
  // Keep feeding USB even when I2S is down, otherwise the host drops the device
  // as a silent/erroring endpoint.
  if (!i2s_ok) {
    static unsigned long last = 0;
    if (millis() - last > 5) {
      memset(buf, 0, sizeof(buf));
      usbOut.write((uint8_t *)buf, sizeof(buf));
      last = millis();
    }
    return;
  }

  size_t n = i2s.readBytes((uint8_t *)buf, sizeof(buf));
  if (n < sizeof(buf)) return;

  // Mute: in position O the load terminal is pulled high, so emit exact zeros
  // instead of letting the noise floor through.
  static bool wasMuted = false;
  // Debounced pull-up read: only switch after several consecutive equal samples
  static int cnt = 0;
  int now = (digitalRead(PIN_MUTE) == HIGH) ? 1 : 0;
  if ((now == 1) != mutedState) {
    cnt++;
    if (cnt >= MUTE_HOLDS) { mutedState = (now == 1); cnt = 0; }
  } else cnt = 0;
  bool muted = mutedState;
  if (muted) {
    memset(buf, 0, sizeof(buf));
    usbOut.write((uint8_t *)buf, sizeof(buf));
    // Dim red is reserved for "muted"; refresh it, otherwise the LED stays on the
    // previous colour and misleads you.
    static unsigned long lastMuteLed = 0;
    if (millis() - lastMuteLed > 200) { lastMuteLed = millis(); led(30, 0, 0); }
    wasMuted = true;
    return;
  }
  if (wasMuted) {
    // Leaving mute: clear filter state so the accumulated energy does not pop
    hp.x1 = hp.x2 = hp.y1 = hp.y2 = 0.0f;
    lp.x1 = lp.x2 = lp.y1 = lp.y2 = 0.0f;
    gateGain = 1.0f;
    wasMuted = false;
  }

  // 1) fixed gain -> band-pass
  float sum = 0.0f;
  float tmp[BLOCK];
  for (int i = 0; i < BLOCK; i++) {
    float v = lp.process(hp.process((float)buf[i] * MIC_GAIN));
    tmp[i] = v;
    sum += v * v;
  }

  // 2) noise tracking + gate gain
  float rms = sqrtf(sum / BLOCK) + 1e-6f;
  if (rms < noiseFloor) noiseFloor = 0.90f * noiseFloor + 0.10f * rms;
  else                  noiseFloor = 0.999f * noiseFloor + 0.001f * rms;

  float thr = noiseFloor * GATE_MULT;
  if (thr < 100.0f) thr = 100.0f;   // floor is in post-gain units, matched to MIC_GAIN 12
  float target = (rms < thr) ? GATE_FLOOR : 1.0f;
  if (millis() - bootMs < 1000) target = 1.0f;   // grace period: no gating in the first second
  float coef = (target > gateGain) ? attackCoef : releaseCoef;
  float g0 = gateGain;
  gateGain += (target - gateGain) * coef;

  // 3) limiter + per-sample interpolated gain
  // Look at the post-gate peak of this block and pull the gain down if it exceeds the threshold
  float blockPeak = 0.0f;
  for (int i = 0; i < BLOCK; i++) {
    float a = fabsf(tmp[i] * gateGain);
    if (a > blockPeak) blockPeak = a;
  }
  float limitTarget = (blockPeak > LIMIT_TH) ? (LIMIT_TH / blockPeak) : 1.0f;
  limiterGain += (limitTarget - limiterGain) *
                 (limitTarget < limiterGain ? LIMIT_ATTACK : LIMIT_RELEASE);

  float step = (gateGain - g0) / BLOCK;
  float g = g0;
  int peak = 0;
  for (int i = 0; i < BLOCK; i++) {
    float v = softClip(tmp[i] * g * limiterGain);
    g += step;
    int iv = (int)fabsf(v);
    if (iv > peak) peak = iv;
    buf[i] = (int16_t)v;
  }

  // Status LED: blue when there is audible input, green when idle
  static unsigned long lastLed = 0;
  if (millis() - lastLed > 120) {
    lastLed = millis();
    led(peak > 300 ? 0 : 0, peak > 300 ? 0 : 30, peak > 300 ? 40 : 0);
  }

  usbOut.write((uint8_t *)buf, sizeof(buf));
}
