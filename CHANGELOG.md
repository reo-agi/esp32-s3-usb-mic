# Changelog

## v1.0 — 2026-11-30

First public release. The repository doubles as an agent skill (`SKILL.md`), so the build can be guided step by step by an assistant.

**Hardware**
- ESP32-S3 SuperMini (ESP32S3FH4R2) + INMP441 + 3-terminal illuminated rocker switch; any ESP32-S3 board works, the C3 does not
- Switch provides hardware mute: position I is live audio, position O outputs exact zeros

**Firmware**
- UAC2 USB audio device, 44.1kHz mono 16-bit, driver-free
- Fixed gain 12 (no AGC — it swallows word onsets)
- Band-pass 110–7000Hz, two cascaded RBJ biquads
- Noise gate: tracked noise floor + asymmetric time constants (10ms attack / 250ms release) + 1s startup grace
- Limiter (85% FS threshold) with soft clipping as a backstop
- On-board RGB status LED
- Mute detection via internal pull-up and `digitalRead` (ADC is unreliable on this high-impedance node)

**Verified**
- Normal-distance speech: peak 25–45% of full scale
- Idle: peak under 1% of full scale
- Shout: peak 30918 (94% of full scale), zero flat runs, zero full-scale samples
- Muted: exact zeros, no movement on the host level meter

**Known limitations**
- ESP32-S3 only (the C3's USB cannot enumerate as a sound card)
- Android OTG does not recognise it (UAC2 vs Android's UAC1-only support)
- No serial log in UAC2 mode (CDC cannot run alongside USB audio); debugging means LED plus recorded audio
- No spectral subtraction on-board; extend with an FFT stage if you need more

**Pitfalls worth keeping**
- Press RST after flashing, otherwise the chip stays in download mode and nothing runs
- A high-impedance node cannot be read with an ADC; use an internal pull-up
- Do not add AGC to a microphone chain; it eats the first word
- Soft clipping alone still bangs on loud input; a real limiter has to come first

**Licence**
- GPL-3.0. This is mandatory rather than a preference: the firmware links a GPL-3.0 library, so no permissive licence can cover the combined work. A permissive header on top of a GPL dependency would be a licence violation, not a kindness.
