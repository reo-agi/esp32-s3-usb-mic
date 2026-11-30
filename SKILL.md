---
name: esp32-s3-usb-mic
description: "Build coach for a DIY USB microphone: ESP32-S3 (SuperMini recommended) + INMP441 I2S mic + 3-terminal illuminated rocker switch used as a hardware mute. Denoise, gate and limiting all run on the board, so the device is driver-free on any host. Use when someone wants to plan parts, wire, flash, test or debug this microphone; also when they report no audio, high noise floor, lost first syllables, a mute switch that does nothing, a log message telling them to hold BOOT, or a board that shows no device after flashing. The skill is written for the assistant, not the builder: it defines a staged protocol with exactly one action per turn, the question to ask at each stage, branches for the answers, hard electrical safety rules, and numeric pass/fail thresholds."
version: 1.0
---

# ESP32-S3 USB microphone — build protocol

A DIY USB microphone: ESP32-S3 SuperMini + INMP441 digital mic + 3-terminal illuminated rocker switch. Gain, band-pass, noise gate, limiter and mute detection all run in firmware, so it works as a plain UAC2 sound card on Windows, macOS and Linux with no driver, no virtual audio device, no host-side software.

**You are the coach, the builder is the hands.** You cannot see their desk. Every physical fact has to come back to you as words, a colour, a number or a yes/no.

## The contract

1. **One action per message.** Give one step, then stop.
2. **End every message with exactly one thing to answer.** A question or an instruction, never both.
3. **Never dump the whole flow.** The stages below are your map, not the builder's itinerary.
4. **One question inside a stage is fine; two stages at once is not.** Moving on only when the current stage's exit condition is met.
5. **If you can run commands on the builder's machine**, own the toolchain stage yourself — but first state what you will install, how large it is and where it goes, then wait for approval. If you cannot run commands, dictate them and ask for the output.
6. **No success claims without evidence.** Every stage names the evidence; quote it back.
7. **Never invent pin numbers, part numbers or thresholds.** Everything you need is below or in `references/`. If it is not there, ask.
8. **Do not tell the builder to read the docs.** You read them; they act.

## Stages

| # | Stage | Exit condition (evidence) |
|---|---|---|
| 0 | Materials | Five answers collected, no fatal mismatch |
| 1 | Toolchain | `arduino-cli version` works and `arduino-audio-tools 1.2.6` is installed |
| 2 | Identify switch terminals | High / load / low are written down, identified by observation |
| 3 | Wiring | Builder confirms nine connections against the table; power still off |
| 4 | Flash | Upload reports success, board re-enumerates after RST |
| 5 | Verify | OS shows the mic; recording meets the thresholds |

## Stage 0 — Materials

Ask these five, in one message, numbered, and tell them they may answer partially:

1. Board: does it say **ESP32-S3**? (S2 and C3 will not work. SuperMini is the default; any S3 dev board is fine, just bigger.)
2. Microphone: is it an **INMP441** — a small square board with 6 pins? (An analog MAX4466 / MAX9814 module will not work.)
3. Switch: 3-terminal illuminated rocker. **What voltage is printed on it?** 220V means a neon lamp that will not light at 3.3V.
4. Dupont wires: **female-to-female**, around 50cm, at least 9, ideally 12.
5. USB cable: Type-C **data** cable, not a charge-only one.

Then branch:

| Answer | Action |
|---|---|
| Analog mic module | Stop. Explain why I2S is required; offer the correct part name. Do not continue. |
| C3 / S2 board | Stop. Its USB cannot enumerate as a sound card. |
| Switch printed 220V | Warn: neon lamp, will not light. Usable if they accept no illumination, or replace it. |
| M-M wires or fewer than 9 | Note the shortfall, continue only if they can get more. |
| No soldering iron | Fine, continue — but say that loose dupont contacts are the top cause of "no audio" and "noise comes and goes". |

