# pipe-video: plugin de videos de punta a punta

## Contexto

El repo `vfigueroap/pipe-video` está vacío. Quieres un plugin para Claude Code, Codex, Antigravity y Cursor que cubra todo el ciclo: buscar ideas, escribir guiones y hooks, producir (editar grabaciones o animar), revisar, subir y aprender de las estadísticas. Debe apoyarse en repos que ya funcionan y correr lo máximo posible en la nube.

**Tus decisiones**

| Tema | Decisión |
|---|---|
| Armado | Director liviano: el plugin trae el flujo; cada repo se instala cuando hace falta |
| Repos | Con su dirección registrada y un comando que busca y aplica actualizaciones |
| Publicar | Sube el plugin, solo con tu sí a cada video |
| Conexión a redes | Postiz en tu HP, con asistente paso a paso y ventana para subir las claves |
| Estado | Archivos simples, público; Notion opcional |
| Dónde corre | Nube siempre que se pueda |
| Archivos | Google Drive; pregunta qué carpetas usar y recuerda qué clase de video va en cada una |

Descartado: partir de OpenMontage (te obliga a AGPL-3.0 y su página no nombra Antigravity) y copiar todo adentro (mezcla licencias y se desactualiza).

## Límites comprobados que mandan en el diseño

1. **Retención: no todas las redes la entregan.** Leí el código de Postiz:

| Red | Automático | Retención y vistas completas |
|---|---|---|
| Instagram Reels | vistas, alcance, guardados, compartidos | tiempo medio y % que salta en 3 s, vía Postiz. Completas: solo estimado |
| YouTube | vistas, likes, comentarios | Postiz solo da el promedio del canal. Uso YouTube Analytics directo: curva por video |
| TikTok | vistas, likes, comentarios, compartidos | No llega por Postiz: me pasas captura o CSV |
| Facebook | vistas, reproducciones, reacciones | Igual: captura o CSV |
| X | impresiones, likes, guardados | Igual: captura o CSV |

2. **TikTok deja en privado lo que suba una app sin auditar.** Se usa el modo `UPLOAD` de Postiz: el video llega a tu bandeja de TikTok y lo terminas ahí en menos de 24 h. Al pasar la auditoría se cambia a publicación directa.
3. **Google en modo "Testing" vence el permiso a los 7 días.** El asistente te guía a dejar la app "In production" y volver a autorizar.
4. **El conector de Drive sube archivos, pero no puede reemplazar el contenido de uno existente.** La memoria se guarda en archivos con fecha y manda el más nuevo; queda historial gratis.
5. **Tu entorno de nube bloquea hoy** TikTok, YouTube, X y los modelos de Whisper. Sí permite las APIs de Google, npm y PyPI.
6. **El paquete `agent-reach` de PyPI y el `earshot` de PyPI son de otras personas.** El registro usa solo la dirección oficial.

## Diseño

```
pipe-video/  (MIT)
├─ plugin.json                         estándar Agent Plugins (Codex, Cursor)
├─ .claude-plugin/ .codex-plugin/ .cursor-plugin/ .antigravity-plugin/ .agents/plugins/
├─ herramientas.json                   registro de repos
├─ skills/
│   ├─ video/              director: mira el estado y hace el paso que sigue
│   │   └─ roles/          investigador, guionista, editor, animador, revisor, analista
│   ├─ video-configurar/   asistente y memoria de carpetas
│   ├─ video-ideas/  video-guion/  video-producir/  video-revisar/
│   ├─ video-publicar/  video-metricas/
│   └─ video-actualizar/   busca y aplica novedades de los repos
├─ scripts/   estado.py  herramientas.py  asistente.py  revisar.py  publicar.py  metricas.py
├─ infra/postiz/           configuración para el HP
└─ tests/
```

- **Agentes en las 4 apps:** el estándar común solo transporta skills y MCP, no agentes. Por eso cada rol es un archivo de texto que el director entrega al subagente propio de cada app; si no hay, lo ejecuta en línea.
- **Scripts:** Python sin dependencias. No se agrega servidor MCP propio.
- **Manifiestos:** sigo el patrón de tus plugins `no-skill-issue` y `brag`, más `.antigravity-plugin/` como en `superpowers`.

### Dónde corre cada cosa

