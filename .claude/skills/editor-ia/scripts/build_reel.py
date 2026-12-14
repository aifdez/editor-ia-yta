#!/usr/bin/env python3
"""Step 9 — build the join-review reel for human sign-off.

3 s (±1.5 s) around every cut join, numbered "JOIN N", red flash at the
splice. The human replies with the numbers that sound wrong; each maps 1:1 to
an entry in final_cuts_quantized.json. Rebuild after every cut-list change —
the numbering shifts.

usage: build_reel.py --project <dir> --out <path.mp4>
"""
import re
import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_config

# drawtext needs an explicit fontfile on some ffmpeg builds; first match wins
FONT_CANDIDATES = [
    "/System/Library/Fonts/Helvetica.ttc",                      # macOS
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",     # Debian/Ubuntu
    "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf",   # Fedora
    "C:/Windows/Fonts/arialbd.ttf",                             # Windows
]
FONT = next((f for f in FONT_CANDIDATES if os.path.exists(f)), None)
if FONT and re.match(r"^[A-Za-z]:", FONT):
    FONT = FONT[0] + "\\:" + FONT[2:]   # C\:/Windows/... para drawtext
if FONT is None:
    sys.exit("build_reel: no drawtext font found — add your font path to FONT_CANDIDATES")

ap = argparse.ArgumentParser()
ap.add_argument("--project", required=True)
ap.add_argument("--out", required=True)
args = ap.parse_args()
cfg = load_config(args.project)
PROJ = cfg["_project"]
TMP = f"{PROJ}/.reel_tmp"
os.makedirs(TMP, exist_ok=True)
FPS = f"{cfg.get('fps', [30000, 1001])[0]}/{cfg.get('fps', [30000, 1001])[1]}"

cuts = json.load(open(f"{PROJ}/analysis/final_cuts_quantized.json"))
joins = [(k + 1, sg["fs"]) for k, sg in enumerate(cuts[1:])]
# multi-camera projects have one asset per view (recut.json "views") instead of cam.mp4
# (per join: the first view whose angle covers the segment after the join — a partial angle is black
# elsewhere — falling back to the first view)
VIDEO = f"{PROJ}/assets/cam.mp4"
VIEWS = list(cfg.get("views") or {})


def video_for(k):
    if os.path.exists(VIDEO) or not VIEWS:
        return VIDEO
    cov = cuts[k].get("views", {})
    return f"{PROJ}/assets/{next((v for v in VIEWS if cov.get(v)), VIEWS[0])}.mp4"


def clip(kf):
    k, f = kf
    s = max(0.0, f - 1.5)
    m = f - s
    vf = (f"scale=960:540,"
          f"drawtext=fontfile={FONT}:text='JOIN {k}':x=24:y=24:fontsize=54:"
          f"fontcolor=white:box=1:boxcolor=black@0.65:boxborderw=12,"
          f"drawbox=x=0:y=0:w=iw:h=14:color=red@0.9:t=fill:"
          f"enable='between(t,{m-0.08:.3f},{m+0.08:.3f})'")
    out = f"{TMP}/j{k:03d}.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-ss", f"{s:.3f}", "-t", "3", "-i", video_for(k),
                    "-ss", f"{s:.3f}", "-t", "3", "-i", f"{PROJ}/assets/final_audio.m4a",
                    "-map", "0:v", "-map", "1:a", "-vf", vf, "-r", FPS,
                    "-c:v", "h264_videotoolbox", "-b:v", "4M",
                    "-video_track_timescale", str(cfg.get("fps", [30000, 1001])[0] * (1 if cfg.get("fps", [30000, 1001])[0] >= 1000 else 1000)),
                    "-c:a", "aac", "-b:a", "160k", "-ar", "48000", out], check=True)
    return out


with ThreadPoolExecutor(max_workers=4) as ex:
    files = list(ex.map(clip, joins))
# concat demuxer resolves relative entries against the list file's directory
with open(f"{TMP}/list.txt", "w") as f:
    for p in files:
        f.write(f"file '{os.path.basename(p)}'\n")
subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "concat", "-safe", "0", "-i", f"{TMP}/list.txt",
                "-c", "copy", "-movflags", "+faststart", args.out], check=True)
d = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                    "-of", "csv=p=0", args.out], capture_output=True, text=True).stdout.strip()
print(f"wrote {args.out} ({len(joins)} joins, {float(d):.1f}s)")
