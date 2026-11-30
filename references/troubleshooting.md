# Troubleshooting

Find the symptom, follow the reasoning. Every entry here was hit for real during the build.

## The computer does not see the device at all

**Look at the on-board RGB LED first.**

| LED | Meaning | Action |
|---|---|---|
| dark | no power / firmware not running | try another cable (some USB-C cables carry power only), confirm RST was pressed after flashing |
| dim white, steady | stuck in boot | firmware crashed; reflash, and if that fails erase the whole chip |
| red | I2S init failed | check the WS/SCK/SD wires, especially loose contacts |
| green / blue | running | look for "Microphone (USB Audio)" in the OS device list |

**Flashed, but the LED never changes and no device appears** — nine times out of ten RST was not pressed. The native USB reset can only enter download mode, it cannot answer the host; after flashing the chip sits in `waiting for download` and the program does not run. One tap on RST fixes it.

## Device appears but there is no audio

1. **L/R is not tied to ground.** Easiest one to miss. Floating, channel selection is undefined and the output is all zeros or half-cycle data.
2. WS/SCK/SD on the wrong pins. Check: WS→4, SCK→5, SD→6.
3. The OS privacy setting forbids microphone access (Windows: Settings → Privacy → Microphone).
4. Input level in the OS is at zero.

## Loud noise floor (continuous hiss)

Separate the source first:

- **Unplug the microphone, keep only the board**: still noisy → it is the board or the USB power, not the mic
- **Noise is 50Hz hum**: ground loop or supply ripple — another USB port, another cable, a ferrite bead
- **Broadband hiss**: normal noise floor, the chain is supposed to reduce it

If the gate cannot keep up: raise `GATE_MULT` to 3.0–3.5, drop the low-pass from 7kHz to 6kHz.

**Do not lower the OS input volume to reduce noise.** Denoising happens in firmware; the OS volume scales noise and speech together, so the ratio does not improve.

## First syllable of every sentence is missing

Three causes, ordered by likelihood:

1. **AGC.** If automatic gain was added, remove it. AGC raises gain while the room is quiet, so it backs off right as you start — swallowing the first few hundred milliseconds.
2. **Noise floor initial value too high.** A large `noiseFloor` seed makes the gate treat the sentence start as noise. The default is 20.0f; the comment in the sketch explains it.
3. **Attack too slow.** Lower `ATTACK_MS` from 10 to 5.

There is also a false positive: playing a notification sound while recording starts mixes into the first word and sounds like swallowing. Verify with everything muted.

## A bang on shouts and cheers

**Measure, do not guess.** After recording, check two things:

```python
import numpy as np, wave
w = wave.open('test.wav'); x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
print('peak', abs(x).max())
# find runs of the maximum value
mx = abs(x).max(); runs = []; c = 0
for v in (abs(x) >= mx - 2):
    c = c + 1 if v else 0
    if c > 3: runs.append(c)
print('flat runs', len(runs))
```

- **Flat runs present** → the limiter did not hold; lower `LIMIT_TH` to 24000
- **Peak pinned at 32767** → the output stage is clipping; same fix
- **Neither, but it still bangs** → the microphone itself is saturating (INMP441 tops out near 120dB SPL); move back or lower `MIC_GAIN`

Worth stating plainly: soft clipping (tanh) alone is not enough. It flattens what exceeds the knee without lowering the gain, so extreme input still rides the ceiling and sounds just as bad. A real limiter has to come first.

## Mute switch does nothing / red LED flickers

First confirm the three terminals are identified correctly (see [wiring.md](wiring.md), "Identifying the three terminals"): with `high` and `load` swapped, the symptom is "the switch works but the lamp never lights".

**If the lamp lights but the mute does not work**, check whether the code uses `analogRead`. The load terminal is a high-impedance node; the ADC sample capacitor drags it down, so the reading does not match the real potential. Use:

```c
pinMode(GPIO2, INPUT_PULLUP);
bool muted = (digitalRead(GPIO2) == HIGH);
```

**Red LED flickers** → missing debounce. Add "five consecutive equal reads before switching".

## Board reboots repeatedly / old firmware still runs

Symptom: a log line like `OTA app partition slot 0 is not bootable`, or new code uploads but behaviour does not change.

Fix: erase the whole chip, then flash again.

```bash
pip install esptool
python -m esptool --port COM6 erase_flash
# then compile + upload again
```

## Port not found / upload fails

- Board not in download mode: hold BOOT → tap RST → release RST → release BOOT
- Wrong COM number: check the device list; on an S3 the native USB port and a CH343 UART port are two different entries
- **Never identify a board by port number.** With two boards plugged in the ports reorder; identify by chip MAC instead:

```bash
python -m esptool --port COM6 read_mac
```

## Sample rate mismatch

The device is fixed at 44.1kHz mono. If the OS sets it to 48kHz it resamples — it works, with a little loss. To be strict, check Sound settings → Recording → Properties → Advanced and confirm 44100.

## Board gets hot / USB keeps reconnecting

- 5V and 3V3 reversed (this kills the INMP441 — power down and check first)
- Insufficient power: use a port on the motherboard directly, not an unpowered hub
- Loose dupont contacts causing intermittent current: solder it
