#!/usr/bin/env python3
"""HDR phone footage (iPhone / Pixel HLG 10-bit, color_transfer arib-std-b67) → SDR BT.709 camera file, BEFORE sync.

flatten does no tone-mapping: HLG through it looks washed out. Both outputs keep the camera's scratch audio so
sync_offsets.py can re-measure the offset (expect a≈0, b=0).
  macOS  → Apple's avconvert (hardware, ~1.6× real time). Its output is VFR (time_base 1/600): fine for flatten,
           and the Premiere package makes a CFR copy (make_media.py + premiere_offsets.py).
  Linux  → ffmpeg zscale + tonemap=hable at npl=180 (matched to avconvert on un vídeo de cliente: 33 dB PSNR, same
           mean brightness), CFR at the camera's nominal rate, x264 crf 16, 2560x1440 by default: the float tone-map
           runs on ONE core (ffmpeg 6.1 and 8.1 alike, -filter_threads doesn't help), 4K took 2.4x real time on the
           8-vCPU server, 1440p (resized inside the first zscale) ~1.1x. 1440p keeps a 1.33x punch-in sharp at 1080p;
           pass --max-height 2160 only for bigger punch-ins. Start it in the background right after setup and
           transcribe meanwhile (the transcription only needs the master audio).
Run conversions ONE AT A TIME.

usage: hdr_to_sdr.py <raw.MOV> <out.mov|.mp4> [--max-height 1440 (Linux) / 2160 (avconvert)] [--force-ffmpeg]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

ap = argparse.ArgumentParser()
ap.add_argument("src")
ap.add_argument("out")
ap.add_argument("--max-height", type=int, default=None)
ap.add_argument("--force-ffmpeg", action="store_true")
ap.add_argument("--fps", default=None, help="output frame rate (default: the camera's nominal rate)")
args = ap.parse_args()

st = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                "stream=width,height,r_frame_rate,color_transfer:stream_side_data=rotation", "-of", "json",
                                args.src],
                               capture_output=True, text=True).stdout)["streams"][0]
if st.get("color_transfer") not in ("arib-std-b67", "smpte2084"):
    sys.exit(f"{args.src}: not HDR (color_transfer={st.get('color_transfer')}) — use it as is")

if shutil.which("avconvert") and not args.force_ffmpeg:
    preset = "Preset3840x2160" if (args.max_height or 2160) >= 2160 and st["height"] >= 2160 else "Preset1920x1080"
    subprocess.run(["avconvert", "--preset", preset, "--source", args.src, "--output", args.out, "--replace"], check=True)
    print(f"avconvert {preset} → {args.out}")
    sys.exit(0)

# ffmpeg autorotates BEFORE the filters: a ±90° display matrix (iPhone landscape stored as 2160x3840) swaps W/H
rot = next((abs(int(d.get("rotation", 0))) for d in st.get("side_data_list", []) if "rotation" in d), 0)
sw, sh = (st["height"], st["width"]) if rot % 180 == 90 else (st["width"], st["height"])
h = min(sh, args.max_height or 1440)
w = round(sw * h / sh / 2) * 2
# fps FIRST: dropping frames before the float tone-map halves the work on 60 fps phone footage (--fps 30)
vf = (f"fps={args.fps or st['r_frame_rate']},zscale=w={w}:h={h}:f=spline36:t=linear:npl=180,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
      f"zscale=t=bt709:m=bt709:r=tv,format=yuv420p")
# preset faster + at most 2 camera conversions on the server (30-nov-2026: half the time of medium, SSIM 0.994)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from camera_slot import camera_slot  # noqa: E402
with camera_slot():
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-stats", "-y", "-i", args.src,
                    "-map", "0:v:0", "-map", "0:a:0?", "-vf", vf, "-c:v", "libx264", "-preset", "faster", "-crf", "16",
                    "-g", "30", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                    "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", args.out], check=True)
print(f"ffmpeg hable/npl180 {w}x{h} CFR {args.fps or st['r_frame_rate']} → {args.out}")