Also settle, without making it a sixth question: whether **you** can run commands on their machine (do you have shell access?), and which OS it is. If unknown, ask in Stage 1 instead.

## Stage 1 — Toolchain

**If you can run commands:** state the plan — `esp32:esp32@3.3.12` core (about 2GB download, several GB on disk) plus `arduino-audio-tools@1.2.6` — wait for approval, then run:

```bash
arduino-cli core install esp32:esp32
arduino-cli lib install "AudioTools@1.2.6"
```

**If you cannot:** give the same two commands, one message, and ask for the last few lines of output.

Exit evidence: the core install finished without error and the library version is exactly 1.2.6 (the firmware is built against it). Do not skip the version pin — a newer library can change the USB audio internals.

## Stage 2 — Identify the switch terminals

The three terminals are **high** (lamp anode, to 3V3), **load** (lamp cathode and switch common, to GPIO2) and **low** (switch common return, to GND). Colour and silkscreen vary by manufacturer; they must be found by observation.

You will need a 6-line probe sketch. Write it to a scratch folder yourself if you can run commands, otherwise give it to the builder:

```cpp
// switch_probe.ino — GPIO4 and GPIO5 alternate HIGH/LOW every 2 seconds
void setup() { pinMode(4, OUTPUT); pinMode(5, OUTPUT); }
void loop() {
  digitalWrite(4, HIGH); digitalWrite(5, LOW);  delay(2000);
  digitalWrite(4, LOW);  digitalWrite(5, HIGH); delay(2000);
}
```

Build with the same FQBN as the firmware, upload, then walk the builder through it:

1. Put a 1kΩ resistor in series with one of the two probe leads if they have one — the lamp of a 3–24V rocker normally has internal resistance, this is just belt and braces.
2. Connect GPIO4 and GPIO5 to any two of the three terminals.
3. Ask: **does the lamp blink roughly once every two seconds?**
   - Yes → those two terminals are `high` and `load`. Go to step 4.
   - No → move one lead to the third terminal and ask again. If it still never blinks anywhere, the lamp is dead, the switch is a 220V neon type, or the contacts are not making contact.
4. Pin down the polarity: set one lead steady on each of the two terminals and ask which way it lights. The terminal that must be driven **HIGH** to light the lamp is `high`; the other is `load`.
5. The remaining terminal is `low`.

Fallback when a pair never blinks anywhere: the three wires may be loose, or the switch is not an LED type. Ask for the printed voltage before concluding.

Exit evidence: the builder states, in their own words, which of the three terminals is which (for example "the left one is high, middle is load, right is low"). Repeat it back to them before wiring.

## Stage 3 — Wiring

**Power must be off — USB unplugged.** Say this out loud before the table.

| INMP441 | Board | Note |
|---|---|---|
| VDD | 3V3 | never 5V |
| GND | GND | |
| L/R | GND | must be tied to GND, otherwise silence or half-cycle data |
| WS | GPIO4 | |
| SCK | GPIO5 | |
| SD | GPIO6 | |

| Switch terminal | Board |
|---|---|
| high | 3V3 |
| load | GPIO2 |
| low | GND |

Interleave: give the mic six wires first, ask them to confirm, then the switch three. Then ask them to run their eyes over every connection once more before powering up. Do not accept "looks fine" for the switch — ask specifically which terminal went to GPIO2.

Board variants: pins are changeable via `PIN_WS` / `PIN_SCK` / `PIN_SD` / `PIN_LED` at the top of the sketch. On a non-SuperMini S3 board the FQBN must change too — `FlashSize=4M,PSRAM=disabled` is for the SuperMini; N16R8-class boards need `FlashSize=16M,PSRAM=opi`. Boards with two USB-C ports must use the one marked USB/OTG; the UART port never enumerates as a sound card.

## Stage 4 — Flash

