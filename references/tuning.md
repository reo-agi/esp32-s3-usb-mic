# Tuning guide

Every parameter lives at the top of the sketch. Change it, rebuild, reflash. Each number below states **how to measure it** — do not tune by ear.

## Chain

```
INMP441 → ×MIC_GAIN → high-pass 110Hz → low-pass 7kHz → noise gate → limiter → soft clip → USB
```

## MIC_GAIN (default 12)

The INMP441 has low sensitivity (−26dBFS @ 94dB SPL), so the raw signal is small.

**How to measure**: record normal-distance speech (`python mic_usb_take.py --sec 10`) and read the peak percentage the script prints (it also prints the absolute value; 32768 is 100%).

| Symptom | Action |
|---|---|
| speech peak < 15% of full scale | raise it; roughly doubles every +4 |
| peak 25–45% | correct, leave it |
| peak > 60% | lower it, otherwise shouts will distort |

**Do not use AGC.** Automatic gain raises itself while the room is quiet, so the moment you start speaking it has to back off first — the first few hundred milliseconds get swallowed. Measured, not assumed. Fixed gain plus a downstream limiter is the predictable arrangement.

## Band-pass (default 110–7000Hz, Q=0.7071)

Two RBJ biquads in series, not an FFT mask. An FFT mask overshoots at frame boundaries and produces clicks.

- **High-pass 110Hz**: the default comes from low-frequency rumble conducted through the desk. If your desk does not vibrate, or the male voice sounds thin, drop it to 80Hz. Above 130Hz you start cutting chest resonance and the voice turns telephone-like.
- **Low-pass 7kHz**: removes high-frequency hiss. Speech intelligibility sits mostly in 300–3400Hz; above 7kHz there is nothing useful, only more noise floor.

For a warmer voice drop the low-pass to 6kHz; for a brighter one raise it to 8kHz, accepting the extra hiss.

## Noise gate

```c
#define GATE_FLOOR  0.10f   // muted state is attenuated to 10%, not cut off
#define GATE_MULT   2.2f    // threshold = tracked noise floor × 2.2
#define ATTACK_MS   10.0f   // attack: opens in 10ms
#define RELEASE_MS  250.0f  // release: closes over 250ms
```

Three things matter:

**1. Asymmetric time constants.** Attack must be fast (10ms) or word onsets get clipped. Release can be slow (250ms); faster release chops breaths in the middle of a sentence.

**2. Threshold follows the noise floor, not a fixed value.** Room noise changes (fans, air conditioning), so the low-level energy is tracked continuously and the threshold moves with it. Tracking is asymmetric too: falls fast (0.10 coefficient), rises slowly (0.001), so speech is never mistaken for the floor.

**3. One-second grace period.** Right after power-up the floor estimate has not converged; the gate is disabled for the first second so the first word survives.

Tuning:

| Symptom | Action |
|---|---|
| room noise still gets through | raise `GATE_MULT` to 3.0–3.5 |
| quiet speech is clipped away | lower `GATE_MULT` to 1.6–1.8 |
| the start of every word is missing | lower `ATTACK_MS` to 5, or raise `GATE_FLOOR` to 0.2 |
| end of sentence cut off too fast | raise `RELEASE_MS` to 400 |

## Limiter (default threshold 28000)

```c
#define LIMIT_TH      28000.0f  // 85% of full scale
#define LIMIT_ATTACK  0.9f      // pulls down almost instantly within a block
#define LIMIT_RELEASE 0.03f     // slow recovery
```

**Why it exists, and how it differs from soft clipping**: the first version had only a soft clipper (tanh). On a shout the output still sat against 32767 and produced runs of identical samples — audibly a bang, because soft clipping only flattens the excess, it does not lower the gain. The limiter detects the peak and pulls the whole block's gain down first; the soft clipper then degrades into a last-resort guard.

Measured comparison, same shout recording:

| Version | Peak | Flat runs | Full-scale samples |
|---|---|---|---|
| Hard clip ±32000 | 32766 | 2 runs, longest 8 samples | yes |
| Soft clip only | 32766 | 2 runs | yes |
| Limiter + soft clip | 30918 | 0 | 0 |

| Symptom | Action |
|---|---|
| still bangs when shouting | lower `LIMIT_TH` to 24000–26000 |
| level pumps on loud speech | raise `LIMIT_RELEASE` to 0.05 — recovers faster but breathes more |
| normal speech sounds muffled | threshold is too low; raise to 30000 |

## Sample rate and block size

```c
#define SR     44100
#define BLOCK  256     // 5.8ms
```

Smaller blocks mean lower latency, but processing overhead per block rises. 256 is comfortable on a 240MHz S3; 128 also works and most people cannot hear the difference.

Note that `attackCoef` / `releaseCoef` assume 5.8ms per block. If you change `BLOCK` or `SR`, recompute them, otherwise the time constants drift:

```c
const float attackCoef  = 1.0f - expf(-5.8f / ATTACK_MS);
const float releaseCoef = 1.0f - expf(-5.8f / RELEASE_MS);
```

## Debugging

There is no serial log (see `wiring.md` section 6), so any judgement is quantitative, from recordings:

```bash
# record 10 seconds; prints peak as % of full scale, writes raw and cleaned files
python mic_usb_take.py --sec 10

# analyse: peak, flat runs, level curve per 0.25s
python -c "import numpy as np,wave; w=wave.open('out.wav'); x=np.frombuffer(w.readframes(w.getnframes()),dtype=np.int16); print('peak',abs(x).max())"
```

To tell which stage is distorting, check two things:

1. **Are there runs of identical samples longer than 3?** If yes, the limiter did not hold.
2. **Is the peak pinned at 32767?** If yes, the output stage is clipping.

If neither is true but it still bangs, the microphone itself is saturating (INMP441 tops out around 120dB SPL — shouting right into it will do this). No firmware can fix that: move back, or lower `MIC_GAIN`.
