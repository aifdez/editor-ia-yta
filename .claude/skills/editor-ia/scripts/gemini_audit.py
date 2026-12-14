#!/usr/bin/env python3
"""Step 7 — Gemini listens to every cut join and flags suspects.

Extracts a 3 s clip around each join from assets/final_audio.m4a and asks
gemini-flash-latest for a verdict. Needs GEMINI_API_KEY in the environment
(source the workspace .env first). Writes analysis/join_audit.json.

usage: gemini_audit.py --project <dir> [--joins 3,19] [--votes 1]
Convergence protocol: run full; fix every suspect; rerun. A borderline join
that flips between rounds gets --votes 3 (majority decides).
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

SSL_CTX = ssl.create_default_context(cafile=certifi.where())

PROMPT = """Eres un editor de audio profesional. Este clip de 3 segundos proviene de un vídeo \
editado en español (voz masculina). Hay un CORTE de edición exactamente en el segundo 1.5 \
(se eliminó material entre las dos mitades).

Evalúa SOLO la calidad del empalme. Marca "suspect" únicamente si oyes:
- una palabra cortada a medias o una sílaba suelta pegada al corte
- una repetición/tartamudeo creado por el corte
- un click, pop o salto brusco de sonido en el empalme
- un tono de llamada/teléfono o cualquier ruido ajeno
- voz en tono muy bajo, como leyendo un guion en susurro

Una pausa natural, una respiración, o un final de palabra que se desvanece \
suavemente NO son problemas.
Responde en JSON: {"verdict": "clean" | "suspect", "issue": "<breve o vacío>"}"""

SCHEMA = {"type": "OBJECT",
          "properties": {"verdict": {"type": "STRING", "enum": ["clean", "suspect"]},
                         "issue": {"type": "STRING"}},
          "required": ["verdict"]}


def ask(wav):
    b = base64.b64encode(open(wav, "rb").read()).decode()
    body = {"contents": [{"parts": [{"text": PROMPT},
                                    {"inline_data": {"mime_type": "audio/wav", "data": b}}]}],
            "generationConfig": {"response_mime_type": "application/json",
                                 "response_schema": SCHEMA, "temperature": 0}}
    req = urllib.request.Request(URL, json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=90, context=SSL_CTX) as r:
                d = json.load(r)
            try:
                return json.loads(d["candidates"][0]["content"]["parts"][0]["text"])
            except (KeyError, IndexError, TypeError, json.JSONDecodeError):
                # HTTP 200 without a usable answer (empty candidates / safety block / truncated JSON): retry, never crash the batch
                last_err = str(d.get("promptFeedback") or d.get("error") or d)[:120]
                time.sleep(4 * (attempt + 1))
                continue
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503):
                time.sleep(8 * (attempt + 1))
                continue
            if e.code == 400:
                # 400 = an empty clip (join past the end of a TRUNCATED final_audio, disfruton-richard-garcia): it used
                # to crash the whole batch; report the join as unchecked instead of losing every other verdict
                last_err = f"HTTP 400 {e.read()[:100]!r}"
                time.sleep(4 * (attempt + 1))
                continue
            raise
        except (TimeoutError, OSError, urllib.error.URLError):
            time.sleep(5 * (attempt + 1))
    return {"verdict": "error", "issue": f"unchecked: {locals().get('last_err', 'unreachable')}"}


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ap = argparse.ArgumentParser()
ap.add_argument("--project", required=True)
ap.add_argument("--joins", default=None, help="comma list; default all")
ap.add_argument("--votes", type=int, default=1)
ap.add_argument("--workers", type=int, default=1, help="parallel Gemini requests (e.g. 8)")
ap.add_argument("--audio", default="assets/final_audio.m4a", help="audio of the montage to audit, relative to the project "
                "(e.g. a simulation of the Premiere crossfades: tools/xfade_sim.py)")
args = ap.parse_args()
PROJ = args.project

from common import lang_prompt, load_env
load_env(PROJ)
# recut.json "voice" (e.g. "voz femenina") — the prompt tells Gemini who it should hear
_rc = json.load(open(f"{PROJ}/recut.json"))
PROMPT = lang_prompt(PROMPT.replace("voz masculina", _rc.get("voice", "voz masculina")), _rc)
KEY = os.environ.get("GEMINI_API_KEY")
if not KEY:
    sys.exit("GEMINI_API_KEY not set — add it to <workspace>/.env (see .env.example) or export it")
URL = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent?key={KEY}"

cuts = json.load(open(f"{PROJ}/analysis/final_cuts_quantized.json"))
joins = [(k + 1, round(sg["fs"], 3)) for k, sg in enumerate(cuts[1:])]
if args.joins:
    want = {int(x) for x in args.joins.split(",")}
    joins = [j for j in joins if j[0] in want]

def audit_one(kf):
    k, f = kf
    wav = f"{tempfile.gettempdir()}/join_audit_{os.getpid()}_{k}.wav"         # one file per join (parallel-safe)
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-ss", f"{max(0, f-1.5):.3f}", "-t", "3",
                    "-i", f"{PROJ}/{args.audio}",
                    "-ac", "1", "-ar", "16000", wav], check=True)
    votes = [ask(wav) for _ in range(args.votes)]
    os.remove(wav)
    n_sus = sum(1 for v in votes if v["verdict"] not in ("clean", "error"))
    verdict = "suspect" if n_sus * 2 > len(votes) else ("error" if all(v["verdict"] == "error" for v in votes) else "clean")
    issue = next((v.get("issue", "") for v in votes if v["verdict"] != "clean"), "")
    r = {"join": k, "final_t": f, "verdict": verdict, "issue": issue,
         "votes": [v["verdict"] for v in votes]}
    flag = "  <-- SUSPECT" if verdict == "suspect" else ("  <-- NOT CHECKED" if verdict == "error" else "")
    print(f"join {k:2d} @ {f:8.2f}s: {verdict} {issue}{flag}", flush=True)
    if args.workers <= 1:
        time.sleep(1.2)
    return r


if args.workers > 1:
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(args.workers) as ex:
        results = sorted(ex.map(audit_one, joins), key=lambda r: r["join"])
else:
    results = [audit_one(j) for j in joins]

json.dump(results, open(f"{PROJ}/analysis/join_audit.json", "w"),
          ensure_ascii=False, indent=1)
sus = [r for r in results if r["verdict"] != "clean"]
print(f"\n{len(sus)} suspect of {len(results)}")
unchecked = [r["join"] for r in results if r["verdict"] == "error"]
if unchecked:
    print(f"{len(unchecked)} joins NOT checked (Gemini returned no answer) — re-run with --joins {','.join(map(str, unchecked))}")
