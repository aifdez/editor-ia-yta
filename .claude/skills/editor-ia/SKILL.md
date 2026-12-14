---
name: editor-ia
description: >
  Edita la grabación en bruto de un vídeo largo de YouTube (cámara o móvil, o cámara + grabación de pantalla) hasta
  un vídeo limpio: quita silencios, tomas falsas y repeticiones dejando la última toma buena de cada frase, corta a
  nivel de palabra, Gemini escucha cada corte, y entrega un MP4 con la voz a volumen de YouTube, subtítulos .srt y
  capítulos; si se pide, zoom en los cortes o gráficos con HyperFrames. Funciona en Mac y en Windows. Úsala siempre que el usuario pida editar
  una grabación en esta carpeta, rehacer cortes de un vídeo ya editado o sacar una versión nueva.
---

# Editor IA — de la grabación en bruto al vídeo publicado

Es el mismo motor de cortes que usa la agencia YTA Consulting con sus clientes, adaptado a una persona que edita
sus propios vídeos en su ordenador. El resultado suena como si el ponente hubiera leído un guion perfecto a la
primera.

**Quién lo usa:** gente que empieza su marca personal en YouTube, sin conocimientos técnicos, con Mac o con Windows,
editando vídeos LARGOS (10-40 min, horizontales). Háblale claro, sin jerga, y no le hagas tocar nada técnico.

**Cómo se lanza cada paso** (desde la carpeta del kit, igual en Mac y en Windows, que en Claude Code usa Git Bash):

```bash
ED=.claude/skills/editor-ia/ed      # lanzador: encuentra el Python del editor y activa UTF-8
bash $ED <paso> --project videos/<nombre> [opciones]
```

Todos los pasos leen la clave de Gemini de `.env` y escriben en `videos/<nombre>/analysis/`. Las rutas de
`recut.json` son relativas a la carpeta del kit. No llames a `python` a mano: en Windows no hay `python3` y el entorno
está en otra ruta; el lanzador lo resuelve.

## Principios (por qué el proceso es así)

1. **El archivo con el audio bueno manda.** Todo se mide en su línea de tiempo. El audio de las demás cámaras solo
   sirve para sincronizar.
2. **Gemini transcribe literal; WhisperX coloca cada palabra** con 20-50 ms de precisión. Los cortes se colocan con
   esos tiempos, nunca a ojo.
3. **Qué se queda lo decides tú (Claude) leyendo; dónde se corta lo deciden los scripts** con la energía del audio.
4. **Se verifica con el oído, no con la vista.** Gemini escucha cada corte y se repite hasta que no quede ninguno
   sospechoso. Después, la persona ve el vídeo.
5. **No se ponen gráficos antes de que la auditoría salga limpia**: los gráficos dependen de los tiempos del corte.

## Paso -1 — la máquina (una vez por ordenador)

```bash
bash $ED preflight          # informe
bash $ED preflight --fix    # instala lo que puede
```

No edites nada hasta que diga **LISTO PARA EDITAR**. Si acaba de instalar algo (skills de HyperFrames, o en Windows
ffmpeg/Node con winget), pide al usuario que cierre y abra Claude: solo así se cargan. El detalle por sistema está en
`/instalar`.

## Paso 0 — el encargo

1. Lee `mi-estilo/ESTILO.md` (cómo es el canal y qué le gusta al usuario) y `mi-estilo/estilo.json` (colores y
   subtítulos). Lo que ponga ahí manda sobre los valores por defecto de esta skill.
2. Mira qué hay en `raw/` (`ffprobe`: duración, resolución, si tiene audio). Si el bruto está en otro sitio, que lo
   copie a `raw/<nombre>/` (nombre en minúsculas, con guiones, sin tildes). **Nunca modifiques ni borres nada de
   `raw/`.** Busca clips hermanos (intro o cierre grabados aparte).
