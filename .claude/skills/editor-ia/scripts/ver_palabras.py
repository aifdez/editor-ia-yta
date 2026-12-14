#!/usr/bin/env python3
"""Lista las palabras del bruto con el segundo en que empieza cada una («palabra@12.34»): son los tiempos que van en
"s" y "l" de cuts_spec.py.

Uso: ver_palabras.py --project videos/<nombre> [--desde 30] [--hasta 75] [--buscar "por lo tanto"]
  --buscar marca con » cada aparición de la frase (útil para ver todas las tomas de una misma frase).
"""
import argparse
import json
import re
import unicodedata

ap = argparse.ArgumentParser()
ap.add_argument("--project", required=True)
ap.add_argument("--desde", type=float, default=0)
ap.add_argument("--hasta", type=float, default=1e9)
ap.add_argument("--buscar", default=None)
args = ap.parse_args()

tr = json.load(open(f"{args.project}/analysis/transcript.json", encoding="utf-8"))
ws = sorted((w for s in tr["segments"] for w in s["words"]), key=lambda w: w["s"])
ws = [w for w in ws if args.desde <= w["s"] <= args.hasta]


def norm(t):
    t = unicodedata.normalize("NFD", t.lower())
    return re.sub(r"[^\w]", "", "".join(c for c in t if unicodedata.category(c) != "Mn"))


marks = set()
if args.buscar:
    q = [norm(x) for x in args.buscar.split()]
    n = [norm(w["w"]) for w in ws]
    for i in range(len(n) - len(q) + 1):
        if n[i:i + len(q)] == q:
            marks.add(i)

line, prev = "", None
for i, w in enumerate(ws):
    if prev is not None and w["s"] - prev > 1.0:
        print(line.rstrip())
        print(f"   ---- pausa {w['s'] - prev:.1f} s ----")
        line = ""
    line += f"{'»' if i in marks else ''}{w['w']}@{w['s']:.2f} "
    prev = w.get("e", w["s"])
    if len(line) > 140:
        print(line.rstrip())
        line = ""
if line:
    print(line.rstrip())
