#!/usr/bin/env python3
"""Step 5 — compile the per-video keep-list into a frame-accurate cut list.

Reads <project>/cuts_spec.py, which must define SPEC: a list of entries
(authored by the editor-agent during the semantic pass):

  {"g": N}                          keep speech-group N whole (from speech_groups.json)
  {"g": N, "trim_last": k}          keep group minus its last k words
  {"s": t0, "l": t1}                keep words from the word starting at v1-time t0
                                    through the word starting at v1-time t1
  ...each with "layout": "cam" | "pip"  (fullscreen camera | screen + camera PiP)
  optional per-entry overrides:
    "end_cap": t      hard ceiling on the range end (master seconds)
    "end_min": t      hard floor on the range end (master seconds) — e.g. keep
                      room tone after the last word of the video
    "start_hard": t   hard range start (bypasses derivation)
    "fade_out": secs  audio fade at the range end (irreducible boundaries)
    "fade_in": secs   audio fade at the range start (0.03-0.05 s: a start_hard on a
                      word glued to the previous one, no silence before it)
    "zoom"/"cx"/"cy"  framing for this range (punch-in crop; see flatten.py)
    "angle": "A"      multi-camera: which camera angle cam.mp4 uses for this range (see flatten.py "angle_cycle")
    "no_bridge": True never merge this range into the previous one (a removed
                      restart shorter than the bridge threshold)
    "no_tighten": True keep this range's internal pauses (deliberate beat)
    "tighten": {...}  this range's own pause tightening (overrides recut.json "tighten" keys)
  {"slate": secs, "start_hard": t, "label": "careta"}  a word-less hold in master SILENCE with no camera coverage
                    (black + silence after flatten): the slot for a bumper between two source files

Boundary derivation (the part that makes cuts frame-accurate):
  * edges come from WhisperX aligned times (words_aligned.json), mapped to the
    v1 word list by normalized-text sequence matching; aligned times >1 s away
    from the v1 estimate are rejected as mapping errors (energy fallback);
  * END: aligned end +0.18 s pad (recut.json "pad_end"; "pad_start" for the
    0.10 s START pad — lower both for tight jump-cut pacing); soft-threshold (-45 dB) extension over quiet
    word tails; whisper-end floor only when trailing into silence; if a cut
    word follows within 1.5 s: clamp to its aligned start -0.08 when an energy
    dip exists, else cut at the energy VALLEY between the words (connected
    speech has no safe pad);
  * START: aligned start -0.10 s, walked back to the last silent frame when
    speech is already active there (late-alignment onsets), clamped after the
    previous word's aligned end +0.04;
  * consecutive-word ranges with gaps <=1.3 s are BRIDGED (the natural breath
    is kept instead of a cut).

Outputs analysis/final_cuts.json + final_script.txt.
usage: compile_cuts.py --project <dir>
"""
import os
import argparse
import difflib
import importlib.util
import json
import re
import sys
import unicodedata

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_config, analysis_wav, load_wave, envelope_db

ap = argparse.ArgumentParser()
ap.add_argument("--project", required=True)
args = ap.parse_args()
cfg = load_config(args.project)
A = cfg["_analysis"]

spec_path = f"{cfg['_project']}/cuts_spec.py"
spec_mod = importlib.util.spec_from_file_location("cuts_spec", spec_path)
mod = importlib.util.module_from_spec(spec_mod)
spec_mod.loader.exec_module(mod)
SPEC = mod.SPEC

db = envelope_db(load_wave(analysis_wav(cfg, "master", "master")))
n = len(db)
# 9-dic-2026: una voz llegaba a −45 dBFS (los demás ≈ −21) y estas reglas de energía, afinadas para ≈ −20, leían sus colas y
# pausas como silencio → frases que acaban «apresuradas». Si la voz típica de la copia de análisis está por debajo de −30 dBFS, se
# PARA y se pide analysis_gain_db (solo la copia de análisis; la entrega no se toca), y luego borrar analysis/master.wav.
_fl = np.percentile(db, 10)
_voice = float(np.percentile(db[db > _fl + 15], 60)) if (db > _fl + 15).any() else _fl
if _voice < -30.0 and not cfg.get("analysis_gain_ok"):
    sys.exit(f"!! voz de análisis a {_voice:.0f} dBFS (las reglas esperan ≈ −20): pon \"analysis_gain_db\": {round(-21 - _voice)} en recut.json "
             f"(+{cfg.get('analysis_gain_db') or 0} ahora), borra analysis/master.wav y repite. (\"analysis_gain_ok\": true para seguir igual)")
