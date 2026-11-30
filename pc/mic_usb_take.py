# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 reo-agi
"""mic_usb_take.py — record from the USB microphone, denoise, play back.

Usage:
    py mic_usb_take.py                    # find a device whose name contains mic/usb/esp, record 10s
    py mic_usb_take.py --list             # list all input devices
    py mic_usb_take.py --dev 12 --sec 15  # pick a device index
    py mic_usb_take.py --raw              # play the raw take first, then the cleaned one

The peak it prints is the number the tuning guide talks about: percentage of full
scale, where 32768 counts as 100%.
"""
import argparse
import wave

import numpy as np
import sounddevice as sd

import mic_clean as mc

OUT_SR = 24000      # denoise chain runs at 24k (that is how the numbers were calibrated);
                    # recording itself uses the device's native rate


def list_devices():
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0:
            print(f"{i:3d}  {d['name']}  ch={d['max_input_channels']}  sr={int(d['default_samplerate'])}")


def find_device():
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] <= 0:
            continue
        n = d["name"].lower()
        if "mic" in n or "usb" in n or "esp" in n:
            return i, d
    return None, None


def record(dev, secs, sr):
    print(f"recording {secs:.0f}s - speak now")
    data = sd.rec(int(secs * sr), samplerate=sr, channels=1, dtype="int16", device=dev)
    sd.wait()
    return data.flatten()


def resample(x, src_sr, dst_sr):
    if src_sr == dst_sr:
        return x.astype(np.float32)
    n = int(len(x) * dst_sr / src_sr)
    idx = np.linspace(0, len(x) - 1, n)
    return np.interp(idx, np.arange(len(x)), x.astype(np.float32)).astype(np.float32)


def save(path, pcm, sr):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(np.clip(pcm, -32767, 32767).astype(np.int16).tobytes())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--dev", type=int, default=None)
    ap.add_argument("--sec", type=float, default=10.0)
    ap.add_argument("--out", default="usb_take.wav")
    ap.add_argument("--raw", action="store_true")
    ap.add_argument("--no-clean", action="store_true")
    args = ap.parse_args()

    if args.list:
        list_devices()
        return

    dev = args.dev
    if dev is None:
        dev, info = find_device()
        if dev is None:
            print("no input device with mic/usb/esp in its name - run --list to see what is available")
            return
        print("using device:", info["name"])
        sr = int(info["default_samplerate"])
    else:
        sr = int(sd.query_devices(dev)["default_samplerate"])

    pcm = record(dev, args.sec, sr)
    save("_usb_raw.wav", pcm, sr)
    pk = int(np.abs(pcm).max())
    print(f"length {len(pcm)/sr:.1f}s, peak {pk} ({pk/32768:.0%} of full scale)")

    x = resample(pcm, sr, OUT_SR)
    if args.no_clean:
        save(args.out, x, OUT_SR)
    else:
        b = mc.bandpass(x, OUT_SR, 80, 7000)
        d = mc.spectral_subtract(b, OUT_SR, frame=256, hop=128, over=0.8, floor=0.5)
        g = mc.noise_gate(d, OUT_SR, floor_gain=0.10)
        fv = int(OUT_SR * 0.2)
        w1 = [np.sqrt(np.mean(x[i:i + fv] ** 2)) for i in range(0, len(x) - fv, fv)]
        w2 = [np.sqrt(np.mean(g[i:i + fv] ** 2)) for i in range(0, len(g) - fv, fv)]
        if w1 and w2:
            # spectral subtraction lowers the overall level; bring the loud parts back up
            # so the two takes can be compared by ear
            ratio = float(np.percentile(w1, 80)) / max(float(np.percentile(w2, 80)), 1)
            g = g * float(np.clip(ratio, 1.0, 1.8))
        f = int(OUT_SR * 0.02)
        g[:f] *= np.linspace(0, 1, f)
        g[-f:] *= np.linspace(1, 0, f)
        save(args.out, np.clip(g, -32000, 32000), OUT_SR)

    print("saved", args.out)
    import winsound
    if args.raw:
        print("raw...")
        winsound.PlaySound("_usb_raw.wav", winsound.SND_FILENAME)
    print("cleaned...")
    winsound.PlaySound(args.out, winsound.SND_FILENAME)


if __name__ == "__main__":
    main()
