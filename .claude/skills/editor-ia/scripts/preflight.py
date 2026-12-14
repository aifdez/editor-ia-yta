#!/usr/bin/env python3
"""Paso -1 — comprueba que este ordenador puede editar ANTES de tocar ningún vídeo (Mac y Windows).

Desde la carpeta del kit:
    .claude/skills/editor-ia/ed preflight [--fix]

Dice OK / FALTA por cada cosa y cómo arreglarla. --fix instala lo que puede sin contraseña:
  * en los dos: uv y el entorno de Python con WhisperX;
  * en Windows además ffmpeg con winget (Windows enseña una ventana de permiso: hay que pulsar «Sí»);
  * con --con-graficos, también Node y las skills de HyperFrames (solo hacen falta para el acabado C)
    y activa el modo UTF-8 de Python para el usuario (los textos llevan tildes y eñes).
En Mac, ffmpeg y Node van con Homebrew, que pide la contraseña: el informe da el comando para la Terminal.
Termina con «LISTO PARA EDITAR» (código 0) o con lo que falta (código 1).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import urllib.request

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

WIN = os.name == "nt"
MAC = sys.platform == "darwin"
HOME = os.path.expanduser("~")
VENV = os.path.join(HOME, ".venvs", "recut")
VENV_PY = os.path.join(VENV, "Scripts", "python.exe") if WIN else os.path.join(VENV, "bin", "python")
EXE = ".exe" if WIN else ""
UV_CANDIDATES = [shutil.which("uv"), os.path.join(HOME, ".local", "bin", "uv" + EXE),
                 os.path.join(HOME, ".cargo", "bin", "uv" + EXE), "/opt/homebrew/bin/uv"]


def find_uv():
    return next((u for u in UV_CANDIDATES if u and os.path.exists(u)), None)


UV = find_uv()
ap = argparse.ArgumentParser()
ap.add_argument("--fix", action="store_true", help="instala lo que falte (lo que se pueda sin contraseña)")
ap.add_argument("--con-graficos", action="store_true",
                help="también lo del acabado C (Node y HyperFrames); sin esto se comprueba pero no se exige")
args = ap.parse_args()
results = []


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


def optional(name, ok, detail):
    """Solo hace falta para el acabado C: se informa, pero no bloquea ni se instala."""
    print(f"  [{'OK   ' if ok else '  -  '}] {name:24s} {detail if ok else 'no instalado (solo para el acabado C, con gráficos)'}")


def check(name, ok, detail, fix_hint=""):
    results.append((name, ok, detail, fix_hint))
    print(f"  [{'OK   ' if ok else 'FALTA'}] {name:24s} {detail}")
    if not ok and fix_hint:
        print(f"          cómo: {fix_hint}")
    return ok


def winget(pkg):
    print(f"  ... instalando {pkg} con winget (si Windows pregunta, pulsa «Sí»)")
    return run(["winget", "install", "--id", pkg, "-e", "--silent",
                "--accept-source-agreements", "--accept-package-agreements"])


def refresh_path_windows():
    """winget deja los programas en el PATH del usuario, pero este proceso no lo ve hasta reiniciar: lo releemos."""
    if not WIN:
        return
    try:
        import winreg
        parts = []
        for root, key in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                          (winreg.HKEY_CURRENT_USER, "Environment")):
            with winreg.OpenKey(root, key) as k:
                parts.append(os.path.expandvars(winreg.QueryValueEx(k, "Path")[0]))
        links = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links")
        os.environ["PATH"] = os.pathsep.join(parts + [links, os.environ.get("PATH", "")])
    except Exception:
        pass


print("Editor IA — comprobación del ordenador\n")
if not (WIN or MAC):
    print("  (aviso) Probado en Mac y Windows. En Linux funciona igual (apt install ffmpeg nodejs).\n")

# --- ffmpeg / ffprobe ---
ff = shutil.which("ffmpeg") and shutil.which("ffprobe")
if not ff and args.fix and WIN:
    winget("Gyan.FFmpeg")
    refresh_path_windows()
    ff = shutil.which("ffmpeg") and shutil.which("ffprobe")
check("ffmpeg + ffprobe", bool(ff), shutil.which("ffmpeg") or "no está instalado",
      "Windows: winget install Gyan.FFmpeg · Mac (en la Terminal): brew install ffmpeg")
if ff:
    enc = run(["ffmpeg", "-hide_banner", "-encoders"]).stdout
    hw = "h264_videotoolbox" in enc
    check("codificador h264", "libx264" in enc or hw,
          "VideoToolbox (por hardware, rápido)" if hw else "libx264",
          "reinstala ffmpeg (Mac: brew reinstall ffmpeg · Windows: winget install Gyan.FFmpeg)")

# --- Node.js (HyperFrames corre con npx) ---
def node_version():
    node = shutil.which("node")
    if not node:
        return None, False
    v = run([node, "--version"]).stdout.strip()
    try:
        return v, int(v.lstrip("v").split(".")[0]) >= 22
    except ValueError:
        return v, False


v, node_ok = node_version()
if not node_ok and args.fix and WIN and args.con_graficos:
    winget("OpenJS.NodeJS.LTS")
    refresh_path_windows()
    v, node_ok = node_version()
if args.con_graficos:
    check("Node.js 22 o más", node_ok, v or "no está instalado",
          "Windows: winget install OpenJS.NodeJS.LTS · Mac (en la Terminal): brew install node")
else:
    optional("Node.js 22 o más", node_ok, v)
NPX = shutil.which("npx")

# --- uv (instala Python y el entorno) ---
if not UV and args.fix:
    print("  ... instalando uv")
    if WIN:
        run(["powershell", "-NoProfile", "-ExecutionPolicy", "ByPass", "-c",
             "irm https://astral.sh/uv/install.ps1 | iex"])
    else:
        run(["sh", "-c", "curl -LsSf https://astral.sh/uv/install.sh | sh"])
    UV = find_uv()
check("uv", bool(UV), UV or "no está",
      "Windows: powershell -c \"irm https://astral.sh/uv/install.ps1 | iex\" · Mac: curl -LsSf https://astral.sh/uv/install.sh | sh")


# --- entorno de Python (3.12 + whisperx/faster-whisper/numpy/scipy/certifi) ---
def venv_ok():
    if not os.path.exists(VENV_PY):
        return False, "no existe ~/.venvs/recut"
    r = run([VENV_PY, "-c", "import whisperx, faster_whisper, numpy, scipy, certifi; print('ok')"])
    if r.returncode == 0:
        return True, VENV_PY
    return False, (r.stderr.strip().splitlines() or ["fallo al importar"])[-1]


ok, detail = venv_ok()
if not ok and args.fix and UV:
    print("  ... creando el entorno de Python e instalando WhisperX (5-15 min, descarga ~2 GB)")
    run([UV, "venv", "--python", "3.12", VENV])
    r = run([UV, "pip", "install", "--python", VENV_PY, "whisperx", "numpy", "scipy", "faster-whisper", "certifi"])
    if r.returncode != 0:
        print(r.stderr[-800:])
    ok, detail = venv_ok()
check("entorno de Python", ok, detail,
      f"{UV or 'uv'} venv --python 3.12 {VENV} && {UV or 'uv'} pip install --python {VENV_PY} "
      f"whisperx numpy scipy faster-whisper certifi")

# --- Windows: modo UTF-8 de Python para el usuario (tildes, eñes y símbolos en los textos) ---
if WIN:
    utf8 = os.environ.get("PYTHONUTF8") == "1"
    if not utf8 and args.fix:
        run(["setx", "PYTHONUTF8", "1"])
        utf8 = True
    check("Python en UTF-8", utf8, "activado" if utf8 else "sin activar", "setx PYTHONUTF8 1  (y reinicia Claude)")

# --- skills de HyperFrames (las instala su CLI en ~/.claude/skills) ---
hf_skill = os.path.join(HOME, ".claude", "skills", "hyperframes")
ok = os.path.isdir(hf_skill)
if not ok and args.fix and NPX and args.con_graficos:
    print("  ... instalando las skills de HyperFrames")
    run([NPX, "--yes", "hyperframes@latest", "skills"])
    ok = os.path.isdir(hf_skill)
(check if args.con_graficos else lambda n, o, d, h="": optional(n, o, d))("skills de HyperFrames", ok, "instaladas" if ok else "no están",
      "npx --yes hyperframes@latest skills   (y después cierra y abre Claude para que las cargue)")

# --- GEMINI_API_KEY (en .env) ---
root = os.getcwd()
env_file = os.path.join(root, ".env")
key = os.environ.get("GEMINI_API_KEY", "")
if not key and os.path.exists(env_file):
    for line in open(env_file, encoding="utf-8", errors="replace"):
        if line.strip().startswith("GEMINI_API_KEY="):
            key = line.split("=", 1)[1].strip().strip('"').strip("'")
if len(key) < 20:
    check("clave de Gemini", False, "no hay clave en .env",
          "pídesela a tu consultor (o crea una en https://aistudio.google.com/apikey) y pégala en .env (GEMINI_API_KEY=...)")
else:
    try:
        import ssl
        ctx = None
        try:
            import certifi
            ctx = ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            pass
        req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
                                     headers={"x-goog-api-key": key})
        with urllib.request.urlopen(req, timeout=20, context=ctx) as r:
            json.load(r)
        check("clave de Gemini", True, "funciona")
    except urllib.error.HTTPError as e:
        check("clave de Gemini", False, f"Google la rechaza (HTTP {e.code})",
              "la clave no vale o está desactivada: escribe a tu consultor")
    except Exception as e:  # sin red o sin certificados: no bloquea, solo avisa
        check("clave de Gemini", True, f"guardada (no se pudo probar: {type(e).__name__})")

# --- espacio en disco ---
try:
    free_gb = shutil.disk_usage(root).free / 1e9
    check("espacio libre", free_gb > 15,
          f"{free_gb:.0f} GB libres" + ("" if free_gb > 30 else " (justo: un vídeo de 20-30 min ocupa ~15-25 GB mientras se edita)"),
          "libera espacio: vacía la papelera y saca vídeos viejos a un disco externo")
except OSError:
    pass

failed = [r for r in results if not r[1]]
print(f"\n{len(results) - len(failed)}/{len(results)} comprobaciones bien")
if failed:
    print("TODAVÍA NO — arregla lo de arriba" + ("" if args.fix else " (o repite con --fix)"))
    if WIN and args.fix:
        print("Si acabas de instalar algo con winget, cierra Claude, ábrelo otra vez y repite: Windows solo ve los "
              "programas nuevos al reiniciar.")
    sys.exit(1)
print("LISTO PARA EDITAR")