speech = db > -38.0
soft = db > -45.0

groups = json.load(open(f"{A}/speech_groups.json"))
tr = json.load(open(f"{A}/transcript.json"))
words = sorted([w for s in tr["segments"] for w in s["words"]], key=lambda w: w["s"])
starts = np.array([w["s"] for w in words])
aligned = json.load(open(f"{A}/words_aligned.json"))


def norm(t):
    t = unicodedata.normalize("NFD", t.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"[^\w%]", "", t)


sm = difflib.SequenceMatcher(None, [norm(w["w"]) for w in words],
                             [norm(w["w"]) for w in aligned], autojunk=False)
v1_to_al = {}
for a, b, size in sm.get_matching_blocks():
    for k in range(size):
        v1_to_al[a + k] = b + k


def al_time(i):
    j = v1_to_al.get(i)
    if j is None:
        return None
    w = aligned[j]
    if w["s"] is None or w["e"] is None or abs(w["s"] - words[i]["s"]) > 1.0:
        return None
    return w["s"], w["e"]


def word_at(t):
    i = int(np.argmin(np.abs(starts - t)))
    if abs(words[i]["s"] - t) > 0.02:
        raise ValueError(f"no word starting at {t}")
    return i


def group_idx(gi):
    g = groups[gi]
    return [i for i, w in enumerate(words)
            if w["s"] >= g["s"] - 0.01 and w["e"] <= g["e"] + 0.01]


def energy_end(iw, cand):
    w = words[iw]
    i0, i1 = int((w["s"] + 0.06) * 100), min(n - 1, int(cand * 100))
    sp = np.where(speech[i0:i1])[0]
    e = (i0 + sp[-1]) / 100 + 0.07 if len(sp) else w["e"] + 0.05
    return round(max(w["s"] + 0.12, min(cand, e)), 3)


def energy_start(iw):
    w = words[iw]
    prv = words[iw - 1] if iw > 0 else None
    lo = w["s"] - 0.6
    if prv and prv["s"] > w["s"] - 1.5:
        lo = max(lo, prv["s"] + 0.05)
    i0, i1 = max(0, int(lo * 100)), int(max(w["s"] - 0.01, lo + 0.01) * 100)
    sil = np.where(~speech[i0:i1])[0]
    s = (i0 + sil[-1]) / 100 - 0.02 if len(sil) else w["s"] - 0.02
    return round(min(w["s"] - 0.01, max(lo, s)), 3)


PAD_START = cfg.get("pad_start", 0.10)   # seconds before an aligned onset
PAD_END = cfg.get("pad_end", 0.18)       # seconds after an aligned word end


def edge_start(i0):
    at = al_time(i0)
    if at is None:
        return energy_start(i0)
    s = at[0] - PAD_START
    j = int(s * 100)
    if 0 < j < n and soft[j]:
        k2, lo = j, max(0, int((at[0] - 0.55) * 100))
        while k2 > lo and soft[k2]:
            k2 -= 1
        if not soft[k2]:
            s = k2 / 100 - 0.02
    for k in range(i0 - 1, max(-1, i0 - 4), -1):
        pt = al_time(k)
        if pt is not None:
            if pt[1] > at[0] - 1.5:
                s = max(s, pt[1] + 0.04)
            break
    return round(min(at[0] - 0.01, max(s, at[0] - 0.55)), 3)


