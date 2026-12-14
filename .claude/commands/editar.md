---
description: Edita una grabación de raw/ hasta el vídeo final (corte limpio, corte con zoom o con gráficos)
argument-hint: [nombre del vídeo o instrucciones, opcional]
---

# /editar

Edita una grabación siguiendo la skill `editor-ia` de principio a fin. $ARGUMENTS

1. Mira qué hay en `raw/` (carpetas y archivos, con duración, resolución y si tienen audio: `ffprobe`) y di en una
   frase qué entiendes que es cada cosa. Si no hay nada, explícale cómo meterlo: en la carpeta del editor, dentro de
   `raw`, una carpeta nueva con el nombre del vídeo (minúsculas y guiones, sin tildes: `como-conseguir-clientes`) y
   dentro sus grabaciones tal cual. Si las tiene en otro sitio y te dice dónde, cópialas tú.
2. Si hay varios vídeos sin editar, pregunta cuál. Si ya hay un `videos/<nombre>/` empezado, lee su `BRIEF.md` y sigue
   donde se quedó.
3. Pregunta UNA vez, todo junto y en lenguaje llano: de qué va el vídeo · acabado (**A** corte limpio, **B** corte
   con zoom —recomendado—, **C** con gráficos) · qué quitar o destacar · música (si tiene un archivo). Mientras
   contesta, prepara y transcribe.
   Si elige **C** y `bash .claude/skills/editor-ia/ed preflight --con-graficos` dice que falta Node o HyperFrames,
   instálalo como dice el final de `/instalar` antes de componer (el corte se puede ir haciendo mientras).
4. Sigue los pasos de la skill y entrega `entregas/<nombre>_vN.mp4`, su `.srt` y `<nombre>_vN_youtube.txt`
   (capítulos, descripción y títulos). Al terminar, ábrele el vídeo.
