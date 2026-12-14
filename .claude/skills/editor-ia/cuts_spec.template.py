"""Keep-list de NOMBRE_VIDEO — el corazón del montaje (paso semántico).

Se escribe leyendo analysis/review.txt (grupos de habla numerados). Cada
entrada es UN rango que SE QUEDA en el vídeo final, en orden. Formato
completo en el docstring de compile_cuts.py; resumen:

  {"g": N, "layout": C}                  grupo N completo de review.txt
  {"g": N, "trim_last": k, "layout": C}  grupo N sin sus últimas k palabras
  {"s": t0, "l": t1, "layout": C}        de la palabra que EMPIEZA en t0 (master)
                                         a la palabra que EMPIEZA en t1 —
                                         tiempos v1 de review.txt; los bordes
                                         finos los pone el compilador con
                                         WhisperX + energía, no tú
  layout: C (cámara fullscreen) | P (pantalla fullscreen + cámara PiP)

Overrides para joins rebeldes (solo tras diagnosticar con el perfil de
energía; ver SKILL.md paso 7):
  "end_cap": t      techo absoluto del fin del rango (master, se aplica último)
  "start_hard": t   inicio exacto, sin caminar hacia el silencio
  "fade_out": 0.12  fundido 0.10-0.15 s para bordes irreducibles

Reglas de oro (SKILL.md paso 4): de cada retake se queda la ÚLTIMA toma
completa; fuera títulos leídos, apartes al editor e instrucciones habladas
(y ACTÚA sobre ellas); una lectura de guion en voz baja NO es una toma; si
un ruido pisa una frase y 3 rescates fallan, la frase entera fuera.
"""

C, P = "cam", "pip"

SPEC = [
    # {"g": 1, "layout": C},
    # {"s": 26.13, "l": 31.31, "layout": C},
]