# recut.json "tight_tail": {"silence_db": -50, "gap": 0.03, "keep": 0.03, "search": 0.35}
# (opt-in) END = first real silence after the word (>= gap s below silence_db on the analysis
# wav) + keep — drops the room tone / inhale / glance-at-the-prompter that the pad and the
# soft-tail extension keep (median tail 0.19 s → the client's channel cuts at 0.03-0.06 s). Never
# extends; if no silence follows within `search` s (word still sounding: early alignment),
# the derived end is kept untouched.
TT = cfg.get("tight_tail") or {}


def tight_tail(w_end, e):
    if not TT:
        return e
    sdb, gapf = TT.get("silence_db", -50.0), max(1, int(round(TT.get("gap", 0.03) * 100)))
    j0, j1 = int(w_end * 100), min(n - gapf, int((w_end + TT.get("search", 0.35)) * 100))
    for j in range(j0, j1):
        if (db[j:j + gapf] < sdb).all():
            return min(e, max(w_end + 0.02, j / 100 + TT.get("keep", 0.03)))
    return e


def edge_end(i1, end_cap=None):
    at = al_time(i1)
    if at is None:
        return energy_end(i1, end_cap if end_cap else words[i1]["e"] + 0.16)
    e = at[1] + PAD_END
    j = int(at[1] * 100)
    if j < n and soft[min(n - 1, j)]:
        k2 = j
        while k2 < min(n - 1, j + 130) and soft[k2]:
            k2 += 1
        e = max(e, k2 / 100 + 0.06)
    nxt = None
    for k in range(i1 + 1, min(len(words), i1 + 4)):
        nt = al_time(k)
        if nt is not None:
            nxt = nt
            break
    if nxt is None or nxt[0] - at[1] >= 1.5:
        e = max(e, words[i1]["e"] + 0.08)
    else:
        i_a, i_b = int(at[1] * 100), max(int(at[1] * 100) + 1, int(nxt[0] * 100))
        if bool((~speech[i_a:i_b]).any()):
            e = min(e, nxt[0] - 0.08)
        else:
            v_a = max(0, int((at[1] - 0.10) * 100))
            v_b = min(n - 1, int(min(nxt[0] + 0.02, at[1] + 0.12) * 100))
            e = (v_a + int(db[v_a:v_b].argmin())) / 100 if v_b > v_a else at[1] - 0.02
    e = max(at[1] - 0.12, min(e, at[1] + 1.3))
    e = tight_tail(at[1], e)
    if end_cap is not None:
        e = min(e, end_cap)
    return round(e, 3)


# recut.json "tighten": {"min_pause": 0.45, "keep_tail": 0.14, "keep_head": 0.10}
# splits every kept range at internal silences >= min_pause (energy below the
# soft threshold, so it also catches pauses hidden inside whisper-stretched
# words), keeping keep_tail after the last sound and keep_head before the next.
# "drop_wordless": true also drops the word-less pieces left between two pauses when they
# never pass -28 dB (isolated breaths / mouth noises).
# "wordless_db": N moves that -28 dB ceiling (0 = drop every word-less piece).
# With tightening on, adjacent-word ranges only bridge across gaps <= 0.30 s
# (recut.json "bridge_max" overrides; default 1.3 s without tightening).
TIGHT = cfg.get("tighten") or {}
BRIDGE_MAX = cfg.get("bridge_max", 0.30 if TIGHT else 1.3)


