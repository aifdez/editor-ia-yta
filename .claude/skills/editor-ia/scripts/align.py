#!/usr/bin/env python3
"""Step 3 — force-align the transcript with wav2vec2 (WhisperX).

Boundary truth. Whisper's word times (transcript.json) are estimates that are
often 100-200 ms off; the aligned times here are what cuts are placed from.

usage: align.py --project <dir>
"""
import os
import argparse
import json
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_config, analysis_wav, align_language

ap = argparse.ArgumentParser()
ap.add_argument("--project", required=True)
args = ap.parse_args()
cfg = load_config(args.project)
A = cfg["_analysis"]

import whisperx

tr = json.load(open(f"{A}/transcript.json"))
segments = [{"start": s["s"], "end": s["e"], "text": s["text"]} for s in tr["segments"]]
audio = whisperx.load_audio(analysis_wav(cfg, "master", "master"))
model_a, metadata = whisperx.load_align_model(language_code=align_language(cfg),
                                              device="cpu")
result = whisperx.align(segments, model_a, metadata, audio, "cpu",
                        return_char_alignments=False, print_progress=True)
words = []
for seg in result["segments"]:
    for w in seg.get("words", []):
        words.append({"w": w.get("word", ""),
                      "s": round(w["start"], 3) if "start" in w else None,
                      "e": round(w["end"], 3) if "end" in w else None,
                      "score": round(w.get("score", 0), 3)})
json.dump(words, open(f"{A}/words_aligned.json", "w"), ensure_ascii=False)
ok = sum(1 for w in words if w["s"] is not None)
print(f"aligned {ok}/{len(words)} words -> words_aligned.json")
