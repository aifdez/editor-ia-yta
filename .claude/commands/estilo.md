---
description: Guarda cómo te gustan tus vídeos (ritmo, subtítulos, colores, qué no quitar) para que cada edición salga a tu gusto
argument-hint: [enlace a un vídeo tuyo o de referencia, opcional]
---

# /estilo — la guía de tus vídeos

Rellena `mi-estilo/ESTILO.md` y `mi-estilo/estilo.json`. Es una conversación corta (5 min), no un formulario: pregunta
en uno o dos mensajes y propón tú los valores por defecto. $ARGUMENTS

1. Pregunta: nombre del canal y de qué va · formato (vídeos largos horizontales, Shorts verticales o ambos) · ritmo
   (dinámico sin pausas / normal / natural) · subtítulos quemados sí o no, y en mayúsculas o no · color de su marca
   (hex o «el amarillo de siempre») · tipografía si tiene una (archivo .ttf/.otf: que lo deje en `mi-estilo/`) ·
   cosas que NO se cortan nunca (el saludo, su coletilla, las pausas dramáticas…) · un vídeo que le guste cómo está
   editado (suyo o de otro).
2. Si da un vídeo de referencia (archivo o enlace de YouTube), míralo: ritmo de cortes, tamaño y posición de los
   subtítulos, si hay zooms, cuántos gráficos. Con Gemini puedes analizarlo si es un archivo: súbelo con la API de
   archivos de Gemini y pide una descripción de la edición; si es un enlace de YouTube, Gemini acepta la URL directa.
3. Escribe `mi-estilo/ESTILO.md` (en sus palabras y con ejemplos) y ajusta `mi-estilo/estilo.json`:
   `color_acento`, `fuente` (si trae una, pon su nombre y añade su `@font-face` en `graficos/extra.css` de cada vídeo),
   `subtitulos.activar/mayusculas/posicion/tamano/palabras_max`, `zooms.activar/escala`.
4. Enséñale el resumen en 5 líneas y dile que puede cambiarlo cuando quiera diciéndolo en el chat.
