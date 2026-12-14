#!/usr/bin/env python3
"""Step 6 — flatten the cut list into final-timeline assets.

Produces in <project>/assets/:
  cam.mp4          camera on the final timeline (video-only; black filler
                   where no camera covers a kept range)
  screen.mp4       master's video track on the same timeline (video-only)
  final_audio.m4a  master audio, per-segment 8 ms edge fades (or the
                   per-range fade_in / fade_out), concatenated

All boundaries are quantized to the frame grid FIRST so audio and video stay
sample/frame locked. Camera source times use the drift model from recut.json:
cam_t = (master_t - a) / (1 + b). Segments encode in parallel (VideoToolbox),
then concat with -c copy.

Optional framing (punch-ins cropped from a high-res camera, e.g. 4K → 1080p):
  * per range in final_cuts.json (from cuts_spec overrides): "zoom" (>=1),
    "cx"/"cy" = crop centre as a fraction of the source frame;
  * recut.json "punch": {"zooms": [1.0, 1.3], "cx": 0.5, "cy": 0.45} assigns
    zooms[k % len] to segment k, so every jump cut alternates framing.
recut.json "screen": false skips screen.mp4 (single-source sessions).
Multi-camera sessions (podcast, interview): tag each camera with "angle" and define
recut.json "views": {"cam_a": {"angle": "A"}, "cam_b": {"angle": "B"},
"cam_b_close": {"angle": "B", "zoom": 1.4, "cx": 0.52, "cy": 0.36}} — one asset per view
(assets/<view>.mp4, black where that angle has no coverage), all frame-locked to the same
timeline, instead of cam.mp4. The composition picks the view per shot; per-segment coverage
is written to final_cuts_quantized.json ("views": {name: covered}).
Realización A/B into cam.mp4 (interview with 2 angles, no composition-side switching): recut.json "angle_cycle": ["A", "B"]
alternates the camera angle at every cut; a cuts_spec "angle" override pins a range. Premiere follows each cut's cam_file.
recut.json "audio_master" masters final_audio.m4a (voice chain + make-up gain
to a LUFS target + limiter) — see the block above the audio encode.
Encoded segments are cached under names keyed by their parameters, so a
changed cut list re-encodes exactly the segments that changed.

usage: flatten.py --project <dir> [--audio-only]
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_config, frame_dur

ap = argparse.ArgumentParser()
ap.add_argument("--project", required=True)
ap.add_argument("--audio-only", action="store_true")
args = ap.parse_args()
cfg = load_config(args.project)
A, ASSETS = cfg["_analysis"], cfg["_assets"]
TMP = f"{cfg['_project']}/.flatten_tmp"
os.makedirs(TMP, exist_ok=True)
FRAME = frame_dur(cfg)
FPS = f"{cfg.get('fps', [30000, 1001])[0]}/{cfg.get('fps', [30000, 1001])[1]}"
W, H = cfg.get("canvas", [1920, 1080])


def q(t):
    return round(t / FRAME) * FRAME


def cam_source(ms, me, angle=None):
    """(file, source_t) of the camera covering master window [ms, me), or None.
    angle: only cameras tagged with that "angle" (multi-camera views)."""
    for cam in cfg["cameras"]:
        if cam.get("a") is None:
            continue
        if angle is not None and cam.get("angle") != angle:
            continue
        start = cam["a"]  # master time of cam t=0
        end = cam["dur"] * (1 + cam["b"]) + cam["a"]
        if ms >= start and me <= end:
            return cam["file"], (ms - cam["a"]) / (1 + cam["b"])
    return None, None


cuts = json.load(open(f"{A}/final_cuts.json"))

# split ranges that straddle a camera boundary
bounds = []
for cam in cfg["cameras"]:
    if cam.get("a") is not None:
        bounds += [cam["a"], cam["dur"] * (1 + cam["b"]) + cam["a"]]
split = []
for c in cuts:
    s, e = c["s"], c["e"]
    inner = sorted(b for b in bounds if s < b < e)
    prev = s
    for b in inner + [e]:
        if b - prev > 0.05:
            piece = {"s": prev, "e": b, "layout": c["layout"]}
            if b == e and "fade_out" in c:
                piece["fade_out"] = c["fade_out"]
            if prev == s and "fade_in" in c:
                piece["fade_in"] = c["fade_in"]
            for k in ("zoom", "cx", "cy", "angle"):
                if k in c:
                    piece[k] = c[k]
            split.append(piece)
        prev = b

PUNCH = cfg.get("punch") or {}
VIEWS = cfg.get("views") or {}
segs, t_final = [], 0.0
for c in split:
    s, e = q(c["s"]), q(c["e"])
    if e - s < 2 * FRAME:
        continue
    dur = e - s
    # 4-dic-2026 (un vídeo de cliente, entrevista con 2 ángulos): cam.mp4 = realización A/B. "angle" por tramo (cuts_spec) o
    # recut.json "angle_cycle": ["A", "B"] (alterna en cada corte). El paquete de Premiere sigue a cam_file de cada corte.
    ang = c.get("angle") or ((cfg.get("angle_cycle") or [None])[len(segs) % len(cfg.get("angle_cycle") or [None])])
    f, cam_t = cam_source(s, e, ang)
    if f is None and ang is not None:
        f, cam_t = cam_source(s, e)
    sg = {"ms": round(s, 6), "me": round(e, 6), "dur": round(dur, 6),
          "fs": round(t_final, 6), "layout": c["layout"], "cam_file": f,
          "cam_t": None if cam_t is None else round(cam_t, 6),
          "frames": round(dur / FRAME)}
    if ang is not None:
        sg["angle"] = ang
    for k in ("fade_out", "fade_in"):
        if k in c:
            sg[k] = c[k]
    zooms = PUNCH.get("zooms")
    z = c.get("zoom", zooms[len(segs) % len(zooms)] if zooms else 1.0)
    if z and abs(z - 1.0) > 1e-6:
        sg["zoom"] = z
        sg["cx"] = c.get("cx", PUNCH.get("cx", 0.5))
        sg["cy"] = c.get("cy", PUNCH.get("cy", 0.5))
    if VIEWS:
        sg["views"] = {v: cam_source(s, e, vd.get("angle"))[0] is not None for v, vd in VIEWS.items()}
    segs.append(sg)
    t_final += dur
total = t_final
print(f"segments: {len(segs)}, final duration {total:.2f}s ({total/60:.2f} min)")
json.dump(segs, open(f"{A}/final_cuts_quantized.json", "w"), indent=1)

wins = []
for sg in segs:
    if wins and wins[-1]["layout"] == sg["layout"] and abs(wins[-1]["e"] - sg["fs"]) < 0.01:
        wins[-1]["e"] = round(sg["fs"] + sg["dur"], 3)
    else:
        wins.append({"s": round(sg["fs"], 3), "e": round(sg["fs"] + sg["dur"], 3),
                     "layout": sg["layout"]})
json.dump(wins, open(f"{A}/layout_windows.json", "w"), indent=1)
print(f"layout windows: {len(wins)}: " +
      " | ".join(f"{w['layout']} {w['s']}-{w['e']}" for w in wins))

def _has_videotoolbox():
    r = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"],
                       capture_output=True, text=True)
    return "h264_videotoolbox" in r.stdout


VT = _has_videotoolbox()
# track timescale must be finer than the frame rate: with B-frames (VideoToolbox
# ignores -bf 0) a 1/30 time base cannot hold the reorder offsets and frames get
# duplicate/skipped PTS (±1 frame jitter downstream). 30/1 → 30000, 30000/1001 → 30000.
_FPS_NUM = cfg.get("fps", [30000, 1001])[0]
TIMESCALE = _FPS_NUM if _FPS_NUM >= 1000 else _FPS_NUM * 1000
_COMMON = ["-pix_fmt", "yuv420p",
           "-video_track_timescale", str(TIMESCALE),
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]


def enc_args(bitrate):
    """Hardware encode on macOS, libx264 elsewhere (slower but identical pipeline)."""
    if VT:
        return ["-c:v", "h264_videotoolbox", "-b:v", bitrate, "-profile:v", "high"] + _COMMON
    return ["-c:v", "libx264", "-preset", "fast", "-crf", "18", "-profile:v", "high"] + _COMMON


def _cached(prefix, i, *key):
    """Segment file name keyed by its encode parameters (stale-cache safe)."""
    h = hashlib.sha1(json.dumps(key).encode()).hexdigest()[:10]
    return f"{TMP}/{prefix}_{i:04d}_{h}.mp4"


def cam_vf(sg):
    # setpts first: after the half-frame-early seek the first kept frame arrives at +FRAME/2, and the CFR muxer
    # (mp4 output) filled slot 0 with a copy of it — every segment showed its first frame twice and then ran one
    # frame behind its sound (un vídeo de cliente, ffmpeg 6.1: premiere_offsets −1 on 587/589 cuts).
    if "zoom" not in sg:
        return f"setpts=PTS-STARTPTS,fps={FPS},scale={W}:{H}"
    z, cx, cy = sg["zoom"], sg["cx"], sg["cy"]
    # crop a 1/z window centred on (cx, cy), clamped inside the source frame
    crop = (f"crop=w=iw/{z}:h=ih/{z}:"
            f"x='clip({cx}*iw-iw/{z}/2,0,iw-iw/{z})':"
            f"y='clip({cy}*ih-ih/{z}/2,0,ih-ih/{z})'")
    return f"setpts=PTS-STARTPTS,fps={FPS},{crop},scale={W}:{H}:flags=lanczos"


def view_seg(sg, vd):
    """The segment as seen by one multi-camera view (its angle's camera + its framing)."""
    f, cam_t = cam_source(sg["ms"], sg["me"], vd.get("angle"))
    v = {k: sg[k] for k in ("frames",)}
    v["cam_file"], v["cam_t"] = f, None if cam_t is None else round(cam_t, 6)
    if vd.get("zoom", 1.0) != 1.0:
        v["zoom"], v["cx"], v["cy"] = vd["zoom"], vd.get("cx", 0.5), vd.get("cy", 0.5)
    return v


def _cache_ok(out, frames):
    """A cached segment is reused only if it holds exactly `frames` video frames: an ffmpeg stopped with
    SIGTERM (an interrupted flatten) still finalizes a valid but TRUNCATED mp4 — one such segment left
    cam_a 1427 frames short (podcast-seguridad)."""
    if not (os.path.exists(out) and os.path.getsize(out) > 0):
        return False
    n = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", out], capture_output=True, text=True).stdout.strip()
    return n.isdigit() and int(n) == frames


def enc_cam(i, sg, prefix="cam"):
    vf = cam_vf(sg)
    out = _cached(prefix, i, sg["cam_file"], sg["cam_t"], sg["frames"], vf, W, H, FPS, "near", TIMESCALE)
    if _cache_ok(out, sg["frames"]):
        return out
    if sg["cam_file"] is None:
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
               "-i", f"color=c=black:s={W}x{H}:r={FPS}",
               "-frames:v", str(sg["frames"]), "-an"] + enc_args("12M") + [out]
    else:
        # accurate seek returns the first frame AT OR AFTER the seek time, so
        # seeking half a frame early picks the NEAREST source frame (otherwise
        # every segment's picture leads its sound by 0-1 frame, ~17 ms average)
        # hardware decode on macOS: bit-identical frames (PSNR inf vs software) and ~2x faster on
        # 4K HEVC 10-bit camera files (Canon MVI), so the segment cache stays valid either way
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"] + (["-hwaccel", "videotoolbox"] if VT else []) + [
               "-ss", f"{max(0.0, sg['cam_t'] - FRAME / 2):.6f}", "-i", sg["cam_file"],
               "-frames:v", str(sg["frames"]),
               "-vf", vf, "-an"] + enc_args("12M") + [out]
    subprocess.run(cmd, check=True, capture_output=True)
    return out