3. Pregunta UNA vez, todo junto y corto, solo lo que no sepas: de qué va el vídeo · acabado · qué quitar o destacar ·
   música (si tiene un archivo). Los acabados, explicados así al usuario:
   - **A · Corte limpio**: sin silencios ni tomas falsas. Lo más rápido.
   - **B · Corte con zoom** (recomendado para vídeo largo): como A, y en cada corte la cámara alterna entre el plano
     normal y uno un poco más cerrado, para que los saltos no se noten. Casi igual de rápido.
   - **C · Con gráficos**: además títulos de sección, cifras, listas y llamada a la acción animados. Tarda bastante
     más (render: ~1-3 min por minuto de vídeo en un Mac moderno; en un portátil Windows normal puede ser el doble o
     más). Si es su primer vídeo, sugiere B.
   Si no contesta algo, usa `mi-estilo/` y, si no dice nada, B. Mientras contesta, avanza con los pasos 1-2.
4. Apunta el encargo en `videos/<nombre>/BRIEF.md`.

## Paso 1 — preparar

```bash
bash $ED nuevo_video --nombre <nombre> [--zoom-cortes] [--master raw/<nombre>/<archivo con el audio bueno>] [--ritmo normal|dinamico|natural]
```

Escribe `recut.json` solo: grabación única o varias, vertical u horizontal, fps, micro en un canal, volumen bajo.
`--ritmo normal` (por defecto) quita las pausas de más de medio segundo; `dinamico` las quita todas (cortes cada pocos
segundos); `natural` solo quita tomas falsas y silencios largos. `--zoom-cortes` = acabado B (si el acabado llega
después, añade a `recut.json` `"punch": {"zooms": [1.0, 1.1], "cx": 0.5, "cy": 0.42}` antes de `flatten`; 1.15 si la
cámara es 4K).

- **Audio y vídeo por separado** (muy habitual: grabadora, micro de solapa que graba en su archivo, audio del móvil):
  `nuevo_video` toma el archivo SOLO de audio como audio bueno aunque la cámara suene más fuerte, y la cámara se
  sincroniza con él por su sonido: `bash $ED sync_offsets --project videos/<nombre>`. Exige residuo < 5 ms. Las cámaras
  derivan ~10 ppm (en 25 min es lip-sync visible): por eso se mide la deriva, no solo el desfase.
  - Si la cámara **no tiene sonido**, no se puede sincronizar sola: pregunta si hay otro archivo con su sonido; si no,
    pon a mano `"a"` (segundos de audio antes de que empiece la cámara) y compruébalo con capturas de labios.
  - Si el audio va en **varios archivos** (la grabadora parte en trozos de 2-4 GB o se paró y volvió a grabar), únelos
    antes en uno solo con ffmpeg (concat) dentro de `raw/<nombre>/` con un nombre nuevo, y usa ese como `--master`.
  - Si la **cámara** va en varios archivos, cada uno es una cámara más en `recut.json` (`sync_offsets` coloca cada uno).
- **Cámara + grabación de pantalla, o dos cámaras**: lo mismo, `sync_offsets`. Con dos cámaras, para alternar plano en
  cada corte: `"angle": "A"` / `"B"` en cada cámara de `recut.json` y `"angle_cycle": ["A", "B"]`.
- **HDR del iPhone** (el script avisa): conviértelo antes con `bash $ED hdr_to_sdr` (en Mac usa el conversor de Apple).
  Si no, se ve lavado.

## Paso 2 — transcribir y escuchar (en paralelo)

```bash
bash $ED transcribe_gemini --project videos/<nombre>                 # ~2-4 min para 20 min de audio
bash $ED verbatim_listen  --project videos/<nombre> --workers 4      # escucha literal de toda la sesión
```

Con la capa gratuita de Gemini, en vídeos largos pueden salir errores 429 (límite de peticiones): los scripts
reintentan solos; si aun así fallan, repite con `--workers 2` y sugiere activar la facturación en AI Studio.

