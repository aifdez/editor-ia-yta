#!/usr/bin/env python3
"""Step 2 (Apple Silicon) — same outputs as transcribe.py, on the GPU with mlx-whisper.

faster-whisper runs on the CPU only: 32 min of audio took >2 h while a second session was
transcribing at the same time (two 8-thread processes on 10 cores). mlx-whisper with
large-v3-turbo does it in a few minutes on the M-series GPU and its text is at least as good.
Word times are only v1 estimates either way — boundaries still come from align.py (WhisperX).
Do NOT pass hallucination_silence_threshold: on podcast-ventas it dropped the first words after
~1 s pauses ("Incluso puede", "presupuestos diferentes", "Empieza por la"…, 10+ cases) — a cut
placed in that "gap" would delete real speech. Cross-check against verbatim_listen.py anyway.

Runs on its own venv (keeps ~/.venvs/recut untouched):
  uv venv ~/.venvs/mlxw --python 3.12 && VIRTUAL_ENV=~/.venvs/mlxw uv pip install mlx-whisper

usage: ~/.venvs/mlxw/bin/python transcribe_mlx.py --project <dir> [--model mlx-community/whisper-large-v3-turbo]
"""
import argparse
import json
import os
import subprocess
import sys

ap = argparse.ArgumentParser()
ap.add_argument("--project", required=True)
ap.add_argument("--model", default="mlx-community/whisper-large-v3-turbo")
args = ap.parse_args()

cfg = json.load(open(os.path.join(args.project, "recut.json")))
A = os.path.join(args.project, "analysis")
os.makedirs(A, exist_ok=True)
wav = os.path.join(A, "master.wav")          # same analysis wav as the rest of the pipeline
if not os.path.exists(wav):
    root = os.path.dirname(os.path.dirname(os.path.abspath(args.project)))
    src = cfg["master"] if os.path.isabs(cfg["master"]) else os.path.join(root, cfg["master"])
    gain = cfg.get("analysis_gain_db")
    af = ["-af", f"volume={gain}dB"] if gain else []
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-vn",
                    "-ac", "1", "-ar", "16000"] + af + [wav], check=True)

import mlx_whisper

res = mlx_whisper.transcribe(wav, path_or_hf_repo=args.model, language=cfg.get("language", "es"),
                             word_timestamps=True, condition_on_previous_text=False,
                             hallucination_silence_threshold=2.0, verbose=False)
out = {"language": res.get("language"), "duration": None, "segments": []}
for seg in res["segments"]:
    words = [{"w": w["word"], "s": round(w["start"], 3), "e": round(w["end"], 3),
              "p": round(w.get("probability", 1.0), 3)} for w in seg.get("words", [])]
    if not words:
        continue
    out["segments"].append({"s": round(seg["start"], 3), "e": round(seg["end"], 3),
                            "text": seg["text"], "words": words})
    print(f"[{seg['start']:8.2f} -> {seg['end']:8.2f}] {seg['text']}", flush=True)
out["duration"] = out["segments"][-1]["e"] if out["segments"] else 0
json.dump(out, open(f"{A}/transcript.json", "w"), ensure_ascii=False)

# identical grouping / review sheet to transcribe.py
words = sorted([w for s in out["segments"] for w in s["words"]], key=lambda w: w["s"])
groups, cur = [], {"s": words[0]["s"], "e": words[0]["e"], "words": [words[0]]}
for w in words[1:]:
    if w["s"] - cur["e"] <= 0.55:
        cur["e"] = max(cur["e"], w["e"])
        cur["words"].append(w)
    else:
        groups.append(cur)
        cur = {"s": w["s"], "e": w["e"], "words": [w]}
groups.append(cur)
gout = [{"s": round(g["s"], 3), "e": round(g["e"], 3),
         "text": "".join(w["w"] for w in g["words"]).strip()} for g in groups]
json.dump(gout, open(f"{A}/speech_groups.json", "w"), ensure_ascii=False)
with open(f"{A}/review.txt", "w") as f:
    for i, g in enumerate(gout):
        f.write(f"[{i:4d}] {g['s']:8.2f}-{g['e']:8.2f} | {g['text']}\n")
        if i + 1 < len(gout):
            gap = gout[i + 1]["s"] - g["e"]
            if gap >= 1.5:
                f.write(f"       ---- gap {gap:.1f}s ----\n")
print(f"wrote transcript.json, speech_groups.json, review.txt ({len(gout)} groups)")
