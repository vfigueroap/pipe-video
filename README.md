# pipe-video

Lleva un video corto desde la idea hasta sus estadísticas. Busca qué funciona en tu nicho, escribe hooks y guion, edita tu grabación o hace uno animado, lo revisa, lo sube cuando dices que sí y aprende de los resultados.

Funciona con TikTok, Instagram, YouTube, Facebook y X, desde Claude Code, Codex, Cursor o Antigravity.

## Instalar

| App | Orden | Estado |
|---|---|---|
| Claude Code | `/plugin marketplace add vfigueroap/pipe-video` y luego `/plugin install pipe-video@pipe-video` | Probado con una copia local |
| Codex | `codex plugin marketplace add vfigueroap/pipe-video` y luego `codex plugin add pipe-video@pipe-video` | Instalación probada con Codex 0.180.0 |
| Antigravity | `agy plugin install https://github.com/vfigueroap/pipe-video` | Sin probar |
| Cursor | `npx plugins add vfigueroap/pipe-video` | Sin probar |

Necesitas Python 3.12, Node 22.19 y FFmpeg, o versiones posteriores. Lo demás se instala solo cuando un video lo pide.

## Empezar

1. Di **"configura pipe-video"**. Te pregunta qué clases de video haces y en qué carpeta de Drive va cada una, y lo recuerda.
2. Di **"busca ideas"** o **"edita la grabación que subí a Drive"**.
3. Cuando quieras publicar desde aquí, abre el asistente en el equipo donde vivirá Postiz:

   ```bash
   git clone https://github.com/vfigueroap/pipe-video
   python3 pipe-video/scripts/asistente.py
   ```

   Se abre una ventana que instala Postiz, crea tu usuario, te guía para crear la app de cada red y te pide cada clave en su casilla. Puedes cerrarla y seguir otro día.

   Al terminar, copia `~/.pipe-video/postiz/.env` a un lugar privado. Ahí está la clave de la base de datos de Postiz.

## El recorrido

| Estado | Quién | Qué pasa |
|---|---|---|
| Propuesta | Tú | Eliges entre las ideas, cada una con su evidencia |
| Idea | Agente | Escribe 3 a 5 hooks, el guion y los textos de cada red |
| Con guion | Tú | Lo apruebas |
| Para grabar | Tú | Grabas. Los videos animados se saltan este paso |
| Rodaje, Edición | Agente | Edita o anima |
| En revisión | Otro agente | Mide, mira y devuelve lo que esté mal |
| Listo | Tú | Ves el video, el texto, la red y la hora, y dices sí o no |
| Publicado | Agente | Mide en los días 1, 3, 7 y 28 |

Nada se publica sin tu sí para ese video y esa cuenta. Puedes subirlo a varias cuentas de la misma red y elegir la portada en Instagram y YouTube. Si después cambia el archivo, el texto, la portada o la hora, te pregunta de nuevo. Un video que no cabe en la duración de una red no se puede aprobar para ella. Una clase de video se puede dejar en publicación manual.

## Dónde corre

En la nube: ideas, guiones, transcripción, edición, animación, revisión, subida y métricas.

En tu equipo: Postiz, el asistente de claves y las búsquedas que piden tu sesión, como Facebook. Debe estar encendido a la hora de publicar.

Los videos y la memoria viven en tu Google Drive. Los de más de 7 MB pasan con `rclone`, porque el conector de Drive no los acepta.

## Qué estadísticas llegan solas

| Red | Sola | Con una captura o CSV tuyo |
|---|---|---|
| YouTube | Vistas, % medio visto, curva de retención, vistas completas | |
| Instagram | Vistas, alcance, guardados, tiempo medio, % que se va antes de 3 s | Vistas completas |
| TikTok | Vistas, me gusta, comentarios, compartidos | Tiempo medio, vistas completas, retención al segundo 3 |
| Facebook | Vistas y reacciones | Tiempo medio |
| X | Impresiones, guardados, reposts | Retención |

Hasta que TikTok audite tu app, los videos llegan a la bandeja de TikTok y los publicas desde ahí.

## Seguridad

Las claves viven en un archivo privado de tu equipo y se escriben solo en la ventana del asistente. Los permisos de tus redes quedan cifrados en Postiz.

Con la dirección gratis de Tailscale (`ts.net`), Postiz guarda tu sesión de una forma menos protegida, porque los navegadores rechazan la normal. Si usas un dominio propio, quita `NOT_SECURED` de `infra/postiz/docker-compose.override.yml`.

## Repos que usa

Cada uno está en `herramientas.json` con su dirección, su licencia y una versión fija. Di **"busca actualizaciones de los repos"** para ver qué cambió. Se aplica solo lo que elijas, y si la prueba de la versión nueva falla, sigue la anterior.

**Se usan casi siempre**