- `analysis/review.txt`: grupos de habla numerados `[N] inicio-fin | texto` con las pausas largas marcadas.
- `analysis/verbatim.txt`: lo que se oye de verdad (repeticiones, titubeos, cuchicheos, otras voces) con su minuto.
  Whisper «limpia» los falsos arranques; esta escucha no. **Léelas las dos enteras.**
- Para ver los tiempos de cada palabra: `bash $ED ver_palabras --project videos/<nombre> --desde 30 --hasta 60`
  (con `--buscar "frase"` marca cada toma de esa frase).

## Paso 3 — el paso de criterio (el corazón de la edición): `cuts_spec.py`

Escribe `videos/<nombre>/cuts_spec.py`: la lista, en orden, de lo que SE QUEDA. Formato:

```python
C, P = "cam", "pip"
SPEC = [
    {"s": 10.69, "l": 34.86, "layout": C},   # de la palabra que empieza en 10.69 a la que empieza en 34.86
    {"g": 6, "layout": C},                   # el grupo 6 de review.txt entero
    {"g": 8, "trim_last": 2, "layout": C},   # el grupo 8 sin sus 2 últimas palabras
    {"s": 93.41, "l": 101.28, "layout": C, "end_min": 101.95},  # última frase + 0,5 s de aire al final
]
```

`s` y `l` son tiempos de INICIO de palabra sacados de `ver_palabras.py`; los bordes finos los pone el compilador.
`layout`: `C` cámara a pantalla completa, `P` pantalla completa con la cámara en una esquina (cuando habla de lo que se
ve: «aquí», «como veis», una demo).

Reglas aprendidas a base de errores:

- **Tomas repetidas: se queda la ÚLTIMA toma completa** y se cortan todos los intentos anteriores a nivel de palabra.
  Si la última está peor dicha que una anterior (se trabó, cambió una palabra), quédate con la mejor y dilo en el BRIEF.
- Se puede **coser una frase con el final de otra toma** si encaja natural («…adquirir un cliente.» + «y obtendrás más
  resultados que tu competencia.»). Comprueba que no se repite información.
- Fuera: títulos leídos en voz alta («sección uno…»), comentarios al editor («esto córtalo», «repito»), interrupciones,
  charla sobre la cámara o la batería. Si dice «censura esto», **hazlo**.
- **Leer el guion en voz baja no es una toma**: en el texto parece una frase normal. Si una toma suena rara o plana en
  `verbatim.txt`, escúchala antes de dejarla.
- Ruidos (móvil, notificación, golpe) que pisan una frase: si en 3 intentos no hay corte limpio, **fuera la frase
  entera**. Una frase de menos cuesta menos que un ruido.
- La última palabra del vídeo: pon `end_min` ~0,3-0,5 s después para que no termine cortada en seco (sin llegar a
  lo que haga después: mirar abajo, coger aire).
- Pantallas con datos privados (emails, claves API, `.env`, nombres de clientes, facturación): anótalo; en la versión
  con gráficos se tapan con una caja del color del fondo durante ese tramo.

## Paso 4 — compilar y montar

```bash
bash $ED compile_cuts --project videos/<nombre>      # → analysis/final_script.txt
bash $ED flatten      --project videos/<nombre>      # → assets/cam.mp4 + final_audio.m4a
```

En un vídeo largo `flatten` tarda: ~1-3 min en un Mac moderno, más en Windows sin aceleración. Lánzalo en segundo
plano y dilo. **Vídeo largo = lee el `cuts_spec.py` por tramos** (los primeros 5 min, luego los siguientes…) y
escríbelo entero antes de compilar; no dejes trozos sin decidir.

**Lee `analysis/final_script.txt` entero: tiene que leerse como un guion limpio.** Si no, vuelve al paso 3.

## Paso 5 — auditoría de cortes (hasta que salga limpia)

