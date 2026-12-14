"""Shared helpers for the precision-recut pipeline.

Every script takes --project <dir>. The project dir contains:
  recut.json      sources, offsets, fps, language (see SKILL.md)
  cuts_spec.py    the per-video keep-list (authored during the edit)
  analysis/       transcripts, aligned words, audits, cut lists
  assets/         flattened cam.mp4 / screen.mp4 / final_audio.m4a
"""
import copy
import json
import os
import subprocess

import numpy as np

HOP = 160  # 10 ms at 16 kHz
SR = 16000


def workspace_root(project):
    """The workspace root is the parent of videos/ (project = <root>/videos/<name>)."""
    return os.path.dirname(os.path.dirname(os.path.abspath(project)))


def load_env(project):
    """Load KEY=value pairs from the workspace .env into os.environ (no override)."""
    env_path = os.path.join(workspace_root(project), ".env")
    if os.path.exists(env_path):
        for line in open(env_path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def load_config(project):
    cfg = json.load(open(os.path.join(project, "recut.json"), encoding="utf-8"))
    cfg["_project"] = project
    cfg["_analysis"] = os.path.join(project, "analysis")
    cfg["_assets"] = os.path.join(project, "assets")
    # source paths may be relative to the workspace root (e.g. "raw/<video>/cam.mp4")
    root = workspace_root(project)
    def _abs(p):
        return p if os.path.isabs(p) else os.path.join(root, p)
    # remember the authored (usually workspace-relative) paths so save_config
    # writes them back unchanged instead of this machine's absolute paths
    cfg["_authored"] = {"master": cfg.get("master"),
                        "cameras": [c.get("file") for c in cfg.get("cameras", [])]}
    if "master" in cfg:
        cfg["master"] = _abs(cfg["master"])
    for cam in cfg.get("cameras", []):
        if "file" in cam:
            cam["file"] = _abs(cam["file"])
    os.makedirs(cfg["_analysis"], exist_ok=True)
    os.makedirs(cfg["_assets"], exist_ok=True)
    return cfg


def save_config(cfg):
    internal = {"_project", "_analysis", "_assets", "_authored"}   # set by load_config; keep "_notes"
    out = copy.deepcopy({k: v for k, v in cfg.items() if k not in internal})
    auth = cfg.get("_authored") or {}
    if auth.get("master"):
        out["master"] = auth["master"]
    for cam, f in zip(out.get("cameras", []), auth.get("cameras", [])):
        if f:
            cam["file"] = f
    with open(os.path.join(cfg["_project"], "recut.json"), "w") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)


def analysis_wav(cfg, src_key_or_path, name):
    """Extract (once) a 16 kHz mono wav for analysis; return its path.

    recut.json "analysis_gain_db" boosts quiet/gated recordings so the energy
    rules (speech > -38 dB, soft tail > -45 dB in compile_cuts.py) see speech at
    the level they were tuned for (~-18 LUFS). Delete the wav after changing it.
    """
    src = src_key_or_path
    if src == "master" and cfg.get("analysis_source"):
        # recut.json "analysis_source": a cleaner copy of the master on the SAME timeline (e.g. denoised, lag 0)
        # used only for the energy rules; delivery audio still comes from "master" (un vídeo de cliente: two open mics).
        src = cfg["analysis_source"]
        if not os.path.isabs(src):
            src = os.path.join(workspace_root(cfg["_project"]), src)
    if isinstance(src, str):
        src = cfg.get(src, src)
    if isinstance(src, dict):
        src = src["file"]
    wav = os.path.join(cfg["_analysis"], f"{name}.wav")
    if not os.path.exists(wav):
        gain = cfg.get("analysis_gain_db")
        af = ["-af", f"volume={gain}dB"] if gain else []
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        "-i", src, "-vn", "-ac", "1", "-ar", str(SR)] + af + [wav],
                       check=True)
    return wav


def load_wave(path):
    from scipy.io import wavfile
    sr, x = wavfile.read(path)
    assert sr == SR, (path, sr)
    x = x.astype(np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    return x / 32768.0


def envelope_db(x):
    """100 Hz max-of-10ms RMS envelope in dB."""
    n = len(x) // HOP
    rms = np.sqrt(np.mean(x[: n * HOP].reshape(n, HOP) ** 2, axis=1))
    return 20 * np.log10(rms + 1e-8)


def load_words(cfg):
    """Flat v1 (whisper) word list, sorted by start."""
    tr = json.load(open(os.path.join(cfg["_analysis"], "transcript.json")))
    words = []
    for seg in tr["segments"]:
        words.extend(seg["words"])
    words.sort(key=lambda w: w["s"])
    return words


def frame_dur(cfg):
    n, d = cfg.get("fps", [30000, 1001])
    return d / n


# Gemini prompts are written in Spanish; the language of the AUDIO comes from recut.json "language".
LANG_NAMES = {"es": "español", "en": "inglés", "pt": "portugués", "fr": "francés", "it": "italiano", "de": "alemán"}


def align_language(cfg):
    """WhisperX alignment model: recut.json "align_language", else "language" (hinglish → romanized → "en")."""
    lang = (cfg or {}).get("language", "es")
    return (cfg or {}).get("align_language") or ("en" if lang == "hinglish" else lang)


def lang_prompt(prompt, cfg):
    """Point a Spanish-written Gemini prompt at the session's language (recut.json "language")."""
    lang = (cfg or {}).get("language", "es")
    if lang == "es":
        return prompt
    if lang == "hinglish":
        return (prompt.replace("en español", "en hinglish")
                + "\nEl audio está en hinglish (hindi e inglés mezclados en la misma frase): transcribe exactamente lo que "
                  "suena, el inglés en inglés y el hindi ROMANIZADO en alfabeto latino (nunca devanagari), sin traducir "
                  "(números con letras en el idioma en que se dicen).")
    name = LANG_NAMES.get(lang, lang)
    return (prompt.replace("en español", f"en {name}")
            + f"\nEl audio está en {name}: transcribe/evalúa en {name}, sin traducir (números con letras en {name}).")