| Nube | Tu HP |
|---|---|
| Ideas, guiones, transcripción, edición, animación, revisión, subida (le habla a Postiz), métricas, tareas programadas | Postiz y su base de datos; asistente de claves; búsquedas que exigen tu sesión iniciada (Facebook) |

Postiz queda visible por Tailscale Funnel en la raíz `/`, junto a tu ruta `/webhook` de n8n. Falta probar esa convivencia en el HP. Codex y Cursor usan los mismos scripts en su nube; para Drive fuera de Claude se usa `rclone`.

### Memoria de carpetas

`config-<fecha>.json` en tu Drive, sin claves. Por cada clase de video guarda descripción, ejemplos y la carpeta de grabaciones, editados, publicados y recursos.

- Al configurar, propone las que ya tienes: **Creación de contenido** (1 Grabaciones, 2 Editados, 3 Recursos) y **Clipping** (1 Fuentes, 2 Clips editados, 3 Publicados, 4 Recursos). Tú confirmas o cambias.
- Video nuevo: si la clase está clara, usa esa carpeta y te lo dice. Si hay duda, pregunta y lo recuerda.
- Si corriges, actualiza la regla.
- **Clipping queda en publicación manual**, porque su guía dice que publicar lo haces siempre tú y solo pediste cambiar Ciclo de contenido.

### El ciclo

Usa tus mismos estados de Notion: Propuesta, Idea, Con guion, Para grabar, Rodaje, Edición, En revisión, Listo, Publicado, Archivado. Un video animado salta de Con guion a Edición.

1. **Ideas:** compara contra la mediana de cada cuenta, no por vistas totales. Guarda enlace y evidencia.
2. **Guion:** 3 a 5 hooks, guion, texto en pantalla, versión por red y una sola variable a probar.
3. **Producir**
   - *Grabado:* Whisper con tiempos por palabra → video-use corta silencios y errores → subtítulos → 1080×1920. video-use no convierte horizontal a vertical, así que ese recorte lo agrega el plugin con FFmpeg.
   - *Animado:* HyperFrames, con voz local y sonidos de earshot.
4. **Revisar:** otro agente, no el que editó. Medidas con `revisar.py` (tamaño, duración, volumen, cuadros negros o congelados) y miradas (hook, subtítulos contra audio, cortes). Máximo 3 vueltas.
5. **Tu sí:** ves video, texto, red y hora. La aprobación queda atada a la huella del archivo y a esos datos; si algo cambia, `publicar.py` se niega y pregunta de nuevo.
6. **Publicar:** CLI de Postiz. Guarda el enlace.
7. **Métricas:** al día 1, 3, 7 y 28. Aplica tu regla de "Cómo leer las métricas" (hook, desarrollo o llamada a la acción) y escribe `aprendizajes.md`, que leen Ideas y Guion. Con menos de 30 videos, lo llama pista.

### Asistente (`video-configurar`)

Ventana web local en el HP (`127.0.0.1`, con llave de un solo uso). Avanza una cosa a la vez y retoma donde quedaste:

1. Revisa Docker, memoria (Postiz recomienda 8 GB, mínimo 2) y Tailscale.
2. Instala Postiz con claves aleatorias, tokens cifrados (por defecto quedan en texto plano) y registro cerrado tras crear tu usuario.
3. Google, Meta, X y TikTok, en ese orden: botón al sitio, valores exactos para copiar, casilla para pegar la clave y prueba real.
4. Conecta cuentas y verifica cada una.

Las claves van a un archivo privado del HP. Nunca al chat, a Drive ni a git. En la nube, la llave de Postiz se pide con el formulario seguro de Claude.

### Registro de repos

Cada fila de `herramientas.json` lleva dirección, versión y commit fijos, licencia, función, dónde corre, sitios que necesita, claves, instalación y prueba.