```bash
bash $ED gemini_audit --project videos/<nombre> --workers 8
bash $ED gemini_audit --project videos/<nombre> --joins 12,19 --votes 3     # repetir solo los dudosos
```

Gemini escucha 3 s alrededor de CADA corte. Por cada sospechoso: mira qué palabras lo rodean y arréglalo en
`cuts_spec.py` con un ajuste de esa entrada, vuelve a compilar, a montar y a auditar. Suelen bastar 1-3 rondas.
**Tope: 4 rondas.** En un vídeo largo cada ronda es un montaje entero; el usuario está esperando. Desde la 4.ª ronda,
audita solo los cortes que siguen marcados (`--joins …`) y, a los que resistan, aplica el arreglo seguro (`fade_out`
0,12 o quitar la frase si es prescindible) y anótalos en el BRIEF para que el usuario los escuche en la revisión.
Agrupa los arreglos de cada ronda: corrige todos los sospechosos y monta una sola vez.

| Problema | Ajuste en la entrada |
|---|---|
| Se come el final de una palabra | `"end_min": t` (un poco después, dentro del silencio siguiente) |
| Se oye el principio de la palabra siguiente | `"end_cap": t` |
| Empieza tarde / se come la primera sílaba | `"start_hard": t` |
| Borde imposible (palabra pegada a un ruido) | `"fade_out": 0.12` |
| Vuelve un trozo que habías quitado | `"no_bridge": True` en la entrada siguiente |
| Una pausa con intención que no quieres quitar | `"no_tighten": True` |

Gemini es algo aleatorio: en los dudosos usa `--votes 3` y manda la mayoría. Tras cualquier cambio de cortes los
números de corte cambian: búscalos por su minuto, no por su número.

**Revisión humana:** el usuario no es técnico: que vea el vídeo final y te diga minutos. Solo si hay muchas dudas,
`bash $ED build_reel --project videos/<nombre> --out videos/<nombre>/revision_cortes.mp4` monta todos los cortes seguidos
con un número encima para que responda por número.

## Paso 6 — acabado y entrega

**A y B · Corte limpio / corte con zoom** (B ya lleva el zoom en `cam.mp4` desde `flatten`):

```bash
bash $ED finalizar --project videos/<nombre> [--musica ruta/musica.mp3]
```

**C · Con gráficos** (necesita Node y HyperFrames: si `bash $ED preflight --con-graficos` no da OK, instálalos como dice
el final de `/instalar` y que reinicie Claude):

```bash
bash $ED graficos_base --project videos/<nombre> --claves "palabra1,palabra2"   # base: zooms suaves (+ subtítulos si se piden)
npx --yes hyperframes@latest lint videos/<nombre>/graficos                   # 0 errores
npx --yes hyperframes@latest snapshot videos/<nombre>/graficos --at 12.5     # mira fotogramas sueltos
bash $ED finalizar --project videos/<nombre> --graficos [--musica …]             # render + voz + .srt
```

- `graficos_base` escribe `graficos/index.html`: cámara y un zoom lento en tramos alternos que vuelve a su sitio en
  el corte (si `recut.json` ya tiene `punch`, sin zooms). Subtítulos quemados solo si `mi-estilo/estilo.json` lo pide o
  con `--con-subtitulos` (en vídeo largo lo normal es subir el `.srt`). Colores y fuente: `mi-estilo/estilo.json`.
- **Gráficos propios del vídeo (C)**: títulos de sección, listas, cifras que suben, llamada a la acción… se
  construyen con la skill `/hyperframes` en `graficos/extra.html`, `extra.js` (usa `tl`, la línea de tiempo) y
  `extra.css`. **No edites `index.html` a mano**: se regenera tras cada cambio de cortes y lo de `extra.*` se
  conserva. Ancla cada gráfico a la palabra que lo provoca con `analysis/palabras_finales.json` (tiempos del vídeo
  final).
