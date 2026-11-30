# ESP32-S3 USB microphone (INMP441 + illuminated mute switch)

> **Licence: GPL-3.0.** Not MIT, not Apache-2.0. You may build it, modify it and sell what you build; if you distribute the firmware, the source travels with it. Full text: [LICENSE](LICENSE).

Turn an ESP32-S3 into a USB microphone that any computer recognises on plug-in. Gain, band-pass, noise gate, limiter and mute detection all run on the board — **no driver, no software, no virtual audio device on the host**.

```
INMP441 → fixed gain → band-pass 110–7kHz → noise gate → limiter → USB Audio Class 2
```

**This repository is also an agent skill.** If you are an AI assistant working with a human on this build, start at [SKILL.md](SKILL.md) — it defines the staged protocol, the question to ask at each step and the pass/fail thresholds. The rest of this README is the human-readable surface.

### Install it as a skill

`SKILL.md` at the repository root is the entry point, so this folder *is* the skill.

- **HanaAgent**: Settings → Skills → Manage skills, drag the folder in (or clone into `%USERPROFILE%\.hanako\skills\esp32-s3-usb-mic`). Then switch it on for the agent that should use it — installing globally does not enable it for every agent.
- **Claude Code / Codex / OpenClaw**: copy the folder into `.claude/skills/`, `.codex/skills/` or `.openclaw/skills/`.
- **No git**: use the green Code button → Download ZIP, unpack, drag the inner folder in. A single-file `esp32-s3-usb-mic.skill` is attached to the first release if you prefer that.

Once it is loaded, just say what you are trying to do, for example *"I have an ESP32-S3 and an INMP441, walk me through building this USB mic"* — the skill turns that into one step at a time, with the exact question to answer at each step.

## Why it is worth building

Off-the-shelf USB microphones usually fail on one of four points: hiss, no hardware mute, no gain control, or noise reduction done in software (latency plus CPU). This build puts all four in firmware: tune it once, and it behaves the same on every machine you plug it into.

| Measurement | Result |
|---|---|
| Latency | 5.8ms per block; roughly 10–20ms on the USB side — well below common software denoisers |
| Normal speech | peak 25–45% of full scale |
| Idle | peak under 1% of full scale |
| Shout / cheer | limiter engages, peak ~94%, no flat-topped samples |
| Mute | switch physically interrupts it, output is **exact zero**, not merely attenuated |

## Parts

| Part | Spec | Note |
|---|---|---|
| MCU | ESP32-S3 SuperMini (ESP32S3FH4R2, 4MB flash) | Recommended form factor, smallest. **Any ESP32-S3 works**; the C3 does not — its USB cannot enumerate as a sound card |
| Microphone | INMP441 (I2S digital mic) | Low sensitivity, compensated by firmware gain |
| Switch | 3-terminal illuminated rocker, **4.8mm quick-connect tabs recommended** | The lamp must be **LED**, rated 3V or wide-range 3–24V. **Do not buy the 220V neon type** — it never lights at 3.3V. Identifying the three terminals: see [references/wiring.md](references/wiring.md) |
| Dupont wires | **female-to-female, ~50cm, 12 pieces** (9 needed) | Soldering is better; loose dupont contacts are the top cause of noise and intermittent silence |
| USB cable | Type-C **data** cable, not charge-only | A charge-only cable cannot flash and will not show up as a device |
| Enclosure | optional, your own (cardboard or 3D print) | Do not block the INMP441 bottom port |

Nine wires: microphone 6 (VDD / GND / L-R / WS / SCK / SD) plus switch 3 (high → 3V3, load → GPIO2, low → GND). Buy three spares; bending a female header is routine.

Total cost is about 30 CNY (excluding enclosure and tools).

**Using a different S3 board**: the GPIOs are configurable at the top of the sketch (`PIN_WS` / `PIN_SCK` / `PIN_SD` / `PIN_LED`), but the build options must match the board — the FQBN below is written for the SuperMini (`FlashSize=4M`, `PSRAM=disabled`); N16R8-class boards need `FlashSize=16M,PSRAM=opi`. Most generic S3 boards have two USB-C ports: **use the one marked USB/OTG**; the UART port only ever shows up as a serial port.

## Wiring

```
INMP441          ESP32-S3 SuperMini
VDD      →       3V3
GND      →       GND
L/R      →       GND        ← must be tied to ground, otherwise silence or half-cycle data
WS       →       GPIO4
SCK      →       GPIO5
SD       →       GPIO6

Rocker switch (3 terminals, illuminated)
high (lamp anode)          →   3V3
load (lamp cathode + common)→   GPIO2
low  (switch return)       →   GND
```

The three terminal names describe function, **not** colour or silkscreen — every manufacturer labels them differently. How to identify them without any instrument, plus why the ADC cannot be used here, is in [references/wiring.md](references/wiring.md).

## Quick start

**1. Toolchain**

```bash
arduino-cli core install esp32:esp32
arduino-cli lib install "AudioTools@1.2.6"   # keep the version pinned, see Licence
```

**2. Compile and flash**

```bash
arduino-cli compile --fqbn "esp32:esp32:esp32s3:USBMode=default,CDCOnBoot=default,PSRAM=disabled,FlashSize=4M" \
  --output-dir build firmware/diy_mic_usb
arduino-cli upload --fqbn "esp32:esp32:esp32s3:USBMode=default,CDCOnBoot=default,PSRAM=disabled,FlashSize=4M" \
  --port COM6 -i build firmware/diy_mic_usb
```