def enc_screen(i, sg):
    out = _cached("scr", i, cfg["master"], sg["ms"], sg["frames"], W, H, FPS, TIMESCALE)
    if _cache_ok(out, sg["frames"]):
        return out
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
           "-ss", f"{sg['ms']:.6f}", "-i", cfg["master"],
           "-frames:v", str(sg["frames"]),
           "-vf", f"fps={FPS},scale={W}:{H}", "-an"] + enc_args("8M") + [out]
    subprocess.run(cmd, check=True, capture_output=True)
    return out


if not args.audio_only:
    want_screen = cfg.get("screen", True)
    with ThreadPoolExecutor(max_workers=4) as ex:
        if VIEWS:
            outputs = [(v, list(ex.map(lambda t, vd=vd, v=v: enc_cam(t[0], view_seg(t[1], vd), v),
                                       enumerate(segs)))) for v, vd in VIEWS.items()]
        else:
            outputs = [("cam", list(ex.map(lambda t: enc_cam(*t), enumerate(segs))))]
        if want_screen:
            outputs.append(("screen", list(ex.map(lambda t: enc_screen(*t), enumerate(segs)))))
    for name, files in outputs:
        lst = f"{TMP}/{name}_list.txt"
        # concat demuxer resolves relative entries against the LIST file's
        # directory, so entries must be bare basenames. The explicit duration
        # (frames / fps) matters: without it the demuxer offsets each segment
        # by its container duration rounded to ms (4.334 s for 130 frames), and
        # over ~170 segments the timestamps drift 2+ frames behind the audio.
        with open(lst, "w") as f:
            for p, sg in zip(files, segs):
                f.write(f"file '{os.path.basename(p)}'\nduration {sg['frames'] * FRAME:.6f}\n")
        cat = f"{TMP}/{name}_concat.mp4"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                        "-movflags", "+faststart", cat], check=True)
        # The µs-rounded concat durations leave some segment offsets 1 tick off, VideoToolbox's DTS then
        # collide, and the muxer bumps DTS — and PTS — by +1 tick on ~8 % of frames (1002 instead of 1001).
        # HyperFrames' extractor (setpts PTS-1 tick, fps round=up) puts those frames in the NEXT slot: one
        # frame repeated + one skipped, every few frames (un vídeo de cliente v1). Re-time every packet exactly:
        # PTS on the frame grid, DTS = packet index minus the B-frame reorder delay. Bit-identical frames.
        fps_n, fps_d = cfg.get("fps", [30000, 1001])
        tick = TIMESCALE * fps_d // fps_n
        delay = int(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                    "stream=has_b_frames", "-of", "csv=p=0", cat],
                                   capture_output=True, text=True).stdout.strip() or 0)
        if TIMESCALE * fps_d % fps_n == 0:
            subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", cat, "-map", "0:v:0", "-c", "copy",
                            "-bsf:v", f"setts=pts=round(PTS/{tick})*{tick}:dts=(N-{delay})*{tick}",
                            "-video_track_timescale", str(TIMESCALE), "-movflags", "+faststart",
                            f"{ASSETS}/{name}.mp4"], check=True)
            pts = sorted(int(x) for x in subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts", "-of", "csv=p=0",
                 f"{ASSETS}/{name}.mp4"], capture_output=True, text=True).stdout.split())
            bad = sum(1 for i, p in enumerate(pts) if p != i * tick)
            print(f"wrote {ASSETS}/{name}.mp4 (exact PTS: {len(pts) - bad}/{len(pts)} frames on the grid)")
            if bad:
                raise SystemExit(f"{name}.mp4: {bad} frames off the frame grid")
        else:
            os.replace(cat, f"{ASSETS}/{name}.mp4")
            print(f"wrote {ASSETS}/{name}.mp4 (timescale not a multiple of the frame duration: PTS not re-timed)")

