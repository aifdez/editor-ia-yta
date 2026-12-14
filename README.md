# Editor IA · YTA Consulting

Edita tus vídeos largos de YouTube hablando con Claude. Le das la grabación tal cual (cámara, móvil o cámara +
pantalla) y te devuelve el vídeo limpio: **sin silencios, sin «eh…» y sin las frases que repetiste**, con la voz al
volumen de YouTube, los subtítulos y los capítulos listos para subir. Si quieres, también con **zoom en los cortes**
o con **gráficos**.

Es el mismo sistema de edición que usa la agencia YTA Consulting con sus clientes, preparado para que lo uses tú en tu
ordenador, **Mac o Windows**, sin saber nada técnico.

> **Empieza por la guía:** [`GUIA.md`](GUIA.md)

## En tres pasos

0. **Descarga:** [editor-ia-yta.zip](https://github.com/aifdez/editor-ia-yta/releases/latest/download/editor-ia-yta.zip) (o el botón verde *Code* → *Download ZIP*).
1. Descomprime la carpeta en tu carpeta de usuario (no en el Escritorio, Documentos, iCloud, OneDrive, Drive ni
   Dropbox) y ábrela en Claude (pestaña **Code** → **Select folder**).
2. Escribe **`/instalar`** y sigue lo que te diga.
3. Mete tu grabación en `raw/nombre-del-video/` y escribe **`/editar`**.

## Comandos

| Comando | Qué hace |
|---|---|
| `/instalar` | Deja el ordenador listo y lo comprueba (una vez) |
| `/estilo` | Guarda cómo te gustan tus vídeos (opcional) |
| `/editar` | Edita una grabación hasta el vídeo final |

## Carpetas

- `raw/` → tus grabaciones, una carpeta por vídeo. Nunca se tocan.
- `entregas/` → los vídeos terminados, con sus subtítulos y su texto para YouTube.
- `mi-estilo/` → cómo te gustan los vídeos. Claude obedece lo que pone ahí.
- `videos/` → el taller de Claude (puedes ignorarlo).

## Qué hace por dentro

```
tu grabación ─▶ Gemini la escucha tal cual (con cada repetición y titubeo)
             ─▶ Claude decide qué se queda (la última toma buena de cada frase)
             ─▶ se corta palabra a palabra
             ─▶ Gemini escucha CADA corte; lo que suene raro se arregla
             ─▶ vídeo final + subtítulos + capítulos
```
