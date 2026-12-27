---
name: video-producir
description: Edita una grabación o hace un video animado completo, con subtítulos y sonido, en vertical. Úsala cuando pidan editar, cortar, animar, poner subtítulos, quitar silencios o convertir un guion en video.
license: MIT
---

# Producir el video

Lee [comun.md](../video/references/comun.md). Trabaja en una carpeta temporal del video. La grabación original no se toca.

## Si hay grabación

Delega en el [editor](../video/roles/editor.md).

1. Baja la grabación desde la carpeta de grabaciones de su clase y pasa el video a Edición.
2. Pasa la toma a vertical. Si es horizontal, mira antes un cuadro para ubicar a la persona: `0` es el borde izquierdo y `1` el derecho. Si ya es vertical, esto endereza el giro del celular:
   ```bash
   python3 <raíz>/scripts/editar.py vertical toma.mp4 toma-v.mp4 --centro 0.5
   ```
   Hazlo antes de los subtítulos: video-use no pasa de horizontal a vertical.
3. Transcribe. No necesita claves:
   ```bash
   python3 <raíz>/scripts/editar.py transcribir toma-v.mp4 --idioma es
   ```
4. Corta con `video-use`. Lee su `SKILL.md`, salta su transcripción y usa la que ya hiciste. Con `takes_packed.md` a la vista escribe `edit/edl.json`, dejando entre 0,05 y 0,2 s de aire en cada borde:
   ```bash
   V="$(python3 "<raíz>/scripts/herramientas.py" instalar video-use)"; P="$(python3 "<raíz>/scripts/herramientas.py" python video-use)"
   "$P" "$V/helpers/pack_transcripts.py" --edit-dir edit
   "$P" "$V/helpers/render.py" edit/edl.json -o final.mp4 --build-subtitles
   ```
   El guion aprobado es la estrategia de corte. Pregunta solo si vas a quitar algo que cambia el mensaje.

Para agregar animaciones sobre la grabación, hazlas con HyperFrames y ponlas en `overlays` del `edl.json`.

## Si es animado

Delega en el [animador](../video/roles/animador.md).

1. Instala `hyperframes` y lee el archivo que indica su campo `leer`. Pregunta una vez si acepta enviar datos de uso a HyperFrames; si no, corre `telemetry disable`.
2. Crea el proyecto en 1080×1920. Deja las librerías, como GSAP, dentro del proyecto: en la nube los CDN pueden estar bloqueados.
3. Voz en español sin claves:
   ```bash
   H="$(python3 "<raíz>/scripts/herramientas.py" instalar hyperframes)/node_modules/hyperframes/bin/hyperframes.mjs"
   export HYPERFRAMES_PYTHON="$(python3 "<raíz>/scripts/herramientas.py" python kokoro)"
   node "$H" tts --text-file voz.txt --voice ef_dora --lang es -o voz.wav
   ```
4. Sonidos con `earshot`. Estilos en `huashu-design`, `lemo-opuscar`, `claude-animated-shorts` o `video-shotcraft`: lee su `aviso` antes. Si algo cae, rebota o choca, usa `rapier`. Para que textos y pantallas no se vean genéricos, `anti-slop`.
   Si el video pide un sistema de producción completo, ofrece `openmontage`; si pide tomas generadas con IA y hay una GPU de 24 GB, `wan2.2`. Son opcionales: pregunta antes.
5. Corre `node "$H" check --json` y mira cuadros con `node "$H" snapshot`. Aunque diga `ok`, corrige los avisos de textos que se pisan o quedan fuera de la zona segura: en el celular se ven mal.
6. Exporta y ajusta el volumen de la mezcla, que HyperFrames no toca:
   ```bash
   node "$H" render --quality delivery -o mezcla.mp4
   python3 <raíz>/scripts/editar.py volumen mezcla.mp4 final.mp4
   ```

## Entregar

Sube `final.mp4` a la carpeta de editados con el nombre `<AAAA-MM-DD>_<clase>_<tema>_v1.mp4`, anótalo y pasa el video a revisión:

```bash
python3 <raíz>/scripts/estado.py apuntar <id> --archivo <enlace de Drive>
python3 <raíz>/scripts/estado.py mover <id> "En revisión"
```

Guarda también la lista de cortes o el proyecto. Si vuelve de la revisión, corrige lo señalado y sube `v2`.
