---
name: video-revisar
description: Revisa un video terminado antes de publicarlo, con mediciones y mirando cuadros. Úsala cuando un video esté En revisión, o cuando pregunten "¿está bien este video?", "¿lo puedo subir?" o pidan control de calidad.
license: MIT
---

# Revisar el video

Lee [comun.md](../video/references/comun.md). Revisa un agente que no editó el video.

1. Mide y saca cuadros:
   ```bash
   python3 <raíz>/scripts/revisar.py final.mp4 --hojas revision --redes instagram facebook
   ```
   Pon todas las redes donde se publicará: el video debe caber en cada una. Si una campaña pide menos, agrega `--maximo`. Revisa medida, códec, colores, duración, volumen, distorsión, negros, imagen congelada y silencio inicial.
2. Transcribe el video final con `editar.py transcribir` en una carpeta nueva, para comparar los subtítulos con lo que se oye.
3. Delega en el [revisor](../video/roles/revisor.md) con el video, el guion, el informe y las dos hojas.
4. Decide:

| Resultado | Qué haces |
|---|---|
| Pasa | `estado.py mover <id> "Listo"` |
| Falla | `estado.py mover <id> "Edición"` y entregas la lista al editor o animador. La respuesta trae `vueltas`, que se conserva entre sesiones |
| `vueltas` llega a 3 | Paras y le muestras a la persona qué sigue mal y qué opciones hay |

Una falla de `revisar.py` puede ser intencional, como un cuadro fijo para leer. Déjala pasar solo si explicas por qué.

Informa qué se midió, qué se miró y qué no se pudo comprobar.
