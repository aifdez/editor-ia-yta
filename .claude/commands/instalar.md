---
description: Primera vez — deja el ordenador listo para editar (Mac o Windows)
---

# /instalar — dejar el Editor IA listo

El usuario **no es técnico**. Haz tú todo lo que puedas y pídele solo lo que únicamente puede hacer él. Explica cada
paso en una frase sin jerga («instalo el programa que corta el vídeo», no «instalo ffmpeg»). Lanza todo con
`bash .claude/skills/editor-ia/ed …`. Lo de los gráficos (Node y HyperFrames) NO se instala aquí: solo si un día pide
el acabado C (ver al final).

## 0. ¿Mac o Windows?

Míralo tú con `uname -s` (`Darwin` = Mac; `MINGW`/`MSYS` = Windows). No se lo preguntes.

## 1. uv (lo instalas tú, sin contraseña)

uv instala Python por su cuenta (Windows no trae Python).
- Mac: `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Windows: `powershell -NoProfile -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`

## 2. El programa de vídeo (ffmpeg)

`bash .claude/skills/editor-ia/ed preflight` y mira si falta ffmpeg.

**Windows** — lo instalas tú con `bash .claude/skills/editor-ia/ed preflight --fix` (usa winget). Avísale ANTES:
«Windows te va a enseñar una ventana preguntando si permites cambios: pulsa Sí». Si al acabar sigue faltando, pídele
que **cierre Claude del todo y lo vuelva a abrir** en la misma carpeta (Windows solo ve los programas nuevos al
reiniciar) y repite. Si winget no existe (Windows muy antiguo), que instale «Instalador de aplicación» desde la
Microsoft Store.

**Mac** — necesita la contraseña del Mac, así que lo pega él en la Terminal. Mira antes si ya tiene Homebrew
(`ls /opt/homebrew/bin/brew /usr/local/bin/brew`) y dile exactamente: «Abre la Terminal (pulsa ⌘ y la barra espaciadora
a la vez, escribe Terminal y pulsa Enter) y pega esto. Te pedirá tu contraseña del Mac: al escribirla no se ve nada, es
normal; escríbela y pulsa Enter. Tarda unos minutos y escribe mucho texto: espera a que termine y dímelo.» Dale UN
solo bloque:
- sin Homebrew:
  ```
  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)" && eval "$(/opt/homebrew/bin/brew shellenv 2>/dev/null || /usr/local/bin/brew shellenv)" && echo 'eval "$(/opt/homebrew/bin/brew shellenv 2>/dev/null || /usr/local/bin/brew shellenv)"' >> ~/.zprofile && brew install ffmpeg
  ```
- con Homebrew: `brew install ffmpeg`

## 3. Las herramientas de transcripción (lo haces tú)

`bash .claude/skills/editor-ia/ed preflight --fix` crea el entorno de Python con WhisperX (5-15 min, descarga ~2 GB:
avísale de que es normal que tarde). En Windows también activa el modo UTF-8.

## 4. Clave de Gemini

Gemini transcribe la grabación y escucha cada corte. La clave la paga YTA y **se la ha pasado su consultor por
privado** (WhatsApp, email o la plataforma del programa). Si `preflight` ya dice «clave de Gemini: funciona» (venía en
el zip), sáltate este paso.
- Pídele que la pegue en el chat: «Tu consultor te ha pasado una clave para el editor (un texto largo, empieza por
  AIza o por AQ). Pégala aquí.» Escríbela en `.env` (copia `.env.example` si no existe) tras `GEMINI_API_KEY=`, y
  nunca la repitas en tus mensajes.
- Si no la tiene: que se la pida a su consultor; mientras tanto puedes seguir con el resto de la instalación.
- Si Google la rechaza: que escriba a su consultor (puede estar mal copiada o desactivada).
- Solo si prefiere usar una suya: https://aistudio.google.com/apikey → Create API key.

## 5. Comprobación final y reinicio

`bash .claude/skills/editor-ia/ed preflight` hasta que diga **LISTO PARA EDITAR**. Pídele que **cierre Claude y lo
vuelva a abrir** en la misma carpeta. Luego: `/estilo` (opcional) y `/editar` con su primera grabación.

## Si un día quiere el acabado C (con gráficos)

Hace falta Node y HyperFrames. Windows: `bash .claude/skills/editor-ia/ed preflight --fix --con-graficos` (otra
ventana de «Sí»). Mac: que pegue `brew install node` en la Terminal y luego tú `… preflight --fix --con-graficos`.
Después, reiniciar Claude para que cargue las herramientas de gráficos.
