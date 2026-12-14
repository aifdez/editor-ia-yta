#!/usr/bin/env python3
"""Optional — per-second visual activity of the master (screen) video.

Mean absolute frame difference at 1 fps / 160x90 grayscale. High = scrolling,
typing, app switching (demo moments worth showing fullscreen); near-zero =
static screen. Combine with the transcript to choose pip vs cam layout spans.

usage: screen_activity.py --project <dir>
"""
import os
import argparse
import json
import subprocess
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_config

ap = argparse.ArgumentParser()
ap.add_argument("--project", required=True)
args = ap.parse_args()
cfg = load_config(args.project)
W, H = 160, 90

proc = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error",
                         "-i", cfg["master"], "-vf", f"fps=1,scale={W}:{H}",
                         "-pix_fmt", "gray", "-f", "rawvideo", "-"],
                        stdout=subprocess.PIPE)
prev, rows, t = None, [], 0
while True:
    buf = proc.stdout.read(W * H)
    if len(buf) < W * H:
        break
    f = np.frombuffer(buf, dtype=np.uint8).astype(np.int16)
    if prev is not None:
        rows.append({"t": t, "diff": round(float(np.mean(np.abs(f - prev))), 3)})
    prev, t = f, t + 1
proc.wait()
json.dump(rows, open(f"{cfg['_analysis']}/screen_activity.json", "w"))

d = np.array([r["diff"] for r in rows])
active = d > 0.15
segs, start = [], None
for i, m in enumerate(active):
    if m and start is None:
        start = i
    elif not m and start is not None:
        segs.append((start, i))
        start = None
if start is not None:
    segs.append((start, len(active)))
merged = []
for s, e in segs:
    if merged and s - merged[-1][1] < 12:
        merged[-1] = (merged[-1][0], e)
    else:
        merged.append((s, e))
print(f"active screen windows (master time):")
for s, e in [(s, e) for s, e in merged if e - s >= 6]:
    print(f"  {s:6d} -> {e:6d}  ({e-s}s)  [{s//60}:{s%60:02d} - {e//60}:{e%60:02d}]")