def split_pauses(rr, over=None):
    # over: per-entry "tighten" dict from cuts_spec (two pacings in one video: jump-cut hook + natural
    # conversation, un vídeo de cliente); its keys override recut.json "tighten" for that range only.
    T = dict(TIGHT, **(over or {}))
    if not T:
        return [rr]
    mp = T.get("min_pause", 0.45)
    kt, kh = T.get("keep_tail", 0.14), T.get("keep_head", 0.10)
    a, b = int((rr["s"] + 0.05) * 100), int((rr["e"] - 0.05) * 100)
    # "silence_db": pause threshold for tighten (default = the soft threshold, −45 dB). Rooms with marker/board noise
    # between phrases (alejandro-madrid: gaps at −36…−44 dB) need a higher one; aligned words stay protected below.
    q = (db[a:max(a, b)] < T["silence_db"]) if "silence_db" in T else ~soft[a:max(a, b)]
    # word-aware pauses (un vídeo de cliente): speakers who drop 20-30 dB on phrase-final words ("…cuando no hay que
    # vender", "en frío", "voluntad" at -45…-58 dB) read as silence below the soft threshold — the split cut
    # them out. Every aligned word span inside the range is removed from the silence mask first.
    if T.get("breath_as_pause"):
        # (30-nov-2026, un cliente: «se dejaron respiraciones») a breath has energy, so the silence mask never saw it
        # and it survived every tightening. With breath_as_pause EVERYTHING that is not an aligned word is a pause
        # candidate (breaths, mouth noise, room tone); stretched alignments (WhisperX lays a word over the inhale
        # before it: «¿Te» 1.07 s) are trimmed to their voiced part first, so the breath is not protected.
        q[:] = True
    voiced0 = {}   # word index → start of its voiced part (a long alignment trimmed above)
    for i in range(rr["i0"], rr["i1"] + 1):
        at = al_time(i)
        # breath mode protects long alignments too (30-nov-2026, un vídeo de cliente): with q[:] = True a word aligned
        # over ≥ 1.0 s («pluscuamperfecto» 1.14 s, «hubiera» 2.34 s) was left unprotected and cut out WHOLE; it is
        # trimmed to its voiced part below like any other long word.
        if at and (at[1] - at[0] < 1.0 or T.get("breath_as_pause")):
            w0, w1 = at
            if T.get("breath_as_pause") and w1 - w0 > T.get("long_word", 0.55):
                seg = db[int(w0 * 100):int(w1 * 100)]
                on = [k for k, v in enumerate(seg) if v > T.get("voice_db", -34.0)]
                if on:
                    w0, w1 = w0 + max(0, on[0] - 4) / 100, w0 + min(len(seg), on[-1] + 5) / 100
            if T.get("breath_as_pause"):
                # (30-nov-2026, un vídeo de cliente) loud voice glued to the word belongs to it: WhisperX starts many words
                # late and ends soft tails early, and in breath mode that voice counted as pause — 124 ranges began with
                # the onset already sounding and words lost their tails («sabré», «example»). Walk out over contiguous
                # frames above voice_edge_db (default −30; breaths stay below) for up to 0.4 s each side.
                ve = T.get("voice_edge_db", -30.0)
                k0, k1 = int(w0 * 100), int(w1 * 100)
                lo0, hi1 = max(0, k0 - 40), min(len(db) - 1, k1 + 40)
                while k0 > lo0 and db[k0 - 1] > ve:
                    k0 -= 1
                while k1 < hi1 and db[k1 + 1] > ve:
                    k1 += 1
                w0, w1 = k0 / 100, k1 / 100
            voiced0[i] = w0
            q[max(0, int(w0 * 100) - a):max(0, int(w1 * 100) + 3 - a)] = False
    cuts, k = [], 0
    while k < len(q):
        if q[k]:
            j = k
            while j < len(q) and q[j]:
                j += 1
            # breath mode: a word-less gap that is NOT silent all along (a breath, mouth noise) only goes when it is long
            # (breath_min_pause, default 0.75 s): short natural breaths stay, and every removal is a jump cut on camera
            loud_gap = T.get("breath_as_pause") and int((db[a + k:a + j] > T.get("breath_db", -34.0)).sum()) >= 12
            if (j - k) / 100 >= (max(mp, T.get("breath_min_pause", 0.75)) if loud_gap else mp):
                cuts.append(((a + k) / 100, (a + j) / 100))
            k = j
        else:
            k += 1
    if not cuts:
        return [rr]
    bounds, cur = [], rr["s"]
    for t0, t1 in cuts:
        bounds.append((cur, round(t0 + kt, 3)))
        cur = round(t1 - kh, 3)
    bounds.append((cur, rr["e"]))
    out = []
    for n, (ps, pe) in enumerate(bounds):
        if pe - ps < 0.12:
            continue
        p = dict(rr)
        p["s"], p["e"] = ps, pe
        if n < len(bounds) - 1:
            p.pop("fade_out", None)
        if n > 0:
            p.pop("fade_in", None)
        if out:
            p["nobridge"] = True
        # a trimmed long word belongs to the piece holding its VOICED part (un vídeo de cliente «-amos»: aligned from the
        # pause before it, its voice landed in a piece with no word start and drop_wordless threw it away)
        idx = [i for i in range(rr["i0"], rr["i1"] + 1)
               if ps - 0.05 <= voiced0.get(i, (al_time(i) or (words[i]["s"],))[0]) < pe]
        # tighten "drop_wordless": a piece with no word and no loud frame is an isolated breath /
        # mouth noise between two pauses — on its own after the cut it sounds like a gasp (and in
        # multi-camera edits it is a sub-second shot). Real short words ("Tú.") peak above -28 dB.
        # "wordless_db" raises that ceiling for speakers whose breaths peak above -28 dB (un vídeo de cliente: inhales
        # 0.4 s before each phrase survived as 0.25 s pieces and read as gasps); 0 drops every word-less piece.
        if not idx and T.get("drop_wordless") and \
                db[int(ps * 100):int(pe * 100)].max() < T.get("wordless_db", -28.0):
            continue
        p["text"] = "".join(words[i]["w"] for i in idx).strip() if idx else "…"
        out.append(p)
    return out or [rr]


