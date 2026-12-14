#!/usr/bin/env python3
"""Full-session verbatim Gemini listen (run BEFORE writing cuts_spec.py).

Whisper fuses restarts into clean sentences ("Claude no te, Claude no te da el…" → one
sentence) and hides whispered read-throughs, other voices and noises. Gemini listens to
the master in overlapping chunks and transcribes LITERALLY: every repetition, false
start, half-word, whisper and off-mic voice, with approximate mm:ss marks.

Outputs analysis/verbatim.json (one entry per chunk) + analysis/verbatim.txt
(chunk text with absolute master times in the headers). Compare against review.txt:
any restart Gemini hears that review.txt reads as clean is a cut to make by hand.

usage: verbatim_listen.py --project <dir> [--chunk 120] [--overlap 4] [--workers 6]
                          [--start S --end E] [--input assets/final_audio.m4a --tag final]
  --input: listen to another file (e.g. the cut, mastered audio: catches stutters left inside
  kept ranges); no analysis gain is applied and the output is analysis/verbatim_<tag>.*
"""
import tempfile
import argparse
import base64
import json
import os
import ssl
import subprocess
import sys
import time
import urllib.request

import certifi

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import lang_prompt, load_config, load_env

SSL_CTX = ssl.create_default_context(cafile=certifi.where())

PROMPT = """Transcribe este audio en español de forma LITERAL, palabra por palabra, como \
un taquígrafo judicial. Es un tramo de una grabación en bruto (antes de editar).

Reglas:
- Conserva TODAS las repeticiones, reinicios de frase, falsos arranques, palabras a medias \
("comu-"), muletillas y tartamudeos, exactamente como suenan. No limpies ni corrijas nada.
- Marca [pausa] en silencios de más de ~1 s.
- Marca [susurro: ...] si alguien habla muy bajo o lee para sí mismo.
- Marca [otra voz: ...] si habla alguien distinto de la voz principal.
- Marca [ruido: ...] para golpes, risas, teléfonos, toses, etc.
- Empieza una línea nueva en cada pausa o reinicio, y pon al principio de cada línea \
el tiempo aproximado dentro del clip en formato [mm:ss].
Devuelve solo la transcripción."""


def ask(url, wav):
    b = base64.b64encode(open(wav, "rb").read()).decode()
    body = {"contents": [{"parts": [{"text": PROMPT},
                                    {"inline_data": {"mime_type": "audio/wav", "data": b}}]}],
            "generationConfig": {"temperature": 0}}
    req = urllib.request.Request(url, json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=300, context=SSL_CTX) as r:
                d = json.load(r)
            return "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"])
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503):
                time.sleep(10 * (attempt + 1))
                continue
            raise
        except (TimeoutError, OSError, urllib.error.URLError, KeyError):
            time.sleep(6 * (attempt + 1))
    return "[ERROR: unreachable]"


ap = argparse.ArgumentParser()
ap.add_argument("--project", required=True)
ap.add_argument("--chunk", type=float, default=120.0)
ap.add_argument("--overlap", type=float, default=4.0)
ap.add_argument("--workers", type=int, default=6)
ap.add_argument("--start", type=float, default=0.0)
ap.add_argument("--end", type=float, default=None)
ap.add_argument("--input", default=None, help="file to listen to instead of the master")
ap.add_argument("--tag", default=None, help="output suffix (verbatim_<tag>.json/.txt)")
args = ap.parse_args()

cfg = load_config(args.project)
load_env(args.project)
PROMPT = lang_prompt(PROMPT, cfg)
KEY = os.environ.get("GEMINI_API_KEY") or sys.exit("GEMINI_API_KEY not set")
URL = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent?key={KEY}"
A = cfg["_analysis"]
SRC = os.path.join(cfg["_project"], args.input) if args.input else cfg["master"]
dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                     "-of", "csv=p=0", SRC]).decode().strip())
end = min(args.end or dur, dur)
gain = 0 if args.input else (cfg.get("analysis_gain_db") or 0)
NAME = f"verbatim_{args.tag}" if args.tag else "verbatim"
starts, t = [], args.start
while t < end - 1:
    starts.append(round(t, 3))
    t += args.chunk - args.overlap


def one(s):
    d = min(args.chunk, end - s)
    wav = f"{tempfile.gettempdir()}/verbatim_{os.getpid()}_{int(s * 1000)}.wav"
    # listen to the raw master with the analysis gain + a limiter (the int16 analysis wav clips)
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{s:.3f}", "-t", f"{d:.3f}",
                    "-i", SRC, "-ac", "1", "-ar", "16000",
                    "-af", f"volume={gain}dB,alimiter=limit=0.89", wav], check=True)
    txt = ask(URL, wav)
    os.remove(wav)
    print(f"chunk {s:8.1f}-{s + d:8.1f} done", flush=True)
    return {"s": s, "e": round(s + d, 3), "text": txt.strip()}


from concurrent.futures import ThreadPoolExecutor
with ThreadPoolExecutor(args.workers) as ex:
    res = sorted(ex.map(one, starts), key=lambda r: r["s"])

out = f"{A}/{NAME}.json"
old = json.load(open(out)) if os.path.exists(out) and (args.start or args.end) else []
keep = [r for r in old if not any(abs(r["s"] - n["s"]) < 1e-3 for n in res)]
res = sorted(keep + res, key=lambda r: r["s"])
json.dump(res, open(out, "w"), ensure_ascii=False, indent=1)
with open(f"{A}/{NAME}.txt", "w") as f:
    for r in res:
        m0, s0 = divmod(r["s"], 60)
        f.write(f"\n===== {'final' if args.input else 'master'} {r['s']:.1f}–{r['e']:.1f} s  ({int(m0)}:{s0:04.1f})  "
                f"[mm:ss below = + chunk start] =====\n{r['text']}\n")
print(f"wrote {out} ({len(res)} chunks)")