filters, parts = [], []
for i, sg in enumerate(segs):
    fo, fi = sg.get("fade_out", 0.008), sg.get("fade_in", 0.008)
    # a split that only exists because a camera file starts/ends there (master-contiguous neighbours) is not
    # an edit: no 8 ms micro-fades in the middle of a word (multi-camera sessions split at every file edge)
    cont_in = i > 0 and abs(segs[i - 1]["me"] - sg["ms"]) < 1e-6
    cont_out = i + 1 < len(segs) and abs(segs[i + 1]["ms"] - sg["me"]) < 1e-6
    fades = ([] if cont_in else [f"afade=t=in:st=0:d={fi:.3f}"]) + \
            ([] if cont_out else [f"afade=t=out:st={sg['dur']-fo:.6f}:d={fo:.3f}"])
    filters.append(
        f"[0:a]atrim=start={sg['ms']:.6f}:end={sg['me']:.6f},asetpts=PTS-STARTPTS"
        + "".join("," + f for f in fades) + f"[a{i}]")
    parts.append(f"[a{i}]")
graph = ";".join(filters) + ";" + "".join(parts) + f"concat=n={len(segs)}:v=0:a=1[out]"
gf = f"{TMP}/audio_graph.txt"
open(gf, "w").write(graph)


def integrated_lufs(path, af=""):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path,
                        "-af", (af + "," if af else "") + "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True)
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)[-1])


