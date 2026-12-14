# Trucos y fallos conocidos

Cada punto es un fallo real que costó horas editando vídeos de clientes en la agencia. Léelo cuando algo no cuadre
antes de investigar desde cero. Si descubres uno nuevo que sirva para otros vídeos, añádelo al final con la fecha.

## Grabación y fuentes

- **Una sola grabación (móvil o cámara con micro)**: el master es la propia cámara con `a: 0, b: 0, dur` y
  `"screen": false`. No corras `sync_offsets.py` (correlacionaría el archivo consigo mismo). `nuevo_video.py` ya lo hace.
- **Móvil en vertical**: lleva una etiqueta de rotación; ffmpeg gira solo, así que `canvas: [1080, 1920]` es correcto.
  El iPhone a 60 fps es de frecuencia variable: el filtro `fps` de flatten lo normaliza (usa `fps: [30, 1]`).
- **iPhone en HDR** (HLG / Dolby Vision): sin convertir se ve lavado. `hdr_to_sdr.py` (en Mac usa `avconvert` de Apple,
  ~1,6× tiempo real). Lánzalo en segundo plano y transcribe mientras tanto.
- **Micro con puerta de ruido o muy bajo** (DJI, ~-35…-40 LUFS): las reglas de energía ven la voz como silencio y los
  cortes salen mal. `"analysis_gain_db"` en `recut.json` (≈ +18 dB a -35 LUFS) — solo afecta al análisis. Borra
  `analysis/master.wav` y vuelve a transcribir/compilar. `nuevo_video.py` lo pone solo.
- **Voz en un solo canal** (receptor DJI al móvil: izquierdo = voz, derecho = nada): `finalizar.py` la copia a los dos
  canales al final. No la toques antes.
- **Audio grabado aparte**: la cámara debe grabar también su propio sonido (aunque sea malo): es lo que permite
  sincronizar sola. Probado (13 dic 2026): WAV de grabadora + cámara con sonido filtrado, ruidoso y más fuerte →
  `nuevo_video` eligió el WAV, `sync_offsets` midió el desfase exacto (2,370 s, residuo 0 ms) y la imagen cayó en su
  fotograma (41,9 dB frente a ~20 dB a ±1 fotograma).
- **Grabadoras que parten el audio** (Zoom, Tascam: trozos de 2 GB o 4 GB): únelos sin recodificar antes de empezar.
- **Varios archivos de OBS de una misma sesión**: únelos en un solo master (con huecos fijos entre ellos) antes de
  empezar, o trabaja cada archivo como un vídeo y únelos al final.
- **Clips que llegan después** (intro o cierre grabados aparte): mejor montarlos como vídeo aparte y unir los MP4 al
  final que rehacer todo el proceso.
- **OBS puede meter ~65 ms de silencio digital en mitad de una palabra**: si Gemini marca un corte donde no hay corte,
  mira el bruto en ese punto antes de tocar nada.
- **Google Drive parte las carpetas grandes en varios zips**: si una carpeta solo trae archivos `._algo`, faltan zips.

## Transcripción y cortes

- **Whisper fusiona un falso arranque con su repetición** en una sola frase limpia («Claude no te, Claude no te da el,
  Claude no te da el negocio hecho» → una frase). Por eso existe `verbatim_listen.py`: léelo SIEMPRE antes de escribir
  los cortes y desconfía de cualquier palabra alineada que dure más de 1 s.
- **Quien lee de un teleprompter repite constantemente** y Whisper lo esconde. En sesiones así, cada repetición se corta
  con `start_hard` / `end_cap` en el valle de energía.
- **Un trozo quitado que vuelve a aparecer**: dos rangos con menos de 1,3 s de hueco se unen (para conservar la
  respiración natural) y se cuela lo de en medio. `"no_bridge": True` en el rango siguiente.
- **Ritmo dinámico y colas cortadas**: con las pausas quitadas, Gemini puede marcar finales de palabra comidos («-lyt»,
  «-os»). Arreglo: `end_min` en ese rango, dentro del silencio siguiente.
