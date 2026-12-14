#!/usr/bin/env python3
"""Versión con gráficos — escribe la composición base de HyperFrames: cámara + subtítulos + zooms suaves.

Crea videos/<nombre>/graficos/index.html sobre el montaje ya auditado (assets/cam.mp4), con:
  * subtítulos quemados (por defecto solo en vertical; en vídeo largo van como .srt) por grupos cortos de palabras, sincronizados a la voz (palabras_finales.json);
    las palabras clave (--claves y las cifras) van en el color de acento;
  * zooms lentos en tramos alternos (entran poco a poco y vuelven a su sitio EN el corte, nunca a mitad de frase):
    disimulan los saltos de los cortes sin marear;
  * la paleta, la fuente y la posición salen de mi-estilo/estilo.json (si no existe, valores por defecto).
Sobre esta base Claude añade lo que pida el vídeo (títulos, listas, cifras…) con la skill /hyperframes.
Rehazlo tras CADA cambio de cortes: los tiempos cambian. Lo que añadas a mano ponlo en graficos/extra.html y extra.js
(se incluyen solos y no se pisan al regenerar).

Uso: graficos_base.py --project videos/<nombre> [--claves "YouTube,metodología"] [--sin-subtitulos] [--sin-zooms]
Después: npx hyperframes lint videos/<nombre>/graficos  y  finalizar.py --project videos/<nombre> --graficos
"""
import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from common import load_config  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--project", required=True)
ap.add_argument("--claves", default="", help="palabras a resaltar, separadas por comas")
ap.add_argument("--sin-subtitulos", action="store_true")
ap.add_argument("--con-subtitulos", action="store_true", help="quema subtítulos aunque estilo.json diga que no")
ap.add_argument("--sin-zooms", action="store_true")
args = ap.parse_args()

cfg = load_config(args.project)
P, A, ASSETS = cfg["_project"], cfg["_analysis"], cfg["_assets"]
W, H = cfg.get("canvas", [1920, 1080])
VERT = H > W
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(P)))

DEF = {"color_acento": "#FFD23F", "color_texto": "#FFFFFF", "fuente": "Montserrat",
       "subtitulos": {"activar": VERT, "mayusculas": False, "posicion": 0.74 if VERT else 0.86,
                      "tamano": 72 if VERT else 56, "palabras_max": 3 if VERT else 6},
       "zooms": {"activar": True, "escala": 1.08, "centro_y": 0.36 if VERT else 0.42}}
est = json.loads(json.dumps(DEF))
ep = f"{ROOT}/mi-estilo/estilo.json"
if os.path.exists(ep):
    user = json.load(open(ep, encoding="utf-8"))
    for k, v in user.items():
        if isinstance(v, dict) and isinstance(est.get(k), dict):
            est[k].update(v)
        elif not k.startswith("_"):
            est[k] = v
S, Z = est["subtitulos"], est["zooms"]
if args.sin_subtitulos:
    S["activar"] = False
if args.sin_zooms or cfg.get("punch"):
    Z["activar"] = False  # con zoom en los cortes (recut.json "punch") el encuadre ya cambia en cada corte
if args.con_subtitulos:
    S["activar"] = True

subprocess.run([sys.executable, f"{HERE}/palabras_finales.py", "--project", args.project], check=True)
words = json.load(open(f"{A}/palabras_finales.json", encoding="utf-8"))
cuts = json.load(open(f"{A}/final_cuts_quantized.json", encoding="utf-8"))
T = round(sum(sg["dur"] for sg in cuts), 3)
cam = "cam.mp4" if os.path.exists(f"{ASSETS}/cam.mp4") else None
if not cam:
    sys.exit("No hay assets/cam.mp4: corre antes flatten.py.")

G = f"{P}/graficos"
os.makedirs(f"{G}/media", exist_ok=True)
# el montaje entra en la carpeta de la composición (HyperFrames solo empaqueta lo que hay dentro): enlace duro, sin
# copiar gigas; se rehace en cada ejecución porque flatten.py escribe un cam.mp4 nuevo tras cada cambio de cortes
dst = f"{G}/media/cam.mp4"
if os.path.lexists(dst):
    os.remove(dst)
