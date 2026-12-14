#!/usr/bin/env python3
"""Paso 0 — prepara un vídeo nuevo: mira el bruto y escribe videos/<nombre>/recut.json, cuts_spec.py y BRIEF.md.

Uso (desde la carpeta del kit):
    .claude/skills/editor-ia/ed nuevo_video --nombre mi-video [--bruto raw/mi-video]
        [--master raw/mi-video/pantalla.mp4] [--ritmo normal|dinamico|natural] [--zoom-cortes] [--voz femenina|masculina]

Qué decide solo (y escribe en recut.json, con el porqué en "_notes"):
  * una sola grabación (móvil, cámara con micro) → master = cámara, sin sincronizar;
  * varias → --master es la que lleva el audio bueno (si no se da, la que tenga más volumen) y las demás son cámaras
    (luego hay que correr sync_offsets.py);
  * vertical u horizontal (contando la rotación del móvil), fps del canal y lienzo;
  * micro en un solo canal (típico de los DJI conectados al móvil) y volumen muy bajo → ganancia SOLO para el análisis;
  * HDR del iPhone → avisa de que hay que convertirlo antes (hdr_to_sdr.py).
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
ROOT = os.getcwd()
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mts"}
AUDIO_EXT = {".wav", ".m4a", ".mp3", ".aac", ".flac"}

ap = argparse.ArgumentParser()
ap.add_argument("--nombre", required=True, help="nombre corto del vídeo, sin espacios ni tildes (p. ej. clase-3-notion)")
ap.add_argument("--bruto", default=None, help="carpeta con las grabaciones (por defecto raw/<nombre>)")
ap.add_argument("--master", default=None, help="archivo que lleva el audio bueno (solo si hay varios)")
ap.add_argument("--ritmo", default="normal", choices=["dinamico", "normal", "natural"],
                help="normal = quita las pausas de más de medio segundo (por defecto, vídeo largo); dinamico = sin "
                     "pausas, cortes cada pocos segundos; natural = solo tomas falsas y silencios largos")
ap.add_argument("--zoom-cortes", action="store_true",
                help="acabado B: alterna un encuadre normal y uno un poco más cerrado en cada corte, para que los saltos "
                     "no se noten (lo hace flatten.py, sin render aparte)")
ap.add_argument("--voz", default=None, choices=["femenina", "masculina"])
ap.add_argument("--forzar", action="store_true", help="sobrescribe recut.json si ya existe")
args = ap.parse_args()

if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", args.nombre):
    sys.exit("El nombre solo puede llevar minúsculas, números y guiones (sin espacios, tildes ni eñes).")
bruto = args.bruto or f"raw/{args.nombre}"
if not os.path.isdir(bruto):
    sys.exit(f"No existe la carpeta {bruto}. Mete ahí las grabaciones del vídeo.")
proj = f"videos/{args.nombre}"
if os.path.exists(f"{proj}/recut.json") and not args.forzar:
    sys.exit(f"{proj}/recut.json ya existe. Usa --forzar para rehacerlo (se pierde lo que tenga a mano).")


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path],
                       capture_output=True, text=True)
    return json.loads(r.stdout or "{}")


def channel_levels(path, dur):
    """RMS de cada canal (dB) en un trozo del centro, y la sonoridad integrada (LUFS) del total."""
    start = max(0.0, dur / 2 - 30)
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{start:.1f}", "-t", "60", "-i", path,
                        "-map", "0:a:0", "-af", "astats=measure_overall=none:measure_perchannel=RMS_level", "-f", "null", "-"],
                       capture_output=True, text=True)
    rms = [float(x) if x not in ("-inf", "inf") else -200.0
           for x in re.findall(r"RMS level dB: (-?[\d.]+|-?inf)", r.stderr)]
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-map", "0:a:0", "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    return rms, (float(m[-1]) if m else None)


files = sorted(f for f in os.listdir(bruto) if not f.startswith(".") and os.path.splitext(f)[1].lower() in VIDEO_EXT | AUDIO_EXT)
if not files:
    sys.exit(f"No hay vídeos ni audios en {bruto}.")

info = {}
for f in files:
    p = f"{bruto}/{f}"
    j = probe(p)
    v = next((s for s in j.get("streams", []) if s.get("codec_type") == "video" and s.get("disposition", {}).get("attached_pic") != 1), None)
    a = next((s for s in j.get("streams", []) if s.get("codec_type") == "audio"), None)
    dur = float(j.get("format", {}).get("duration", 0) or 0)
    d = {"path": p, "dur": dur, "video": bool(v), "audio": bool(a)}
    if v:
        w, h = int(v.get("width", 0)), int(v.get("height", 0))
        rot = 0
        for sd in v.get("side_data_list", []) or []:
            if "rotation" in sd:
                rot = int(float(sd["rotation"]))
        if "rotate" in (v.get("tags") or {}):
            rot = int(v["tags"]["rotate"])
        if abs(rot) % 180 == 90:
            w, h = h, w
        num, den = (v.get("avg_frame_rate") or v.get("r_frame_rate") or "30/1").split("/")
        fps = float(num) / float(den or 1) if float(den or 1) else 30.0
        d.update(w=w, h=h, fps=fps, hdr=v.get("color_transfer") in ("arib-std-b67", "smpte2084"),
                 codec=v.get("codec_name"))
    if a:
        d["rms"], d["lufs"] = channel_levels(p, dur)
    info[f] = d

print(f"Bruto: {bruto}")
for f, d in info.items():
    desc = f"  {f}: {d['dur']:.0f} s"
    if d["video"]:
        desc += f", {d['w']}x{d['h']}, {d['fps']:.2f} fps{' , HDR' if d['hdr'] else ''}"
    if d["audio"]:
        desc += f", audio {d['lufs'] if d['lufs'] is not None else '?'} LUFS, canales {['%.0f dB' % x for x in d['rms']]}"
    else:
        desc += ", SIN audio"
    print(desc)

# --- quién lleva el audio bueno ---
with_audio = [f for f in files if info[f]["audio"]]
if not with_audio:
    sys.exit("Ningún archivo tiene audio: hace falta al menos uno con la voz.")
if args.master:
    mname = os.path.basename(args.master)
    if mname not in info:
        sys.exit(f"--master {args.master} no está en {bruto}")
elif len(files) == 1:
    mname = files[0]
else:
    audio_only = [f for f in with_audio if not info[f]["video"]]
    if audio_only:
        # audio grabado aparte (grabadora, micro de solapa, audio del móvil): ese es el bueno, aunque la cámara suene
        # más fuerte; si hay varios, el de más volumen
        mname = max(audio_only, key=lambda f: info[f]["lufs"] if info[f]["lufs"] is not None else -99)
        print(f"\nAudio grabado aparte: uso {mname} como audio bueno y sincronizo la cámara con él."
              + (f" (Hay {len(audio_only)} audios; si el bueno es otro, repite con --master.)" if len(audio_only) > 1 else ""))
    else:
        mname = max(with_audio, key=lambda f: info[f]["lufs"] if info[f]["lufs"] is not None else -99)
        print(f"\nVarios archivos y no se dijo cuál lleva el audio bueno: uso {mname} (el de más volumen). "
              f"Si no es ese, repite con --master.")
M = info[mname]
cams = [f for f in files if info[f]["video"] and f != mname]
single = not cams
if single and not M["video"]:
    sys.exit("Solo hay un audio y ningún vídeo.")

mudas = [c for c in cams if not info[c]["audio"]]
if mudas:
    print(f"\n⚠️  {', '.join(mudas)} no tiene sonido: no se puede sincronizar sola con el audio (se sincroniza comparando el "
          f"sonido de la cámara con el del audio bueno). Pregunta si la cámara grabó sonido en otro archivo; si no, habrá "
          f"que poner a mano en recut.json el desfase \"a\" de esa cámara (segundos de audio antes de que empiece) "
          f"y comprobarlo mirando los labios en una captura.")
ref = M if M["video"] else info[cams[0]]
vertical = ref["h"] > ref["w"]
canvas = [1080, 1920] if vertical else [1920, 1080]
f0 = ref["fps"]
if abs(f0 - 23.976) < .05:
    fps = [24000, 1001]
elif abs(f0 - 24) < .05:
    fps = [24, 1]
elif abs(f0 - 25) < .1 or abs(f0 - 50) < .2:
    fps = [25, 1]
elif abs(f0 - 29.97) < .015 or abs(f0 - 59.94) < .025:
    fps = [30000, 1001]
else:
    fps = [30, 1]

notes = {}
cfg = {"master": M["path"]}
if single:
    cfg["cameras"] = [{"file": M["path"], "a": 0, "b": 0, "dur": round(M["dur"], 6)}]
    cfg["screen"] = False
    notes["fuente"] = "grabación única: el master es la propia cámara (a=0, b=0), no hace falta sincronizar"
else:
    cfg["cameras"] = [{"file": info[c]["path"]} for c in cams]
    if not M["video"]:
        cfg["screen"] = False
    notes["fuente"] = (f"audio bueno en {mname}" + (" (grabado aparte)" if not M["video"] else "")
                       + f"; cámaras: {', '.join(cams)} → falta sync_offsets")
    if len(cams) >= 2 and all(info[c]["video"] for c in cams) and M["video"] is False:
        notes["dos_camaras"] = ("varias cámaras: para alternar plano en cada corte, en recut.json pon \"angle\" a cada "
                                "cámara (\"A\", \"B\") y \"angle_cycle\": [\"A\", \"B\"]")
cfg.update(fps=fps, canvas=canvas, language="es")
notes["formato"] = f"{'vertical' if vertical else 'horizontal'} {canvas[0]}x{canvas[1]} a {fps[0] / fps[1]:.3f} fps (origen {f0:.2f} fps)"

if M["audio"] and M["rms"]:
    rms = M["rms"]
    if len(rms) >= 2 and max(rms) - min(rms) > 40:
        lado = "izquierdo" if rms[0] > rms[1] else "derecho"
        notes["voz_un_canal"] = f"la voz solo va por el canal {lado} ({rms[0]:.0f} / {rms[1]:.0f} dB): finalizar.py la pone en los dos"
    if M["lufs"] is not None and M["lufs"] < -28:
        gain = int(round(-18 - M["lufs"]))
        cfg["analysis_gain_db"] = gain
        notes["analysis_gain_db"] = f"voz muy baja ({M['lufs']:.0f} LUFS): +{gain} dB SOLO para analizar; el volumen final lo ajusta finalizar.py"

cfg["tight_tail"] = {"silence_db": -50, "gap": 0.03, "keep": 0.03, "search": 0.35}
notes["tight_tail"] = "corta 30 ms después del primer silencio real tras la última palabra: que no se vea mirar al guion"
if args.ritmo == "dinamico":
    cfg["tighten"] = {"min_pause": 0.3, "keep_tail": 0.07, "keep_head": 0.05, "drop_wordless": True,
                      "breath_as_pause": True, "breath_min_pause": 0.9}
    cfg["pad_end"], cfg["pad_start"] = 0.1, 0.06
    notes["ritmo"] = "dinámico: quita las pausas de más de 0,3 s (jump cut); vigila en la auditoría colas de palabra cortadas"
elif args.ritmo == "normal":
    cfg["tighten"] = {"min_pause": 0.5, "keep_tail": 0.13, "keep_head": 0.08, "drop_wordless": True,
                      "breath_as_pause": True, "breath_min_pause": 0.9}
    notes["ritmo"] = "normal: quita las pausas de más de 0,5 s"
else:
    notes["ritmo"] = "natural: solo se quitan tomas falsas y silencios largos entre frases"
if args.zoom_cortes:
    big = max(ref["w"], ref["h"]) >= 2 * max(canvas)  # 4K → 1080p: zoom más marcado sin perder nitidez
    cfg["punch"] = {"zooms": [1.0, 1.15 if big else 1.1], "cx": 0.5, "cy": 0.42}
    notes["zoom_cortes"] = (f"zoom alterno en los cortes ({cfg['punch']['zooms'][1]}×): disimula los saltos; con origen "
                            f"{ref['w']}x{ref['h']} {'sin perder nitidez' if big else 'pierde un poco de nitidez en el plano cerrado'}")
if args.voz == "femenina":
    cfg["voice"] = "voz femenina"
cfg["_notes"] = notes

os.makedirs(f"{proj}/analysis", exist_ok=True)
json.dump(cfg, open(f"{proj}/recut.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
if not os.path.exists(f"{proj}/cuts_spec.py"):
    shutil.copy(f"{SKILL}/cuts_spec.template.py", f"{proj}/cuts_spec.py")
if not os.path.exists(f"{proj}/BRIEF.md"):
    open(f"{proj}/BRIEF.md", "w", encoding="utf-8").write(
        f"# BRIEF — {args.nombre}\n\n## Encargo\n\n- **Bruto**: {bruto}/ ({', '.join(files)})\n"
        f"- **Qué es**: <tema del vídeo y dónde se publica>\n- **Duración objetivo**: <…>\n"
        f"- **Acabado**: <solo corte limpio | subtítulos | subtítulos + zooms + rótulos>\n"
        f"- **Destacar / quitar**: <…>\n\n## Bitácora de decisiones\n\n"
        f"> Cada decisión con su porqué: frases quitadas, ajustes de cortes, rondas de auditoría, cambios pedidos.\n\n"
        f"### v1\n\n- Configuración automática: {json.dumps(notes, ensure_ascii=False)}\n")

print(f"\nListo: {proj}/recut.json")
for k, v in notes.items():
    print(f"  · {k}: {v}")
if any(d.get("hdr") for d in info.values() if d["video"]):
    hdr = [f for f, d in info.items() if d.get("hdr")]
    print(f"\n⚠️  {', '.join(hdr)} es HDR (iPhone): sin convertir se verá lavado. Antes de seguir:\n"
          f"   .claude/skills/editor-ia/ed hdr_to_sdr {bruto}/<archivo> {proj}/.source/<archivo>_sdr.mp4\n"
          f"   y pon esa ruta como cámara en recut.json (el master sigue siendo el bruto, por su audio);\n"
          f"   luego sync_offsets.py comprueba que encajan (a≈0, b=0).")
if not single:
    print(f"\nSiguiente: .claude/skills/editor-ia/ed sync_offsets --project {proj}")
else:
    print(f"\nSiguiente: .claude/skills/editor-ia/ed transcribe_gemini --project {proj}")
