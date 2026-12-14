#!/usr/bin/env python3
"""Step 2 — transcribe the master audio (faster-whisper, word timestamps)
and produce the human review sheet.

Outputs in <project>/analysis/:
  transcript.json   segments + words (v1 estimates — for TEXT, not boundaries)
  speech_groups.json / review.txt   numbered take-groups for the semantic pass

usage: transcribe.py --project <dir> [--model medium]
"""
import os
import argparse
import json
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_config, analysis_wav

ap = argparse.ArgumentParser()
ap.add_argument("--project", required=True)
ap.add_argument("--model", default="medium")
args = ap.parse_args()
cfg = load_config(args.project)
A = cfg["_analysis"]

from faster_whisper import WhisperModel

wav = analysis_wav(cfg, "master", "master")
model = WhisperModel(args.model, device="cpu", compute_type="int8", cpu_threads=8)
# decode with ffmpeg to a 16 kHz float array: faster-whisper's own PyAV decoder breaks with newer PyAV
# ("open() got an unexpected keyword argument 'metadata_errors'", un vídeo de cliente)
import subprocess
import numpy as np
audio = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", wav, "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                                     capture_output=True, check=True).stdout, np.float32)
segments, info = model.transcribe(audio, language=cfg.get("language", "es"),
                                  word_timestamps=True, vad_filter=True,
                                  vad_parameters={"min_silence_duration_ms": 300},
                                  beam_size=5)
out = {"language": info.language, "duration": info.duration, "segments": []}
for seg in segments:
    words = [{"w": w.word, "s": round(w.start, 3), "e": round(w.end, 3),
              "p": round(w.probability, 3)} for w in (seg.words or [])]
    out["segments"].append({"s": round(seg.start, 3), "e": round(seg.end, 3),
                            "text": seg.text, "words": words})
    print(f"[{seg.start:8.2f} -> {seg.end:8.2f}] {seg.text}", flush=True)
json.dump(out, open(f"{A}/transcript.json", "w"), ensure_ascii=False)

# group words into takes separated by >0.55 s and write the review sheet
words = [w for s in out["segments"] for w in s["words"]]
words.sort(key=lambda w: w["s"])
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