# recut.json "audio_master": {"lufs": -14, "tp": -1.5, "chain": "<ffmpeg -af>"}
# runs the voice chain over the concatenated cut, then a measured make-up gain
# to the target loudness and a peak limiter (quiet phone / gated mic sources).
# 30-nov-2026 la voz del cliente NUNCA se trata — ni cadena (highpass, compresor, reducción de ruido...), ni
# ganancia, ni limitador, ni −14 LUFS: el tratamiento la dejaba robótica. audio_master y layout_gain_db se IGNORAN.
MASTER = None
if cfg.get("audio_master") or cfg.get("layout_gain_db"):
    print("AVISO: recut.json trae audio_master/layout_gain_db y se IGNORA aquí: el volumen y el canal de la voz los arregla finalizar.py al montar el MP4. Quítalo del recut.json.")
AAC = ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]
def assemble_raw(out_wav, sr=48000):
    """The cut audio assembled directly (numpy): decode the master once, take each segment's samples, apply the
    same linear edge fades as the afade graph above, concatenate. The ffmpeg graph (one atrim branch per segment
    behind a 375-way split) took ~75 min on a loaded machine for a 24-min cut (un vídeo de cliente); this takes seconds.
    Segment length = round(end·sr) − round(start·sr) on the montage timeline, so audio stays frame-locked at any fps."""
    import numpy as np
    import scipy.io.wavfile as wavfile
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", cfg["master"], "-map", "0:a:0", "-ac", "2", "-ar", str(sr),
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(pcm, np.float32).reshape(-1, 2)
    parts = []
    for i, sg in enumerate(segs):
        # length from the GLOBAL timeline (round(end·sr) − round(start·sr)): at 29.97 fps a frame is 1601.6 samples and
        # rounding each segment's own length drifted the montage audio up to ±5 samples over 90 segments
        # (un vídeo de cliente); at 30 / 25 / 24 fps it is the same integer as before
        a = int(round(sg["ms"] * sr))
        n = int(round((sg["fs"] + sg["dur"]) * sr)) - int(round(sg["fs"] * sr))
        y = np.zeros((n, 2), np.float32)
        chunk = x[a:a + n]
        y[:len(chunk)] = chunk
        # recut.json "layout_gain_db": {"pip": 3.8} — e.g. the speaker sits further from the mic while presenting a
        # screen (un vídeo de cliente: the iPad part measured 4 LU under the camera parts); applied before the master chain
        g = 0.0  # layout_gain_db ignorado: la voz no se toca (30-nov-2026)
        if g:
            y *= np.float32(10 ** (g / 20))
        fo, fi = sg.get("fade_out", 0.008), sg.get("fade_in", 0.008)
        cont_in = i > 0 and abs(segs[i - 1]["me"] - sg["ms"]) < 1e-6
        cont_out = i + 1 < len(segs) and abs(segs[i + 1]["ms"] - sg["me"]) < 1e-6
        if not cont_in:
            k = min(n, int(round(fi * sr)))
            y[:k] *= np.linspace(0, 1, k, endpoint=False, dtype=np.float32)[:, None]
        if not cont_out:
            k = min(n, int(round(fo * sr)))
            y[n - k:] *= np.linspace(1, 0, k, dtype=np.float32)[:, None]
        parts.append(y)
    wavfile.write(out_wav, sr, np.concatenate(parts))