| Uso | Repos |
|---|---|
| Base | [FFmpeg](https://github.com/FFmpeg/FFmpeg), [yt-dlp](https://github.com/yt-dlp/yt-dlp), [whisper](https://github.com/openai/whisper), [last30days](https://github.com/mvanhorn/last30days-skill), [Agent-Reach](https://github.com/Panniantong/Agent-Reach), [instagram-agent](https://github.com/Jakeschincariol/instagram-agent-skill), [humanizer](https://github.com/blader/humanizer), [video-use](https://github.com/browser-use/video-use), [HyperFrames](https://github.com/heygen-com/hyperframes), [Postiz](https://github.com/gitroomhq/postiz-app) y su [CLI](https://github.com/gitroomhq/postiz-agent) |
| Según el video | [rea-video](https://github.com/JuneYaooo/rea-video) (analizar referentes), [earshot](https://github.com/Leonxlnx/earshot) (sonidos), [huashu-design](https://github.com/alchaincyf/huashu-design), [claude-animated-shorts](https://github.com/mromidev/claude-animated-shorts), [video-shotcraft](https://github.com/Vincentwei1021/video-shotcraft), [lemo-opuscar](https://github.com/lemomo-ai/lemo-opuscar), [rapier](https://github.com/dimforge/rapier) (física), [anti-slop](https://github.com/miqdadbadjuber/anti-slop) (textos y pantallas) |
| Opcional con aviso | [OpenMontage](https://github.com/OpenMontageInc/OpenMontage) (AGPL, se ejecuta aparte), [Wan2.2](https://github.com/Wan-Video/Wan2.2) (pide GPU de 24 GB o más) |
| Catálogo | [awesome-claude-video-skills](https://github.com/zhuyansen/awesome-claude-video-skills): es una lista; sirve para descubrir piezas nuevas |

Avisos de licencia: las guías de lemo-opuscar se usan pero no se copian al plugin; Remotion (que usan video-shotcraft y claude-animated-shorts) pide pago a empresas de más de 3 personas.

### Comando `video-actualizar`

1. Compara cada versión fija con la última publicada.
2. Te muestra qué cambió, si cambió la licencia y si te conviene.
3. Instala la nueva al lado de la actual y corre su prueba.
4. Si pasa y dices que sí, cambia la versión fija, sube la versión del plugin y hace commit. Si falla, sigue la anterior.

## Orden de trabajo

Cada fase termina con pruebas, commit y push a `claude/dreamy-fermi-162f0y`. No abro pull request sin que lo pidas.

0. **Documento y pruebas de humo**
   - Editar el doc [Ciclo de contenido](https://claude.ai/artifact/FMWS93dbe5BSuHwTYU49nA): en Listo, sube el agente con tu sí; "Nada se publica sin tu sí"; carpetas y Postiz. El aviso de Discord seguirá diciendo "Publicar lo haces tú" hasta cambiarlo en n8n.
   - Guardar el diseño en `docs/superpowers/specs/2026-12-27-pipe-video-design.md`.
   - Proponerte un entorno de nube personal `pipe-video` con los sitios necesarios, sin tocar tu Default. Aparecerá una tarjeta para aprobar.
   - Probar: instalar repos de terceros en la nube, subir y bajar un video grande de Drive, Whisper en CPU, un render de HyperFrames y video-use con la transcripción de Whisper.
1. **Base:** manifiestos, `herramientas.json`, `video-actualizar`, estado, memoria de carpetas y director.
2. **Ideas y guion.**
3. **Producir y revisar**, ruta grabada y ruta animada.
4. **Asistente, Postiz y publicar.**
5. **Métricas y aprendizaje**, tareas programadas y columnas nuevas en tu base Contenido (retención, tiempo medio, completas y la opción X), con tu sí.

Si una prueba de humo falla, te digo cuál y qué cambia antes de seguir.

## Verificación

- **Automática:** `python3 -m unittest`: aprobación que se anula si cambia el archivo, texto, red u hora; elección de carpeta clara y dudosa; configuración más nueva; actualización que falla y no cambia nada; conversión Whisper → video-use; mismo nombre y versión en todos los manifiestos.
- **Plugin:** `claude plugin validate .` e instalación local en Claude Code.
- **Punta a punta en la nube:** clip sintético con silencios → corte → 1080×1920 → informe de revisión → publicación contra un Postiz simulado. Miro los cuadros del resultado.
- **Contigo:** asistente en el HP, conexión de cuentas y una primera subida real como borrador o privada.

**No podré comprobar solo:** la instalación en Codex, Cursor y Antigravity, tu HP, las aprobaciones de Meta y TikTok, y si YouTube o TikTok bloquean las descargas desde la nube. Lo marcaré como "sin probar" en el README hasta que haya evidencia.

## Fuera de esta versión

Responder comentarios, anuncios pagados, panel web propio, LinkedIn y generar video con GPU. Se agregan si los pides.
