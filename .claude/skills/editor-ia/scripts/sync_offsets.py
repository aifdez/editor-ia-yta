#!/usr/bin/env python3
"""Step 1 — camera↔master sync with clock-drift model.

Cross-correlates each camera's scratch audio against the master audio:
coarse pass on 100 Hz log-RMS envelopes, refine pass at 16 kHz on anchor
windows, then a linear fit  master_t = cam_t*(1+b) + a.
Writes a/b/dur back into recut.json. Demand residuals < 5 ms; a bad fit means
the camera doesn't belong to this session or has a discontinuity.

usage: sync_offsets.py --project <dir>
"""
import argparse
import os
import re
import subprocess
import sys

import numpy as np
from scipy.signal import fftconvolve

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import SR, HOP, load_config, save_config, analysis_wav, load_wave


def envelope(x):
    n = len(x) // HOP
    e = np.sqrt(np.mean(x[: n * HOP].reshape(n, HOP) ** 2, axis=1))
    e = np.log1p(e * 100)
    return e - e.mean()


def xcorr_peak(a, b):
    c = fftconvolve(a, b[::-1], mode="full")
    return int(np.argmax(c)) - (len(b) - 1)


def refine(master, cam, cam_t, coarse, win=20.0, search=3.0):
    i0, i1 = int(cam_t * SR), int((cam_t + win) * SR)
    if i1 > len(cam):
        return None
    seg = cam[i0:i1]
    if np.sqrt(np.mean(seg**2)) < 1e-3:
        return None
    m0 = int((cam_t + coarse - search) * SR)
    m1 = int((cam_t + coarse + win + search) * SR)
    if m0 < 0 or m1 > len(master):
        return None
    lag = xcorr_peak(master[m0:m1], seg)
    return (m0 + lag - i0) / SR


ap = argparse.ArgumentParser()
ap.add_argument("--project", required=True)
args = ap.parse_args()
cfg = load_config(args.project)

master = load_wave(analysis_wav(cfg, "master", "master"))
menv = envelope(master)

for idx, cam in enumerate(cfg["cameras"]):
    # cache named by FILE, not only by index: adding a camera that sorts first used to re-use another camera's wav
    stem = re.sub(r"[^\w-]", "_", os.path.splitext(os.path.basename(cam["file"]))[0])
    x = load_wave(analysis_wav(cfg, cam, f"cam{idx}_{stem}"))
    dur = len(x) / SR
    lag = xcorr_peak(menv, envelope(x))
    coarse = lag * HOP / SR
    pts = []
    for t in np.linspace(30, dur - 60, max(9, int((dur - 90) / 60))):     # ~1 anchor per minute
        off = refine(master, x, t, coarse)
        if off is not None:
            pts.append((t, off))
    if len(pts) < 2:
        print(f"camera {idx}: SYNC FAILED (only {len(pts)} anchors)")
        continue
    ts = np.array([p[0] for p in pts])
    offs = np.array([p[1] for p in pts])
    keep = np.abs(offs - np.median(offs)) < 0.05
    b, a = np.polyfit(ts[keep], offs[keep], 1)
    # robust refit: a bad cross-correlation peak can sit INSIDE the 50 ms gate and tilt the line (one at
    # -27 ms turned a 0.3 ms fit into 22 ms / -21.7 ppm on podcast-seguridad) — drop anchors >5 ms off it
    for _ in range(2):
        k2 = keep & (np.abs(offs - (a + b * ts)) < 0.005)
        if k2.sum() >= 3 and k2.sum() < keep.sum():
            keep = k2
            b, a = np.polyfit(ts[keep], offs[keep], 1)
    resid = np.max(np.abs(offs[keep] - (a + b * ts[keep]))) * 1000
    cam.update({"a": round(float(a), 6), "b": float(b), "dur": round(dur, 3)})
    print(f"camera {idx}: master_t = cam_t*(1{b:+.2e}) {a:+.3f}  "
          f"[{keep.sum()} anchors, residual {resid:.1f} ms]"
          + ("  <-- CHECK: residual high!" if resid > 5 else ""))

# probe master duration too
r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                    "-of", "csv=p=0", cfg["master"]], capture_output=True, text=True)
cfg["master_dur"] = float(r.stdout.strip())
save_config(cfg)
print("recut.json updated")
