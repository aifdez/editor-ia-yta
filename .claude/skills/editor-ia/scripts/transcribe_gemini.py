#!/usr/bin/env python3
"""Step 2 (any machine, no GPU) — same outputs as transcribe.py, text from the Gemini API.

faster-whisper on a CPU server takes hours for a 30-min session; mlx-whisper needs Apple
Silicon. Here the master is split at real silences into 12–30 s pieces, Gemini transcribes
each piece LITERALLY (false starts, repetitions, half-words kept — what Whisper cleans away),
and WhisperX force-aligns the words inside each piece. Gemini's own timestamps are never used:
the piece bounds are exact, so alignment cannot drift.

Numbers are asked for in letters (wav2vec2 cannot align digits); re-check on-screen figures
against the spoken words, as REGLAS §2 already asks.

Outputs in <project>/analysis/ (identical format to transcribe.py):
  transcript.json / speech_groups.json / review.txt   (+ words_aligned.json, like align.py)

usage: transcribe_gemini.py --project <dir> [--workers 8] [--tag gemini]
  --tag: write transcript_<tag>.json etc. instead (to compare against an existing transcript)
"""
import argparse
import base64
import io
import json
import os
import ssl
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import certifi
import numpy as np
from scipy.io import wavfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import SR, align_language, analysis_wav, envelope_db, lang_prompt, load_config, load_env, load_wave

SSL_CTX = ssl.create_default_context(cafile=certifi.where())

PROMPT = """Transcribe este audio en español de forma LITERAL, palabra por palabra, como \
un taquígrafo judicial. Es un tramo corto de una grabación en bruto (antes de editar).

Reglas:
- Conserva TODAS las repeticiones, reinicios de frase, falsos arranques, palabras a medias, \
muletillas ("eh", "em") y tartamudeos, exactamente como suenan. No limpies ni corrijas nada.
- Escribe los números, cifras, porcentajes y unidades CON LETRAS ("siete por ciento", \
"dos mil veinticuatro", "ochenta kilos"), nunca con dígitos ni símbolos.
- Las cifras, fechas y años EXACTAMENTE como se pronuncian, aunque te parezcan un error o no \
coincidan con datos reales que conozcas: nunca los sustituyas por el valor "correcto" o "más \
probable" (9-dic-2026: dijo "octubre de dos mil veintiséis… tres coma dos tres nueve" y \
se transcribió el dato real de 2023, "cuatro coma uno seis cero").
- Solo las palabras habladas: sin tiempos, sin etiquetas, sin corchetes, sin comentarios.
- Si alguien susurra o lee en voz baja, transcríbelo igual.
- Si no se oye ninguna palabra, devuelve exactamente: (vacío)
Devuelve solo la transcripción, en un único párrafo."""

ap = argparse.ArgumentParser()
ap.add_argument("--project", required=True)
ap.add_argument("--workers", type=int, default=8)
ap.add_argument("--min-piece", type=float, default=12.0)
ap.add_argument("--max-piece", type=float, default=30.0)
ap.add_argument("--tag", default=None)
args = ap.parse_args()

cfg = load_config(args.project)
load_env(args.project)
PROMPT = lang_prompt(PROMPT, cfg)
KEY = os.environ.get("GEMINI_API_KEY") or sys.exit("GEMINI_API_KEY not set (.env)")
URL = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent?key={KEY}"
A = cfg["_analysis"]
SUF = f"_{args.tag}" if args.tag else ""

wav = analysis_wav(cfg, "master", "master")
x = load_wave(wav)
dur = len(x) / SR
env = envelope_db(x)                      # 10 ms frames
quiet = env < -42                         # compile_cuts: speech > -38 dB, soft tail > -45 dB


# ---- 1. pieces cut in the middle of real silences --------------------------------
def silences(min_len=0.25):
    out, i, n = [], 0, len(quiet)
    while i < n:
        if quiet[i]:
            j = i
            while j < n and quiet[j]:
                j += 1
            if (j - i) / 100 >= min_len:
                out.append((i / 100, j / 100))
            i = j
        else:
            i += 1
    return out


SIL = silences()
pieces, s = [], 0.0
while s < dur - 0.05:
    if dur - s <= args.max_piece:
        pieces.append((s, dur))
        break
    cands = [(b - a, (a + b) / 2) for a, b in SIL
             if s + args.min_piece <= (a + b) / 2 <= s + args.max_piece]
    if cands:
        cut = max(cands)[1]               # the longest silence in the window
    else:                                 # nonstop speech: quietest 10 ms frame in the last 10 s
        lo, hi = int((s + args.max_piece - 10) * 100), int((s + args.max_piece) * 100)
        cut = (lo + int(np.argmin(env[lo:hi]))) / 100
    pieces.append((s, cut))
    s = cut
