#!/usr/bin/env python3
"""Último paso — monta el MP4 que se sube a YouTube, con la voz lista para publicar.

Toma el vídeo del montaje y el audio cortado y:
  * pone la voz en los dos canales si el micro grabó por uno solo (típico del DJI al móvil);
  * la deja a -14 LUFS / -1,5 dBTP (lo que usa YouTube), en dos pasadas de loudnorm;
  * si se da --musica, la mete por debajo de la voz (bajando sola cuando se habla) y la funde al final;
  * si hay tramos con pantalla (layout "pip") y no se da --video, compone pantalla completa + la cámara en una esquina;
  * escribe al lado el .srt con los subtítulos (para subir a YouTube) y el guion final.

Uso:
  finalizar.py --project videos/<nombre>                          # corte limpio (cam.mp4 + audio)
  finalizar.py --project videos/<nombre> --video videos/<nombre>/renders/graficos.mp4   # con el render de HyperFrames
  opciones: --musica entregas/musica.mp3 [--musica-db -24] · --salida entregas/<nombre>_v2.mp4 · --sin-normalizar
            --pip-esquina abajo-derecha|abajo-izquierda|arriba-derecha|arriba-izquierda · --pip-centro-y 0.45
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import load_config  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--project", required=True)
ap.add_argument("--video", default=None, help="vídeo ya compuesto (render de HyperFrames, sin audio o con él: se ignora)")
ap.add_argument("--musica", default=None)
ap.add_argument("--musica-db", type=float, default=-24.0, help="volumen de la música con la voz callada (dB)")
ap.add_argument("--salida", default=None)
ap.add_argument("--sin-normalizar", action="store_true")
ap.add_argument("--lufs", type=float, default=-14.0)
ap.add_argument("--pip-esquina", default="abajo-derecha")
ap.add_argument("--pip-centro-y", type=float, default=0.5, help="altura de la cara en la cámara (0 arriba, 1 abajo) para encuadrar la esquina")
ap.add_argument("--graficos", action="store_true", help="renderiza graficos/index.html con HyperFrames y lo usa como vídeo")
args = ap.parse_args()

cfg = load_config(args.project)
P, A, ASSETS = cfg["_project"], cfg["_analysis"], cfg["_assets"]
name = os.path.basename(os.path.normpath(args.project))
root = os.path.dirname(os.path.dirname(os.path.abspath(P)))
W, H = cfg.get("canvas", [1920, 1080])
fn, fd = cfg.get("fps", [30000, 1001])

audio = f"{ASSETS}/final_audio.m4a"
if not os.path.exists(audio):
    sys.exit("Falta assets/final_audio.m4a: corre antes flatten.py.")

# versión de HyperFrames probada con este kit; se usa si la última publicada en npm falla al instalarse
HF_FIJA = os.environ.get("HF_VERSION_FIJA", "0.10.7")

if args.graficos:
    G = f"{P}/graficos"
    if not os.path.exists(f"{G}/index.html"):
        sys.exit("No hay graficos/index.html: corre antes graficos_base.py.")
    os.makedirs(f"{G}/renders", exist_ok=True)
    vid = f"{G}/renders/graficos.mp4"
    env = dict(os.environ, FFMPEG_ENCODE_TIMEOUT_MS="7200000", FFMPEG_PROCESS_TIMEOUT_MS="7200000")
    ok = False
    for ver in ("latest", HF_FIJA):
        print(f"renderizando los gráficos con HyperFrames ({ver})… (en un Mac, ~1-3 min por minuto de vídeo)")
        r = subprocess.run([shutil.which("npx") or "npx", "--yes", f"hyperframes@{ver}", "render", ".", "--quality", "high", "--fps", f"{fn}/{fd}",
                            "-o", "renders/graficos.mp4"], cwd=G, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        open(f"{G}/renders/render.log", "w", encoding="utf-8").write(r.stdout + r.stderr)
        if r.returncode == 0 and os.path.exists(vid):
            ok = True
            break
        if not re.search(r"Not found|404|ETARGET|ERR_PNPM|npm ERR|EINTEGRITY", r.stdout + r.stderr):
            break
        print(f"  la versión {ver} de npm no se instala; pruebo con {HF_FIJA}")
    if not ok:
        sys.exit(f"El render de HyperFrames falló. Mira {G}/renders/render.log")
    args.video = vid


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"ffmpeg falló:\n{' '.join(cmd)}\n{r.stderr[-1500:]}")
    return r


def dur(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


def has_encoder(name):
    return name in subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout


T = dur(audio)

# --- salida con versión nueva (nunca pisa una entrega anterior) ---
os.makedirs(f"{root}/entregas", exist_ok=True)
if args.salida:
    out = args.salida
else:
    n = 1
    while os.path.exists(f"{root}/entregas/{name}_v{n}.mp4"):
        n += 1
    out = f"{root}/entregas/{name}_v{n}.mp4"
base = os.path.splitext(out)[0]

# --- voz: ¿un solo canal? ---
r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", audio, "-af",
                    "astats=measure_overall=none:measure_perchannel=RMS_level", "-f", "null", "-"],
                   capture_output=True, text=True)
rms = [float(x) if "inf" not in x else -200.0 for x in re.findall(r"RMS level dB: (-?[\d.]+|-?inf)", r.stderr)]
chain = []
if len(rms) >= 2 and max(rms) - min(rms) > 40:
    c = 0 if rms[0] > rms[1] else 1
    chain.append(f"pan=stereo|c0=c{c}|c1=c{c}")
    print(f"voz en un solo canal ({rms[0]:.0f} / {rms[1]:.0f} dB) → copiada a los dos")

# --- voz: sonoridad en dos pasadas ---
if not args.sin_normalizar:
    pre = ",".join(chain + [f"loudnorm=I={args.lufs}:TP=-1.5:LRA=11:print_format=json"])
    r = run(["ffmpeg", "-hide_banner", "-nostats", "-i", audio, "-af", pre, "-f", "null", "-"])
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    chain.append(f"loudnorm=I={args.lufs}:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
                 f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    print(f"voz de {float(m['input_i']):.1f} LUFS → {args.lufs:.0f} LUFS")
voice_f = ",".join(chain + ["aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo"])

# --- vídeo ---
inputs, vf, vmap = [], [], None
pip = []
if args.video:
    inputs += ["-i", args.video]
    vmap = "0:v:0"
    copy_video = True
else:
    cam = f"{ASSETS}/cam.mp4"
    if not os.path.exists(cam):
        views = sorted(glob.glob(f"{ASSETS}/cam_*.mp4"))
        if not views:
            sys.exit("No hay assets/cam.mp4: corre antes flatten.py.")
        cam = views[0]
    inputs += ["-i", cam]
    qcuts = json.load(open(f"{A}/final_cuts_quantized.json", encoding="utf-8"))
    pip = [(sg["fs"], sg["fs"] + sg["dur"]) for sg in qcuts if sg.get("layout") == "pip"]
    screen = f"{ASSETS}/screen.mp4"
    if pip and os.path.exists(screen):
        inputs += ["-i", screen]
        en = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in pip)
        size = int(min(W, H) * 0.30)
        m = 40
        pos = {"abajo-derecha": (f"W-w-{m}", f"H-h-{m}"), "abajo-izquierda": (str(m), f"H-h-{m}"),
               "arriba-derecha": (f"W-w-{m}", str(m)), "arriba-izquierda": (str(m), str(m))}[args.pip_esquina]
        vf = [f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,split[cam][cam2]",
              f"[1:v]scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1[scr]",
              f"[cam2]crop='min(iw,ih)':'min(iw,ih)':(iw-min(iw\\,ih))/2:'max(0,min(ih-min(iw,ih),ih*{args.pip_centro_y}-min(iw,ih)/2))',"
              f"scale={size}:{size}[pipc]",
              f"[cam][scr]overlay=0:0:enable='{en}'[b1]",
              f"[b1][pipc]overlay={pos[0]}:{pos[1]}:enable='{en}'[v]"]
        vmap = "[v]"
        copy_video = False
        print(f"{len(pip)} tramos con pantalla + cámara en la esquina")
    else:
        vmap = "0:v:0"
        copy_video = True

ai = len(inputs) // 2
inputs += ["-i", audio]
afilt = [f"[{ai}:a]{voice_f}[voz]"]
amap = "[voz]"
if args.musica:
    mi = ai + 1
    inputs += ["-stream_loop", "-1", "-i", args.musica]
    fade = max(0.0, T - 3)
    afilt += [f"[{mi}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{T:.3f},volume={args.musica_db}dB,"
              f"afade=t=in:d=1.5,afade=t=out:st={fade:.3f}:d=3[mus]",
              "[voz]asplit[voz1][vozsc]",
              "[mus][vozsc]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=400[musd]",
              "[voz1][musd]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.84[mix]"]
    amap = "[mix]"
    print(f"música: {os.path.basename(args.musica)} a {args.musica_db:.0f} dB, baja sola cuando hablas")

if copy_video:
    vcodec = ["-c:v", "copy"]
elif has_encoder("h264_videotoolbox"):
    vcodec = ["-c:v", "h264_videotoolbox", "-b:v", "12M", "-profile:v", "high", "-pix_fmt", "yuv420p"]
else:
    vcodec = ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p"]

cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"] + inputs + \
      ["-filter_complex", ";".join(vf + afilt), "-map", vmap, "-map", amap] + vcodec + \
      ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", f"{T:.3f}", "-movflags", "+faststart", base + ".tmp.mp4"]
print("montando el MP4…")
try:
    run(cmd)
except SystemExit:
    if os.path.exists(base + ".tmp.mp4"):
        os.remove(base + ".tmp.mp4")
    raise
os.replace(base + ".tmp.mp4", out)

# --- subtítulos y guion ---
srt = base + ".srt"
subprocess.run([sys.executable, f"{HERE}/palabras_finales.py", "--project", args.project, "--srt", srt])

# --- comprobación ---
r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", out, "-map", "0:a:0", "-af", "ebur128", "-f", "null", "-"],
                   capture_output=True, text=True)
li = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
vd, ad = dur(out), T
print(f"\n✅ {out}")
print(f"   duración {vd:.2f} s (audio del montaje {ad:.2f} s) · sonoridad {li[-1] if li else '?'} LUFS")
print(f"   subtítulos: {srt}")
if abs(vd - ad) > 0.1:
    print("⚠️  la duración del vídeo no cuadra con la del audio: revisa el render antes de publicar")