try:
    os.link(f"{ASSETS}/cam.mp4", dst)
except OSError:
    shutil.copy(f"{ASSETS}/cam.mp4", dst)
shutil.copy(f"{SKILL}/assets/gsap-3.14.2.min.js", f"{G}/gsap.min.js")
os.makedirs(f"{G}/fonts", exist_ok=True)
shutil.copy(f"{SKILL}/assets/fonts/Montserrat-VF.ttf", f"{G}/fonts/Montserrat-VF.ttf")
for extra, default in (("extra.html", "<!-- elementos propios del vídeo (clips de HyperFrames) -->\n"),
                       ("extra.js", "// animaciones propias del vídeo: usa `tl` (la línea de tiempo principal)\n"),
                       ("extra.css", "/* estilos propios del vídeo */\n")):
    if not os.path.exists(f"{G}/{extra}"):
        open(f"{G}/{extra}", "w", encoding="utf-8").write(default)

E = html.escape


def norm(w):
    w = unicodedata.normalize("NFD", w.lower())
    return re.sub(r"[^\w%]", "", "".join(c for c in w if unicodedata.category(c) != "Mn"))


CLAVES = {norm(k) for k in args.claves.split(",") if k.strip()}
NUMS = {"cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez", "cien", "mil",
        "millon", "millones", "veinte", "treinta", "cuarenta", "cincuenta", "doble", "triple", "mitad"}


def is_key(w):
    n = norm(w)
    return bool(re.search(r"\d", n)) or n in NUMS or n in CLAVES or any(len(k) > 4 and n.startswith(k) for k in CLAVES)


MAXW = int(S["palabras_max"])
MAXC = 18 if VERT else 34


def chunks(ws):
    out, cur = [], []
    for w in ws:
        if cur:
            prev = cur[-1]
            chars = sum(len(x["w"]) + 1 for x in cur) + len(w["w"])
            if len(cur) >= MAXW or chars > MAXC or w["s"] - prev["e"] > 0.35 or re.search(r"[.,:;?!…]$", prev["w"]):
                out.append(cur)
                cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    return out


def cap_html(ch):
    parts = []
    for x in ch:
        t = re.sub(r"[.,:;…]+$", "", x["w"]).replace("¿", "").replace("?", "").replace("¡", "").replace("!", "")
        if S.get("mayusculas"):
            t = t.upper()
        parts.append(f'<span{" class=\"k\"" if is_key(x["w"]) else ""}>{E(t)}</span>')
    return " ".join(parts)


clips, js = [], []
if S["activar"]:
    chs = chunks(words)
    for i, ch in enumerate(chs):
        t0 = ch[0]["s"]
        nxt = chs[i + 1][0]["s"] if i + 1 < len(chs) else T
        t1 = min(nxt, ch[-1]["e"] + 0.45, T)
        if t1 - t0 < 0.12:
            continue
        cid = f"cap{i}"
        clips.append(f'<div id="{cid}" class="clip cap" data-start="{t0:.3f}" data-duration="{t1 - t0:.3f}" '
                     f'data-track-index="3">{cap_html(ch)}</div>')
        js.append(f'tl.fromTo("#{cid}",{{opacity:0,scale:.9}},{{opacity:1,scale:1,duration:.14,ease:"soft"}},{t0:.3f});')

if Z["activar"]:
    # cada tramo de cámara empieza encuadrado normal; en tramos alternos de ≥ 2 s, zoom lento (≈ 3 s, con ease in y out)
    # que queda asentado antes del corte; en el fotograma del corte vuelve a 1 (el salto lo disimula el propio corte).
    k = 0
    for sg in cuts:
        fs, d = sg["fs"], sg["dur"]
        js.append(f'tl.set("#camz",{{scale:1}},{fs:.3f});')
        if d >= 2.0:
            if k % 2 == 1:
                zd = min(3.0, d - 0.3)
                js.append(f'tl.to("#camz",{{scale:{Z["escala"]},duration:{zd:.2f},ease:"cam"}},{fs + 0.05:.3f});')
            k += 1