pieces = [(round(a, 3), round(b, 3)) for a, b in pieces]
print(f"{len(pieces)} pieces over {dur:.1f} s", flush=True)


# ---- 2. Gemini literal transcription of each piece --------------------------------
def ask(a, b):
    seg = x[int(a * SR):int(b * SR)]
    if env[int(a * 100):int(b * 100)].max(initial=-120) < -38:
        return ""                         # nothing reaches speech level
    buf = io.BytesIO()
    wavfile.write(buf, SR, (np.clip(seg, -1, 1) * 32767).astype(np.int16))
    body = {"contents": [{"parts": [{"text": PROMPT},
                                    {"inline_data": {"mime_type": "audio/wav",
                                                     "data": base64.b64encode(buf.getvalue()).decode()}}]}],
            "generationConfig": {"temperature": 0}}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=180, context=SSL_CTX) as r:
                d = json.load(r)
            txt = "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"]).strip()
            return "" if txt.strip("() .").lower() in ("vacío", "vacio", "") else " ".join(txt.split())
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503):
                time.sleep(10 * (attempt + 1))
                continue
            raise
        except (TimeoutError, OSError, urllib.error.URLError, KeyError, IndexError):
            time.sleep(6 * (attempt + 1))
    sys.exit(f"Gemini unreachable for piece {a}-{b}")


def one(p):
    t = ask(*p)
    print(f"[{p[0]:8.2f} -> {p[1]:8.2f}] {t}", flush=True)
    return t


CACHE = f"{A}/gemini_pieces{SUF}.json"            # re-runs (alignment changes) reuse the texts
cache = {}
if os.path.exists(CACHE):
    cache = {(p["s"], p["e"]): p["text"] for p in json.load(open(CACHE))}
todo = [p for p in pieces if p not in cache]
with ThreadPoolExecutor(args.workers) as ex:
    cache.update(zip(todo, ex.map(one, todo)))
texts = [cache[p] for p in pieces]
json.dump([{"s": a, "e": b, "text": t} for (a, b), t in zip(pieces, texts)], open(CACHE, "w"),
          ensure_ascii=False, indent=0)

# ---- 3. WhisperX forced alignment inside each piece -------------------------------
import whisperx

segs_in = [{"start": a, "end": b, "text": t} for (a, b), t in zip(pieces, texts) if t]
model_a, meta = whisperx.load_align_model(language_code=align_language(cfg), device="cpu")
res = whisperx.align(segs_in, model_a, meta, whisperx.load_audio(wav), "cpu",
                     return_char_alignments=False)

out = {"language": cfg.get("language", "es"), "duration": round(dur, 3), "segments": [],
       "source": "gemini-flash + whisperx"}
aligned = []
# whisperx.align splits every piece into SENTENCES: res["segments"] is longer than segs_in (never zip them)
for seg in res["segments"]:
    ws = seg.get("words", [])
    # words wav2vec could not place (symbols) get interpolated between their neighbours
    for i, w in enumerate(ws):
        if "start" not in w:
            prev = next((ws[j]["end"] for j in range(i - 1, -1, -1) if "end" in ws[j]), seg["start"])
            nxt = next((ws[j]["start"] for j in range(i + 1, len(ws)) if "start" in ws[j]), seg["end"])
            w["start"], w["end"], w["score"] = prev, max(prev, nxt), 0.0
    words = [{"w": " " + w["word"], "s": round(w["start"], 3), "e": round(w["end"], 3),
              "p": round(w.get("score", 0), 3)} for w in ws]
    if not words:
        continue
    out["segments"].append({"s": round(seg["start"], 3), "e": round(seg["end"], 3),
                            "text": " " + seg["text"].strip(), "words": words})
    aligned += [{"w": w["w"].strip(), "s": w["s"], "e": w["e"], "score": w["p"]} for w in words]
json.dump(out, open(f"{A}/transcript{SUF}.json", "w"), ensure_ascii=False)
json.dump(aligned, open(f"{A}/words_aligned{SUF}.json", "w"), ensure_ascii=False)

# ---- 4. identical grouping / review sheet to transcribe.py ------------------------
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
json.dump(gout, open(f"{A}/speech_groups{SUF}.json", "w"), ensure_ascii=False)
with open(f"{A}/review{SUF}.txt", "w") as f:
    for i, g in enumerate(gout):
        f.write(f"[{i:4d}] {g['s']:8.2f}-{g['e']:8.2f} | {g['text']}\n")
        if i + 1 < len(gout):
            gap = gout[i + 1]["s"] - g["e"]
            if gap >= 1.5:
                f.write(f"       ---- gap {gap:.1f}s ----\n")
print(f"wrote transcript{SUF}.json, words_aligned{SUF}.json, speech_groups{SUF}.json, "
      f"review{SUF}.txt ({len(gout)} groups, {len(aligned)} words)")
