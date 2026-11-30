# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 reo-agi
"""mic_clean.py — denoise a recording from the board's microphone (no scipy needed).

Three stages, stacked:
  1. Band-pass 80-7000 Hz (FFT mask, zero phase)
  2. Spectral subtraction (noise spectrum estimated from the quietest 10% of frames)
  3. Noise gate (frames below the threshold are attenuated)

Usage:
    py mic_clean.py mic_near.wav               # writes _clean.wav and prints metrics
    py mic_clean.py mic_near.wav --play        # plays raw, then processed

This is the reference implementation used to calibrate the firmware parameters;
the board version trades spectral subtraction for a real-time noise gate.
"""
import argparse
import wave

import numpy as np

SR = 24000
LO, HI = 80.0, 7000.0


def read_wav(path):
    with wave.open(path, "rb") as w:
        sr = w.getframerate()
        data = w.readframes(w.getnframes())
    return np.frombuffer(data, dtype=np.int16).astype(np.float32), sr


def write_wav(path, x, sr):
    y = np.clip(x, -32767, 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(y.tobytes())


def _biquad(x, b, a):
    """Direct-form biquad. More stable than an FFT mask, no ringing at frame edges."""
    y = np.empty_like(x)
    x1 = x2 = y1 = y2 = 0.0
    b0, b1, b2 = b
    _, a1, a2 = a
    for n in range(len(x)):
        v = b0 * x[n] + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        y[n] = v
        x2, x1 = x1, x[n]
        y2, y1 = y1, v
    return y


def _hp_coeffs(fc, sr, q=0.7071):
    w0 = 2 * np.pi * fc / sr
    alpha = np.sin(w0) / (2 * q)
    c = np.cos(w0)
    b = ((1 + c) / 2, -(1 + c), (1 + c) / 2)
    a = (1 + alpha, -2 * c, 1 - alpha)
    return tuple(v / a[0] for v in b), (1.0, a[1] / a[0], a[2] / a[0])


def _lp_coeffs(fc, sr, q=0.7071):
    w0 = 2 * np.pi * fc / sr
    alpha = np.sin(w0) / (2 * q)
    c = np.cos(w0)
    b = ((1 - c) / 2, 1 - c, (1 - c) / 2)
    a = (1 + alpha, -2 * c, 1 - alpha)
    return tuple(v / a[0] for v in b), (1.0, a[1] / a[0], a[2] / a[0])


def bandpass(x, sr, lo, hi):
    bh, ah = _hp_coeffs(lo, sr)
    bl, al = _lp_coeffs(hi, sr)
    return _biquad(_biquad(x.astype(np.float64), bh, ah), bl, al).astype(np.float32)


def spectral_subtract(x, sr, frame=256, hop=128, over=1.5, floor=0.05):
    """Spectral subtraction; the noise spectrum is the median of the 10% quietest frames.

    Pad both ends by half a frame before overlap-add, otherwise the first frame's
    Hann window is near zero and the normalisation divides by a tiny number,
    blowing up the first few dozen samples.
    """
    win = np.hanning(frame).astype(np.float32)
    pad = frame // 2
    xp = np.concatenate([np.zeros(pad, dtype=np.float32), x, np.zeros(pad + frame, dtype=np.float32)])

    n_frames = max(1, (len(xp) - frame) // hop + 1)
    if n_frames < 4:
        return x

    frames = np.lib.stride_tricks.as_strided(
        xp, shape=(n_frames, frame), strides=(xp.strides[0] * hop, xp.strides[0]),
        writeable=False).copy()
    spec = np.fft.rfft(frames * win, axis=1)
    mag = np.abs(spec)
    energy = np.sum(mag ** 2, axis=1)

    quiet_idx = np.argsort(energy)[:max(1, int(n_frames * 0.10))]
    noise_mag = np.median(mag[quiet_idx], axis=0)

    mag2 = np.maximum(mag - over * noise_mag[None, :], floor * mag)
    phase = np.exp(1j * np.angle(spec))
    clean_frames = np.fft.irfft(mag2 * phase, n=frame, axis=1) * win

    out = np.zeros(len(xp), dtype=np.float32)
    norm = np.zeros(len(xp), dtype=np.float32)
    for i in range(n_frames):
        out[i * hop:i * hop + frame] += clean_frames[i]
        norm[i * hop:i * hop + frame] += win ** 2

    norm = np.maximum(norm, 1e-3)          # guard: never divide by a tiny number
    y = out / norm
    return y[pad:pad + len(x)].astype(np.float32)


def noise_gate(x, sr, frame_ms=20, floor_gain=0.12, attack_ms=10.0, release_ms=250.0):
    """Downward expander: when frame energy falls below (noise floor x 2.2), attenuate to floor_gain.

    The gain smoothing is **asymmetric**: opens fast (10ms), closes slowly (250ms).
    A symmetric envelope would shave the beginning of every word."""
    f = int(sr * frame_ms / 1000)
    n = len(x) // f
    if n < 4:
        return x
    env = np.array([np.sqrt(np.mean(x[i * f:(i + 1) * f] ** 2)) for i in range(n)])
    noise = float(np.percentile(env, 10))
    thr = max(noise * 2.2, 1.0)
    target = np.where(env < thr, floor_gain, 1.0)

    a_att = 1.0 - np.exp(-frame_ms / attack_ms)
    a_rel = 1.0 - np.exp(-frame_ms / release_ms)
    gains = np.empty(n)
    g = 1.0
    for i in range(n):
        coef = a_att if target[i] > g else a_rel
        g += (target[i] - g) * coef
        gains[i] = g

    # linear interpolation between frames, so the gain curve has no steps
    idx = np.arange(len(x)) / f
    i0 = np.clip(idx.astype(int), 0, n - 1)
    i1 = np.clip(i0 + 1, 0, n - 1)
    frac = idx - i0
    gain_s = gains[i0] * (1 - frac) + gains[i1] * frac
    return x * gain_s


def metrics(x, sr):
    f = int(sr * 0.2)
    n = len(x) // f
    if n < 3:
        return None
    rms = np.array([np.sqrt(np.mean(x[i * f:(i + 1) * f] ** 2)) for i in range(n)])
    noise = float(np.percentile(rms, 10))
    voice = float(np.percentile(rms, 90))
    return dict(noise=noise, voice=voice,
                snr=20 * np.log10(max(voice, 1e-6) / max(noise, 1e-6)),
                peak=int(np.abs(x).max()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--play", action="store_true")
    ap.add_argument("--no-gate", action="store_true")
    args = ap.parse_args()

    x, sr = read_wav(args.path)
    if len(x) < sr // 2:
        print("too short")
        return
    before = metrics(x, sr)

    y = bandpass(x, sr, LO, HI)
    y = spectral_subtract(y, sr)
    if not args.no_gate:
        y = noise_gate(y, sr)
    # spectral subtraction leaves the signal quieter; restore the level
    if np.abs(y).max() > 0:
        y *= min(4.0, 20000.0 / max(np.abs(y).max(), 1))
    after = metrics(y, sr)

    out = args.path.rsplit(".", 1)[0] + "_clean.wav"
    write_wav(out, y, sr)

    print(f"before  noise {before['noise']:.0f}  voice {before['voice']:.0f}  snr {before['snr']:.1f} dB  peak {before['peak']}")
    print(f"after   noise {after['noise']:.0f}  voice {after['voice']:.0f}  snr {after['snr']:.1f} dB  peak {after['peak']}")
    print("saved", out)

    if args.play:
        import winsound
        print("raw...")
        winsound.PlaySound(args.path, winsound.SND_FILENAME)
        print("cleaned...")
        winsound.PlaySound(out, winsound.SND_FILENAME)


if __name__ == "__main__":
    main()