| Repo | Para qué | Licencia |
|---|---|---|
| [ffmpeg](https://github.com/FFmpeg/FFmpeg) | Corta, une, mide y exporta video. | LGPL-2.1+ / GPL |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | Lee datos, subtítulos y videos públicos de YouTube, TikTok y otras redes. | Unlicense |
| [whisper](https://github.com/openai/whisper) | Transcribe con tiempo por palabra, sin claves. | MIT |
| [last30days](https://github.com/mvanhorn/last30days-skill) | Busca qué se habló de un tema en los últimos 30 días. | MIT |
| [agent-reach](https://github.com/Panniantong/Agent-Reach) | Busca en Facebook, Instagram, X y YouTube con tu propia sesión. | MIT |
| [instagram-agent](https://github.com/Jakeschincariol/instagram-agent-skill) | 26 fórmulas de hook, puntaje de hooks y revisión de textos. | MIT |
| [humanizer](https://github.com/blader/humanizer) | Quita el tono de máquina a guiones y textos. | MIT |
| [video-use](https://github.com/browser-use/video-use) | Corta grabaciones a partir de la transcripción y pone subtítulos. | MIT |
| [hyperframes](https://github.com/heygen-com/hyperframes) | Anima con HTML y exporta MP4. | Apache-2.0 |
| [kokoro](https://github.com/thewh1teagle/kokoro-onnx) | Voz local en español para HyperFrames. | MIT |
| [postiz](https://github.com/gitroomhq/postiz-app) | Conecta las redes, programa y publica. Vive en tu PC. | AGPL-3.0 |
| [postiz-compose](https://github.com/gitroomhq/postiz-docker-compose) | Archivos de Docker oficiales de Postiz. | AGPL-3.0 |
| [postiz-cli](https://github.com/gitroomhq/postiz-agent) | Le da órdenes a Postiz desde la nube o tu PC. | AGPL-3.0 |

**Según el video**

| Repo | Para qué | Licencia |
|---|---|---|
| [rea-video](https://github.com/JuneYaooo/rea-video) | Desarma un video de referencia toma por toma. | Apache-2.0 |
| [earshot](https://github.com/Leonxlnx/earshot) | Crea efectos de sonido. | MIT |
| [huashu-design](https://github.com/alchaincyf/huashu-design) | Diseño y animación en HTML con estilo editorial. | MIT |
| [claude-animated-shorts](https://github.com/mromidev/claude-animated-shorts) | Historias verticales con personajes 2D en un mundo 3D. | MIT |
| [video-shotcraft](https://github.com/Vincentwei1021/video-shotcraft) | Recetas de tomas para promocionar productos. | Apache-2.0 |
| [lemo-opuscar](https://github.com/lemomo-ai/lemo-opuscar) | 99 estilos de cine dibujados con código. | MIT + CC BY-NC |
| [rapier](https://github.com/dimforge/rapier) | Física que da el mismo resultado en cada render. | Apache-2.0 |
| [anti-slop](https://github.com/miqdadbadjuber/anti-slop) | Reglas para que textos y pantallas no parezcan genéricos. | MIT |

**Opcionales**

| Repo | Para qué | Licencia |
|---|---|---|
| [openmontage](https://github.com/OpenMontageInc/OpenMontage) | Sistema completo de producción. Se ejecuta aparte. | AGPL-3.0 |
| [wan2.2](https://github.com/Wan-Video/Wan2.2) | Genera video con IA. | Apache-2.0 |

**Para descubrir otras**

| Repo | Para qué | Licencia |
|---|---|---|
| [awesome-video-skills](https://github.com/zhuyansen/awesome-claude-video-skills) | Lista para descubrir herramientas nuevas. | CC0-1.0 |

Los repos se instalan aparte y conservan su licencia. pipe-video no copia su código. Remotion, que usan claude-animated-shorts y video-shotcraft, pide licencia paga a empresas de más de 3 personas.

## Qué está probado

**Sí:** instalar las herramientas en la nube, buscar en YouTube y TikTok, transcribir en español, editar una toma con pausas, animar con voz, y revisar. Con un Postiz real y cuentas ficticias: entrar con la dirección de Tailscale, programar en las cinco redes, con portada y a dos cuentas de Instagram, no repetir un envío y anularlo.

**Falta:** publicar en redes reales, mover videos grandes con un permiso real de Drive, instalar Postiz desde el asistente en Windows y Mac, la aprobación de las apps de Meta y TikTok, leer estadísticas reales, y la nube de Codex y Cursor.

## Desarrollo

Las pruebas corren en Linux, Windows y Mac con cada cambio. Para correrlas en tu equipo necesitas FFmpeg y Node:

```bash
python3 -m unittest discover -s tests
claude plugin validate .
```

Los scripts usan solo la biblioteca estándar de Python. Licencia MIT.
