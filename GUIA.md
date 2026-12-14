# Guía del Editor IA

Le das a Claude la grabación de tu vídeo tal cual y te devuelve el vídeo **sin silencios, sin «eh…» y sin las frases
que repetiste**, listo para subir a YouTube. Funciona en Mac y en Windows. No hace falta saber nada técnico: Claude te
va diciendo qué hacer en cada momento.

**Necesitas:** un Mac o un PC con Windows con 30 GB libres, Claude con plan de pago (Pro o Max) y la clave del editor
que te pasa tu consultor por privado.

**Descarga el editor:** https://github.com/aifdez/editor-ia-yta/releases/latest/download/editor-ia-yta.zip

## Primera vez (unos 30 minutos)

1. **Instala Claude** desde https://claude.com/download e inicia sesión. Trabajarás en la pestaña **Code**.
   (Windows: si te pide instalar Git, descárgalo de https://git-scm.com/download/win y pulsa «Siguiente» en todo.)
2. **Descarga el editor** (el enlace de arriba) y **descomprímelo en tu carpeta de usuario.** No en el Escritorio,
   Documentos, iCloud, OneDrive, Drive ni Dropbox: con vídeos grandes rompen la edición.
3. **Ábrela en Claude**: pestaña Code → Select folder → `editor-ia-yta`. Elige el modelo **Opus**.
4. **Escribe `/instalar`** y haz lo que te diga. Te pedirá la clave que te pasó tu consultor. En Windows solo tendrás
   que pulsar «Sí» en alguna ventana; en Mac, pegar un comando en la Terminal y poner tu contraseña. Al final, cierra
   Claude y vuelve a abrirlo.

## Cada vídeo

1. En la carpeta `editor-ia-yta/raw`, crea una carpeta con el nombre del vídeo (minúsculas y guiones, sin tildes:
   `como-conseguir-clientes`) y mete dentro tu grabación. Si grabaste el audio aparte, mete también el audio.
2. Abre una conversación nueva en Claude y escribe **`/editar`**. Te preguntará de qué va el vídeo y qué acabado
   quieres: **A** corte limpio, **B** corte con zoom (recomendado) o **C** con gráficos (tarda bastante más).
3. Espera con el ordenador **enchufado** y sin que se duerma. Un vídeo de 20 minutos tarda entre media hora y una hora.
4. El vídeo aparece en la carpeta **`entregas`**. Míralo y pide los cambios como a un editor, con el minuto:
   «en el 4:12 se come una sílaba», «quita la frase del minuto 7». Si algo lo quieres siempre, añade «apúntalo en mi
   estilo».
5. Sube a YouTube el `.mp4`, añade el `.srt` en Subtítulos y copia los capítulos y la descripción del `_youtube.txt`.

## Para que la edición salga bien

- Si te equivocas, **calla un segundo y repite la frase entera**. Claude se queda con la última versión buena.
- **Micro cerca de la boca** y el móvil en silencio.
- Si grabas el audio aparte, que **la cámara grabe también su sonido** (aunque sea malo): así se juntan solos.

## Si algo falla

Díselo a Claude con tus palabras, o pégale el mensaje de error: sabe arreglarlo. Si te quedas atascado, escribe a tu
consultor con una captura de pantalla.
