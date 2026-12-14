#!/usr/bin/env python3
"""Las palabras del montaje en la línea de tiempo FINAL (para subtítulos, rótulos sincronizados y el .srt de YouTube).

Lee analysis/words_aligned.json (tiempos del bruto, alineados con WhisperX) y analysis/final_cuts_quantized.json
(qué trozos del bruto se quedan y dónde caen en el vídeo final) y escribe:
  analysis/palabras_finales.json   [{"w": "Hola", "s": 0.12, "e": 0.41}, …]   segundos del vídeo final
  analysis/guion_final.txt         el texto del montaje, con el minuto de cada frase
  <out>.srt                        subtítulos para subir a YouTube (si se pasa --srt)

Uso: palabras_finales.py --project videos/<nombre> [--srt entregas/<nombre>.srt] [--max-chars 42]
Rehazlo después de CADA cambio de cortes (los tiempos se mueven).
"""
import argparse
import json
import os
import re

ap = argparse.ArgumentParser()
ap.add_argument("--project", required=True)
ap.add_argument("--srt", default=None)
ap.add_argument("--max-chars", type=int, default=42, help="caracteres por línea de subtítulo")
args = ap.parse_args()
A = f"{args.project}/analysis"

cuts = json.load(open(f"{A}/final_cuts_quantized.json", encoding="utf-8"))
words = json.load(open(f"{A}/words_aligned.json", encoding="utf-8"))
words = sorted((w for w in words if w.get("s") is not None and w.get("e") is not None), key=lambda w: w["s"])

out = []
for w in words:
    mid = (w["s"] + w["e"]) / 2
    for sg in cuts:
        if sg.get("slate") or "ms" not in sg:
            continue
        if sg["ms"] <= mid <= sg["me"]:
            fs, fe = sg["fs"], sg["fs"] + sg["dur"]
            s = max(fs, sg["fs"] + (w["s"] - sg["ms"]))
            e = min(fe, sg["fs"] + (w["e"] - sg["ms"]))
            if e > s:
                out.append({"w": w["w"], "s": round(s, 3), "e": round(e, 3)})
            break

json.dump(out, open(f"{A}/palabras_finales.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)


def mmss(t):
    return f"{int(t // 60):02d}:{int(t % 60):02d}"


# guion legible: una línea por frase (corta en . ? ! o en pausas > 0,6 s)
lines, cur, t0 = [], [], None
for i, w in enumerate(out):
    if not cur:
        t0 = w["s"]
    cur.append(w["w"])
    nxt = out[i + 1] if i + 1 < len(out) else None
    if re.search(r"[.?!…]$", w["w"]) or nxt is None or nxt["s"] - w["e"] > 0.6:
        lines.append(f"[{mmss(t0)}] {' '.join(cur)}")
        cur = []
open(f"{A}/guion_final.txt", "w", encoding="utf-8").write("\n".join(lines) + "\n")


def srt_time(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


if args.srt:
    # bloques de hasta 2 líneas de max-chars, cortando en puntuación o pausas
    blocks, cur = [], []
    for i, w in enumerate(out):
        cur.append(w)
        text = " ".join(x["w"] for x in cur)
        nxt = out[i + 1] if i + 1 < len(out) else None
        end_sentence = re.search(r"[.?!…]$", w["w"])
        pause = nxt is not None and nxt["s"] - w["e"] > 0.5
        too_long = nxt is not None and len(text) + 1 + len(nxt["w"]) > 2 * args.max_chars
        if nxt is None or end_sentence or pause or too_long or cur[-1]["e"] - cur[0]["s"] > 6:
            blocks.append(cur)
            cur = []
    with open(args.srt, "w", encoding="utf-8") as f:
        for n, b in enumerate(blocks, 1):
            text = " ".join(x["w"] for x in b)
            if len(text) > args.max_chars:  # partir en dos líneas por el espacio más cercano al centro
                mid = len(text) // 2
                cut = min((m.start() for m in re.finditer(" ", text)), key=lambda p: abs(p - mid), default=None)
                if cut:
                    text = text[:cut] + "\n" + text[cut + 1:]
            end = b[-1]["e"] + 0.15
            if n < len(blocks):
                end = min(end, blocks[n][0]["s"])
            f.write(f"{n}\n{srt_time(b[0]['s'])} --> {srt_time(end)}\n{text}\n\n")

print(f"{len(out)} palabras en el montaje → {A}/palabras_finales.json, {A}/guion_final.txt"
      + (f", {args.srt}" if args.srt else ""))
