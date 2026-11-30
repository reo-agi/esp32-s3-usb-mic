# Wiring and switch internals

## 1. Microphone

| INMP441 | ESP32-S3 | Note |
|---|---|---|
| VDD | 3V3 | 3.3V only, never 5V |
| GND | GND | |
| L/R | GND | **Must be tied to ground.** Floating, the channel selection is undefined and you get silence or half-cycle data |
| WS | GPIO4 | word select (left/right clock) |
| SCK | GPIO5 | bit clock |
| SD | GPIO6 | data out |

The INMP441 picks sound up through its **bottom port**. When you put it in an enclosure, leave a hole under it.

## 2. Illuminated rocker switch

A three-terminal illuminated switch looks like three independent leads, but it is two things sharing one wire: a lamp and a switch. Name the terminals by what they do: **high**, **load**, **low**.

```
                  lamp
      high ──/\/\── load          ← the lamp sits between high and load
                     │
       load ────○ \/○──── low     ← the switch contact sits between load and low
```

| Position | Contact | Load potential | Lamp | Effect |
|---|---|---|---|---|
| I | load ↔ low closed | hard-shorted to GND, 0V | on (full 3.3V across the lamp) | live audio |
| O | load ↔ low open | floating, leaks through the lamp to ~1.0V | off | muted |

Measured: load terminal reads 0V in position I, 1.03V in position O.

These names describe function, **not** case colour or silkscreen. Pin colours, markings and ordering differ between manufacturers — some are gold-plated, some have no marking at all. The three terminals have to be identified, never guessed.

### Identifying the three terminals

This is the one step in the build where a wrong guess costs hours. The terminal that must be driven HIGH to light the lamp is `high`; the one that shares the lamp's other end and the switch contact is `load`; the remaining one is `low`.

**Method: use the board itself as a lamp tester.** No instrument required.

Drive two GPIOs as a power source — one HIGH (3.3V), one LOW (GND) — and look at whether the lamp lights. The feedback is binary: lit or not.

Put a 1kΩ resistor in series with one lead as insurance. The lamp of a 3V rated rocker normally has internal resistance; the resistor just keeps a bare LED from pulling too much current.

Number three terminals 1, 2, 3. Alternate the two GPIOs:

1. **A on 1, B on 2** — lit → the lamp is across {1,2}, so terminal 3 is `low`
2. not lit → **move B to 3** — lit → the lamp is across {1,3}, so terminal 2 is `low`
3. still not lit → **A on 2, B on 3** — lit → the lamp is across {2,3}, so terminal 1 is `low`
4. none of the three pairs ever lights → dead lamp / a 220V neon type / quick-connect tabs not seated

Because an LED only conducts one way, run each pair in both directions. Within the pair that lights, the terminal driven **HIGH** is `high` and the one driven LOW is `load`.

The remaining `low` terminal needs no separate test: wire everything up, flash the firmware, and flip to I — the status LED turns green; flip to O — it turns dim red. That means all three terminals are right. The firmware is doing exactly this test: `load` sits on GPIO2 with the internal pull-up, position I shorts it to GND so it reads LOW, position O floats so it reads HIGH.

The probe sketch (`switch_probe.ino`) is described in [../SKILL.md](../SKILL.md), stage 2.

**What a reversed lamp looks like:** the LED is polarised, so the lamp stays dark while the mute function works perfectly. The symptom is "the switch works but the lamp never lights" — easy to mistake for a bad connection, when in fact only `high` and `load` are swapped.

### Buying notes

- **LED lamp, not neon.** Most illuminated rockers on the market are 220V neon types (KCD1 series is common); they do not light at 3.3V at all. Buy "LED, 3V" or "wide range 3–24V".
- **Prefer quick-connect tabs (4.8mm spade terminals).** The switch pins are 4.8mm blades; a crimped spade seats far better than a dupont female header pushed on by hand. A loose header makes the load terminal's potential unstable and the mute decision flips randomly. Without a crimper, squeeze with pliers and add a little solder.

## 3. Why the ADC cannot be used

The first attempt read the load terminal with `analogRead()`. The threshold could not be stabilised, the LED flickered through red/green/blue and the mute worked intermittently.

The cause: **in position O the load terminal is a high-impedance node** — connected to 3V3 only through the lamp's leakage, source impedance in the tens of kΩ. A multimeter reads it as 1.03V because its input is 10MΩ, but the ADC's sample-and-hold capacitor pulls charge out of that node on every conversion, so the reading sags and jitters.

**Use an internal pull-up plus a digital read instead:**

```c
pinMode(GPIO2, INPUT_PULLUP);
bool muted = (digitalRead(GPIO2) == HIGH);
```

- Position I: hard-grounded, the ~45kΩ pull-up loses → reads LOW → live audio
- Position O: floating, the pull-up brings the node to 3.3V → reads HIGH → muted

The two states differ by a full supply rail, independent of absolute voltage and node impedance. Add a "five consecutive equal reads" debounce and the LED stops flickering.

**The general lesson**: any time you need to know "is this node shorted to ground", use an internal pull-up and `digitalRead`, not an ADC reading. An ADC is for low-impedance analog signals — potentiometers, divided sensor outputs.

## 4. Lamp brightness

The lamp is rated 3–24V; at 3.3V it is dim. That is normal and fine. **Do not wire it to 5V for brightness** — the load terminal is also connected to GPIO2, and 5V would push into that pin.

## 5. Status LED (on-board RGB, GPIO48)

| Colour | Meaning |
|---|---|
| white (dim) | booting |
| red | I2S init failed / currently muted |
| green | running, idle |
| blue | sound detected |

There is no serial log in USB audio mode (see below), so this LED is the only runtime indicator. Look at it first when something is wrong.

## 6. Why there is no serial log

The ESP32 Arduino core raises `#error` for USB audio (UAC2): USB Audio only works in OTG mode, and OTG mode cannot provide a CDC serial port. Every `Serial.println` in this sketch therefore prints nowhere; they are kept only so a future configuration switch shows them immediately.

Debugging has exactly two sources: the on-board RGB LED, and recorded audio examined on the host.