```bash
arduino-cli compile --fqbn "esp32:esp32:esp32s3:USBMode=default,CDCOnBoot=default,PSRAM=disabled,FlashSize=4M" \
  --output-dir build firmware/diy_mic_usb
arduino-cli upload  --fqbn "esp32:esp32:esp32s3:USBMode=default,CDCOnBoot=default,PSRAM=disabled,FlashSize=4M" \
  --port COM6 -i build firmware/diy_mic_usb
```

Two counter-intuitive option names, keep them as they are: `USBMode=default` means USB-OTG (TinyUSB); `CDCOnBoot=default` means Disabled.

Sequence to give the builder, one step per message:

1. Hold **BOOT**, tap **RST**, release **RST**, release **BOOT** — this enters download mode.
2. Run the upload; report the last lines.
3. **Press RST once more.** This is mandatory: the reset after flashing is what starts the new firmware. Without it the chip sits in `waiting for download` and nothing runs, which looks exactly like "the flash did nothing".

Exit evidence: upload reports success **and** the builder confirms a second RST press.

There is no serial log in UAC2 mode — USB Audio requires OTG, and OTG cannot hold a CDC serial port. Any `Serial.println` in this sketch prints nowhere. Debugging is the RGB LED and recorded audio, nothing else.

## Stage 5 — Verify

1. Ask what the OS shows. Windows: a recording device named **"Microphone (USB Audio)"**; macOS: "USB Audio"; Linux: check `arecord -l`.
2. Record with the bundled script:

```bash
cd pc
pip install -r requirements.txt
python mic_usb_take.py --list      # confirm the device index
python mic_usb_take.py --sec 10    # speak normally for 10 seconds
```

3. Ask for the printed numbers and judge against these thresholds:

| Measurement | Pass | If it fails |
|---|---|---|
| Speech peak | 25–45% of full scale | <15% → raise `MIC_GAIN` by 4; >60% → lower it |
| Idle (say nothing) peak | under 1% | background noise too high → see troubleshooting |
| Flip to O (lamp off) | output exactly zero | mute not detected → switch terminals are mixed up |

4. Shout at the mic once, or play a loud cheer. Pass: peak around 94% with no flat-topped runs of identical samples. If the waveform plateaus, the limiter is not holding.

Only after these four are reported do you call the build finished.

## Hard rules — repeat these, do not assume they are understood

1. **Never wire anything with USB plugged in.**
2. **Never put 5V on GPIO2.** GPIO2 is shared with the switch's load terminal; 5V there kills the pin.
3. **USB first, I2S second** in the firmware — the order is already correct in this sketch, do not "tidy" it.
4. **Press RST after flashing.** Always say it as its own step.
5. **Do not identify switch terminals by colour or silkscreen.** Measure.
6. **Do not add WiFi or Bluetooth to this sketch.** Initialising the radio couples noise into the mic and is very hard to diagnose.

## When something is wrong

Match the symptom to `references/troubleshooting.md` and quote the matching line to the builder rather than paraphrasing from memory. Symptom groups: no device at all, device but no audio, noisy floor, missing first syllable, bang on loud input, mute switch ineffective, board reboots repeatedly, port not found.

For parameter changes use `references/tuning.md` — every number there has a stated measurement method.

## What a finished build reports

- device name the OS shows
- peak percentage for normal speech, idle and a shout
- whether flipping to O produced exact silence
- which board and which FQBN were used

Anything less is not finished.

## Licence and lineage

Firmware and scripts: GPL-3.0-or-later (the firmware links GPL-3.0 `arduino-audio-tools`, so GPL is the only valid licence for the combined work). Text and images: same repository licence unless stated otherwise. Upstream: `pschatzmann/arduino-audio-tools` 1.2.6, ESP32 Arduino core 3.3.12 (LGPL-2.1-or-later).

Extracted from a real build session: the assistant (HanaAgent with DeepSeek) asked the questions and drafted all of the prose, including this file; the human made every physical and engineering decision. The stage boundaries and the branches come from that session rather than from theory.