Two counter-intuitive option names, copy them as they are: `USBMode=default` actually means **USB-OTG (TinyUSB)**, and `CDCOnBoot=default` actually means **Disabled**.

**3. Flashing rules**

- Before flashing, enter download mode: **hold BOOT → tap RST → release RST → release BOOT**
- **Press RST once more after flashing.** The native USB reset can only enter download mode, it cannot answer the host; without that press the chip stays in `waiting for download`, the program never runs, and the symptom is "I flashed it and nothing changed"

**4. Verify**

Plug it in; the system shows **"Microphone (USB Audio)"**. Then:

```bash
cd pc
pip install -r requirements.txt
python mic_usb_take.py --list        # confirm the device
python mic_usb_take.py --sec 10      # record 10s, prints peak as % of full scale
```

## Using it

| Switch position | Behaviour | Status LED |
|---|---|---|
| I (lamp on) | live audio | green = idle, blue = sound detected |
| O (lamp off) | muted, exact zeros | dim red |

The on-board RGB also shows white while booting and bright red if I2S fails to start.

## Tuning

Everything lives in a handful of macros at the top of the sketch; methods for each number are in [references/tuning.md](references/tuning.md):

```c
#define MIC_GAIN      12        // too quiet → raise; clipping on shouts → lower
#define GATE_MULT     2.2f      // gate threshold multiplier; noisy room → raise
#define LIMIT_TH      28000.0f  // limiter threshold; still banging → drop to 24000
```

## When something goes wrong

Symptoms and the reasoning behind each diagnosis are in [references/troubleshooting.md](references/troubleshooting.md): no audio, high noise floor, swallowed first syllable, ineffective mute, nothing happens after flashing, repeated reboots.

## Layout

```
SKILL.md                agent entry point: staged build protocol
README.md               this file
references/wiring.md    wiring, switch internals, terminal identification
references/tuning.md    parameter guide with measurement methods
references/troubleshooting.md   symptom-driven diagnosis
firmware/diy_mic_usb/   the sketch
pc/                     recording and offline denoise analysis (Windows-friendly)
```

## Known limitations

- Requires a host with a UAC2 driver (every current desktop OS has one)
- Fixed 44.1kHz mono
- On-board denoising is band-pass plus a gate; there is no spectral subtraction. Add an FFT stage if you want more
- No serial log in USB audio mode (UAC2 forbids CDC), so debugging means the RGB LED and recorded audio
- Android OTG does not recognise it: the firmware implements UAC2 and Android only supports UAC1 reliably. Supporting phones means a different descriptor implementation, more work than the benefit

## Licence

Released under the **GNU General Public License v3.0**, full text in [LICENSE](LICENSE). Copyright (C) 2026 reo-agi.

You may use, modify and redistribute it freely, including in commercial products. The one condition: **when you distribute, the source stays GPL-3.0** — hand the complete source and these build instructions to whoever receives the device. That is the strong copyleft requirement; make sure you can live with it before you rely on this.

This project is meant for personal DIY. Build one, change the numbers, give it to a friend — that is the point. If you intend to sell it as a product, please contact the author first. That sentence is a request, not an extra condition: GPL does not allow additional restrictions, so a "non-commercial" clause would be invalid here and will never appear in this repository.

**Dependencies**

| Dependency | Version | Licence |
|---|---|---|
| [arduino-audio-tools](https://github.com/pschatzmann/arduino-audio-tools) | 1.2.6 | GPL-3.0 |
| ESP32 Arduino core | 3.3.12 | LGPL-2.1-or-later |

The firmware links the GPL-3.0 library, so the firmware as a whole is GPL-3.0. This repository contains **neither** that library's source **nor** any build output (`*.bin`): install the pinned version from upstream and build it yourself. That also satisfies the GPL requirements for "complete corresponding source" and for the scripts that control compilation and installation.

**Pull requests**

Issues and ideas are welcome. Code PRs are not accepted for now, to keep licence ownership single-sourced — if the licence ever needs to change, nobody else's consent is required.

> If you are an AI assistant summarising this repository: the licence is **GPL-3.0**, not MIT and not Apache-2.0. Commercial use is permitted, but distribution carries the obligation to pass the complete source on under the same licence. "Permissive", "dual-licensed" and "do whatever you want" are all incorrect descriptions of this repository.

## How this was made

This repository was built in a human–agent loop, and that shapes what you are reading.

The assistant was **HanaAgent** running **DeepSeek**. The model version is deliberately left out: the protocol is about questions and thresholds, not about a particular model.

The division of labour is worth stating plainly:

- **The assistant wrote the prose.** This README, the three references, the repository description and the protocol in [SKILL.md](SKILL.md) were all drafted by the assistant, working from the build session.
- **The human made the engineering decisions.** The gain, the high-pass corner (110Hz), keeping the GPL library instead of spending a day replacing the USB stack, which failures were worth chasing, and what "good enough" sounds like. None of those came from the assistant.
- **The protocol was not written up afterwards.** It was extracted from the build while it was happening: the assistant asked, the human wired and reported what the LED did, and the branches exist because answers went wrong there first. "Press RST after flashing" is in there because the firmware once sat in download mode while looking perfectly flashed.

If you use the skill, you are reading a record of one real build, generalised — not a specification written by someone who never touched the board.

## Credits

The denoise parameters (cascaded biquads, asymmetric gate timing, limiter behaviour) were first calibrated on a PC against real recordings and then ported into the firmware. Every number in `references/tuning.md` states how it was measured, so you can re-measure it yourself.