raw = f"{TMP}/final_audio_raw.wav"
assemble_raw(raw)
if MASTER:
    chain = MASTER.get("chain", "")
    gain = MASTER.get("lufs", -14) - integrated_lufs(raw, chain)
    af = (chain + "," if chain else "") + \
        f"volume={gain:.2f}dB,aresample=192000,alimiter=limit={MASTER.get('tp', -1.5)}dB:level=false:latency=1,aresample=48000"
    # ≈ true-peak limiting, identical to premiere/make_media.py (same filter → the XML voice verifies at lag 0)
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", raw,
                    "-af", af] + AAC + [f"{ASSETS}/final_audio.m4a"], check=True)
    print(f"mastered audio: make-up {gain:+.1f} dB -> "
          f"{integrated_lufs(f'{ASSETS}/final_audio.m4a'):.1f} LUFS")
else:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", raw]
                   + AAC + [f"{ASSETS}/final_audio.m4a"], check=True)
print(f"wrote {ASSETS}/final_audio.m4a")

for f in ["cam.mp4", "screen.mp4", "final_audio.m4a"] + [f"{v}.mp4" for v in VIEWS]:
    if not os.path.exists(f"{ASSETS}/{f}"):
        continue
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", f"{ASSETS}/{f}"], capture_output=True, text=True)
    print(f"{f}: {r.stdout.strip()}s (target {total:.3f})")