ranges = []
for e in SPEC:
    if "slate" in e:
        # a word-less hold inside master silence where no camera covers (flatten → black + silence): the slot for a
        # channel bumper / careta between two source files (un vídeo de cliente: master gap after the intro widened to 6 s)
        ranges.append({"s": e["start_hard"], "e": e["start_hard"] + e["slate"], "layout": e.get("layout", "cam"),
                       "text": f"[{e.get('label', 'careta')} {e['slate']:.2f} s]", "i0": -10, "i1": -10, "nobridge": True})
        continue
    if "g" in e:
        idxs = group_idx(e["g"])
        if "trim_last" in e:
            idxs = idxs[: -e["trim_last"]]
        i0, i1 = idxs[0], idxs[-1]
    else:
        i0, i1 = word_at(e["s"]), word_at(e["l"])
    s = e["start_hard"] if "start_hard" in e else edge_start(i0)
    t_end = edge_end(i1, e.get("end_cap"))
    if "end_min" in e:
        t_end = max(t_end, e["end_min"])
    rr = {"s": s, "e": t_end, "layout": e["layout"],
          "text": "".join(w["w"] for w in words[i0:i1 + 1]).strip(),
          "i0": i0, "i1": i1}
    for k in ("fade_out", "fade_in", "zoom", "cx", "cy", "angle"):
        if k in e:
            rr[k] = e[k]
    if e.get("no_bridge"):
        rr["nobridge"] = True
    ranges.extend(split_pauses(rr, e.get("tighten")) if not e.get("no_tighten") else [rr])

merged, bridges = [dict(ranges[0])], 0
for r in ranges[1:]:
    prev = merged[-1]
    gap = r["s"] - prev["e"]
    if (r["layout"] == prev["layout"] and r["i0"] == prev["i1"] + 1 and gap <= BRIDGE_MAX
            and not r.get("nobridge")):
        prev["e"] = max(prev["e"], r["e"])
        prev["text"] += " " + r["text"]
        prev["i1"] = r["i1"]
        bridges += 1
    else:
        # small negative gap = boundary-pad overlap between adjacent ranges;
        # large negative gap = intentional out-of-order splice, leave alone
        if -1.0 < gap < 0:
            r["s"] = prev["e"]
        merged.append(dict(r))