FONT = est["fuente"]
font_face = ('@font-face{font-family:"Montserrat";src:url("fonts/Montserrat-VF.ttf") format("truetype");font-weight:100 900}'
             if FONT == "Montserrat" else "")
top = int(H * float(S["posicion"]))
CSS = f"""{font_face}
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:{W}px;height:{H}px;overflow:hidden;background:#000}}
#root{{position:relative;width:{W}px;height:{H}px;overflow:hidden;font-family:"{FONT}",sans-serif;color:{est["color_texto"]};background:#000}}
.clip{{position:absolute;inset:0;pointer-events:none}}
#camz{{position:absolute;inset:0;transform-origin:50% {float(Z["centro_y"]) * 100:.0f}%;will-change:transform}}
#camz video{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}}
.cap{{z-index:50;inset:auto;left:{int(W * .06)}px;right:{int(W * .06)}px;top:{top - int(S["tamano"])}px;text-align:center;
  font-weight:800;font-size:{int(S["tamano"])}px;line-height:1.1;letter-spacing:-.01em;
  text-shadow:0 4px 22px rgba(0,0,0,.75),0 2px 4px rgba(0,0,0,.65);transform-origin:50% 60%}}
.cap .k{{color:{est["color_acento"]}}}
"""
EASES = ("(function(){function cbz(x1,y1,x2,y2){const cx=3*x1,bx=3*(x2-x1)-cx,ax=1-cx-bx,cy=3*y1,by=3*(y2-y1)-cy,ay=1-cy-by;"
         "const X=t=>((ax*t+bx)*t+cx)*t,Y=t=>((ay*t+by)*t+cy)*t;return p=>{if(p<=0)return 0;if(p>=1)return 1;let lo=0,hi=1,t=p;"
         "for(let i=0;i<40;i++){const v=X(t);if(Math.abs(v-p)<1e-6)break;if(v<p)lo=t;else hi=t;t=(lo+hi)/2;}return Y(t);};}"
         "gsap.registerEase('glide',cbz(0.33,0,0.3,1));gsap.registerEase('cam',cbz(0.42,0,0.58,1));"
         "gsap.registerEase('exit',cbz(0.42,0,0.58,1));gsap.registerEase('soft',cbz(0.42,0,0.3,1));})();")
extra_html = open(f"{G}/extra.html", encoding="utf-8").read()
extra_js = open(f"{G}/extra.js", encoding="utf-8").read()
extra_css = open(f"{G}/extra.css", encoding="utf-8").read()
fn, fd = cfg.get("fps", [30000, 1001])
doc = f"""<!doctype html>
<html lang="es"><head><meta charset="UTF-8"/><meta name="viewport" content="width={W}, height={H}"/>
<title>{E(os.path.basename(os.path.normpath(P)))}</title>
<script src="gsap.min.js"></script>
<style>{CSS}
{extra_css}</style></head>
<body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{T:.3f}" data-width="{W}" data-height="{H}" data-fps="{fn}/{fd}">
  <div id="camz"><video id="cam" class="clip" src="media/cam.mp4" data-start="0" data-duration="{T:.3f}" data-media-start="0" data-track-index="0" muted playsinline></video></div>
  {chr(10).join(clips)}
  {extra_html}
</div>
<script>
{EASES}
const tl = gsap.timeline({{ paused: true, defaults: {{ ease: "glide" }} }});
{chr(10).join(js)}
{extra_js}
window.__timelines = window.__timelines || {{}};
window.__timelines["main"] = tl;
</script>
</body></html>
"""
open(f"{G}/index.html", "w", encoding="utf-8").write(doc)
print(f"{G}/index.html: {T:.2f} s, {len(clips)} subtítulos, zooms {'sí' if Z['activar'] else 'no'} "
      f"({'vertical' if VERT else 'horizontal'} {W}x{H}, acento {est['color_acento']})")