- **Consonante final comida** («Virali-»): el divisor de pausas confunde el cierre de una «t» con una pausa.
  `"no_tighten": True` + `end_min` en esa entrada.
- **«No hay corte limpio posible» merece un segundo intento**: prueba 2-3 puntos de corte distintos y pide a Gemini una
  transcripción literal de cada versión; el valle de energía justo después de la última palabra buena suele ganar.
- **Quitar una muletilla pegada a la palabra anterior le corta la palabra** («se di-|eh»): solo quita «eh/em» si hay
  silencio antes.
- **Una escucha limpia no basta para descartar un sospechoso**: en los dudosos, `--votes 3`.
- **Los números de corte cambian tras cualquier cambio**: localízalos por su minuto, no por el número viejo.
- **Después de cambiar el final del vídeo**, borra `videos/<nombre>/.flatten_tmp` antes de volver a montar.

## Cifras y texto

- **WhisperX no alinea números escritos con dígitos** («90», «5.000»): salen con duraciones absurdas y desplazan las
  palabras de al lado. Antes de anclar un gráfico a una cifra, comprueba el momento a oído.
- **La primera palabra después de una pausa puede alinearse dentro de la pausa** (hasta 1 s antes): si un subtítulo
  aparece antes de tiempo, es esto.
- **Ningún texto cortado**: las cajas con texto se dimensionan por su contenido (`width: fit-content` con un máximo,
  `height: auto`), nunca con medidas a ojo.
- **Puntuación después de un elemento resaltado** se separa («personas , hoy»): pégala a la palabra anterior.

## HyperFrames y render

- **El Studio de HyperFrames ESCRIBE cambios en `index.html`** con un clic accidental. Para solo mirar:
  `npx hyperframes play`. Y recuerda: `graficos/index.html` se regenera; lo tuyo va en `extra.*`.
- **Un render lanzado con `nohup … &` se cancela solo** («render_cancelled_parent_exited») cuando el terminal vuelve.
  Lánzalo como tarea en segundo plano de Claude Code.
- **Varios `--at` en `hyperframes snapshot` se quedan con el último**: usa una lista separada por comas.
- **Una versión rota de HyperFrames en npm** rompe todos los `npx hyperframes` sin versión (pasó dos veces en nov 2026).
  `finalizar.py --graficos` reintenta con la versión fija probada (`HF_VERSION_FIJA`).
- **Un `tl.set` dentro de un tween que aún se mueve se pierde**: un zoom se quedó pegado 23 s. Los zooms deben terminar
  antes del corte donde se resetean (la base ya lo hace).
- **Texto que se mueve muy despacio avanza a saltos de 1 px** si no tiene `will-change: transform`.
- **Trazos SVG que se dibujan aparecen de golpe**: GSAP redondea `strokeDashoffset`; usa `autoRound: false`.
- **Un vídeo muy largo dentro de la composición** puede pasar el límite de extracción de HyperFrames (5 min de ffmpeg):
  `finalizar.py` ya sube los límites; si aun así falla, renderiza por tramos (`--start/--end`) y únelos.

## Pantalla y privacidad

- **Una grabación de pantalla puede enseñar secretos**: el `.env` con una clave de API, emails de clientes, facturación.
  Revisa a resolución completa lo que se queda y tápalo con una caja del color del fondo durante ese tramo.
- **Grabaciones de pantalla mudas narradas después**: si la voz va en otro archivo, ese es el master y la pantalla es
  una «cámara» más (`sync_offsets.py` no podrá sincronizarla por audio: ajusta `a` a mano y dilo en el BRIEF).

## Gemini

- **Capa gratuita**: con vídeos largos Google corta por límite de peticiones («429»). Baja `--workers` a 2-3 o activa
  la facturación en AI Studio (un vídeo de 20 min cuesta ~0,10-0,30 $).
- **Las imágenes de Gemini hacen capturas de YouTube Studio muy convincentes**: solo para ejemplos hipotéticos con
  nombres ficticios, nunca como prueba de un resultado real.