# 9-dic-2026 («un silencio considerablemente más largo de lo necesario»): WhisperX estiró «En» de 1115,49 a 1119,17 sobre 3 s
# de silencio y la protección de palabras largas lo respetó. Ningún tramo empieza o acaba con > 0,35 s de silencio REAL: el borde se
# lleva hasta la voz dejando una pausa natural (0,15 s antes de la voz, 0,25 s después). Solo bordes en silencio (soft < −45).
def _voiced(i):
    return soft[i:i + 3].all()
trims = 0
for r in merged:
    if r.get("i0") == -10 or not r.get("text", "").strip():
        continue                                   # careta / hueco sin palabras buscado: se respeta
    if r.get("start_hard") is None:
        i0, i1 = int(r["s"] * 100), int(r["e"] * 100)
        k = i0
        while k < i1 and not _voiced(k):
            k += 1
        if (k - i0) / 100 > 0.35 and k < i1:
            r["s"] = round(k / 100 - 0.15, 3)
            trims += 1
    i0, i1 = int(r["s"] * 100), int(r["e"] * 100)
    k = i1
    while k > i0 and not soft[max(0, k - 3):k].all():
        k -= 1
    if (i1 - k) / 100 > 0.50 and k > i0:
        r["e"] = round(k / 100 + 0.25, 3)
        trims += 1
if trims:
    print(f"silent edges trimmed: {trims}")

# 9-dic-2026 («las frases no terminen de manera demasiado apresurada»; cut_listen: «elimina la pausa natural entre oraciones»):
# en una unión entre tramos donde el primero acaba en . ? ! la pausa (silencio al final del primero + al principio del segundo) llega al
# menos a SENT_PAUSE, tomando silencio REAL de cada lado (nunca habla: un retake borrado justo al lado se queda fuera).
SENT_PAUSE = cfg.get("sentence_pause", 0)          # opcional por cliente (recut.json); 0 = desactivado
widened = 0
for r1, r2 in (zip(merged, merged[1:]) if SENT_PAUSE else []):
    if r1.get("i0") == -10 or r2.get("i0") == -10 or not re.search(r"[.?!…][»”\"']?\s*$", r1.get("text", "")):
        continue
    e1, s2 = int(r1["e"] * 100), int(r2["s"] * 100)
    t1 = e1 - max([k for k in range(max(0, e1 - 60), e1) if soft[k]] or [e1 - 60]) - 1      # silencio ya incluido al final de r1
    t2 = min([k for k in range(s2, min(n, s2 + 60)) if soft[k]] or [s2 + 60]) - s2          # silencio ya incluido al principio de r2
    need = SENT_PAUSE * 100 - (t1 + t2)
    if need <= 3:
        continue
    a1 = 0                                             # silencio disponible después de r1 (sin llegar a voz)
    while a1 < 40 and e1 + a1 < n and not soft[e1 + a1] and e1 + a1 < s2:
        a1 += 1
    a2 = 0                                             # silencio disponible antes de r2
    while a2 < 40 and s2 - a2 - 1 >= 0 and not soft[s2 - a2 - 1] and s2 - a2 - 1 >= e1:
        a2 += 1
    x1 = min(a1, int(need * 0.6))
    x2 = min(a2, int(need - x1))
    if x1 + x2 > 2:
        r1["e"] = round(r1["e"] + x1 / 100, 3)
        r2["s"] = round(r2["s"] - x2 / 100, 3)
        widened += 1
if widened:
    print(f"sentence pauses widened: {widened}")

total = sum(r["e"] - r["s"] for r in merged)
print(f"ranges: {len(merged)} (bridged {bridges}), duration {total:.1f}s = {total/60:.2f} min")
json.dump([{k: r[k] for k in ("s", "e", "layout", "fade_out", "fade_in", "zoom", "cx", "cy", "angle") if k in r}
           for r in merged],
          open(f"{A}/final_cuts.json", "w"), indent=1)
with open(f"{A}/final_script.txt", "w") as f:
    t = 0.0
    for r in merged:
        f.write(f"[{t/60:6.2f}m {r['layout']:3s}] {r['text']}\n")
        t += r["e"] - r["s"]
print("wrote final_cuts.json / final_script.txt")