- El render de HyperFrames en un Mac tarda ~1-3 min por minuto de vídeo. Lánzalo en segundo plano y dilo antes.
  Para comprobar un tramo: `npx hyperframes render videos/<nombre>/graficos --start 20 --end 30 -o /tmp/tramo.mp4`.
- `finalizar` pone la voz en los dos canales si venía por uno, la deja a −14 LUFS, mete la música por debajo
  (baja sola cuando habla), y escribe `entregas/<nombre>_vN.mp4` + `.srt` (subtítulos para YouTube). Nunca pisa una
  versión anterior. Si hay tramos de pantalla (`P`), la compone con la cámara en una esquina.

**Al entregar:**
1. Escribe `entregas/<nombre>_vN_youtube.txt` con los **capítulos** (de `analysis/guion_final.txt`, que lleva el minuto
   de cada frase: 5-10 capítulos, el primero en 00:00, títulos cortos), una **descripción** de 3-5 líneas y 3 ideas
   de **título**. Es lo que pegará en YouTube.
2. Ábrele el vídeo (`open` en Mac, `start` en Windows).
3. Dile en pocas líneas: dónde está, cuánto dura (y cuánto el bruto), qué se quitó de importante y qué revisar.

## Paso 7 — aprender

- Cada decisión del vídeo va a su `BRIEF.md` (frases quitadas y por qué, ajustes de cortes, rondas de auditoría,
  cambios pedidos).
- **Lo que el usuario pida que valga para siempre** («no me pongas subtítulos amarillos», «deja más pausas», «nunca
  quites el saludo») va en el momento a `mi-estilo/ESTILO.md` (o a `estilo.json` si es color/tamaño), con la fecha.
  El chat se olvida; ese archivo no.

## Reglas por defecto (de la agencia; el usuario puede cambiar cualquiera)

**Cortes**
- Colas ajustadas: el corte cae 30 ms después del primer silencio real tras la última palabra (`tight_tail`, ya en
  `recut.json`). Si queda más, se ve al ponente mirar el guion o la pantalla.
- En una frontera de frase o en una repetición con intención («el peso, el peso corporal») deja ~0,3 s de silencio:
  pegado del todo suena a palabra cortada.
- La «s» aspirada (andaluz, canario, latino) no es un corte malo: si Gemini marca «do-», «mese-» una y otra vez,
  escucha ese punto en el bruto; si también lo marca, es la pronunciación.

**Texto**
- Nada de comillas « »: una cita va en cursiva.
- Un rótulo dura lo que su frase (nunca un tiempo fijo) y no desaparece antes de 0,35 s tras su última palabra.
- Ningún texto puede salir cortado ni tapar la cara.
- Cifras: WhisperX alinea mal los números escritos con dígitos; comprueba a oído el momento de una cifra antes de
  anclar un gráfico a ella.

**Movimiento**
- Nada de cambios de encuadre de golpe a mitad de frase. Zooms progresivos y suaves (con aceleración y frenada),
  asentados antes del corte, y la vuelta al plano normal en el fotograma del corte.
- Zoom normal: lento (~3 s, casi imperceptible). Cuando se dice algo importante, el mismo zoom en ~1 s.
- Entradas de ≤ 400 px de recorrido, sin rebotes. Curvas: `glide` para entradas, `cam` para zooms, `soft` para lo
  que ya se ve, `exit` para salidas (ya registradas en la composición base).
- Calidad antes que cantidad: cada gráfico aporta algo, se lee entero (≥ 1,2 s) y sale. Sin relleno.

**Honestidad**
- No inventes capturas de resultados (YouTube Studio, facturación) como si fueran reales. Si se recrea algo, se dice.
- No digas que algo está arreglado si no lo has comprobado (auditoría, fotograma o escucha).

## Trucos y fallos conocidos

Lee `TRUCOS.md` (en esta misma carpeta) cuando algo no cuadre: micro con puerta de ruido, móvil vertical, OBS con
silencios dentro de palabras, cifras, renders que se cancelan solos, etc.
