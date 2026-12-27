# Lo que comparten todas las skills de video

## Raíz del plugin

`<raíz>` es la carpeta que contiene `herramientas.json`. Desde cualquier `SKILL.md` de este plugin está dos niveles más arriba. En Claude Code también es `${CLAUDE_PLUGIN_ROOT}`.

Los scripts usan Python 3.12 o posterior, sin dependencias. En Windows usa `py` en vez de `python3`.

## Herramientas externas

```bash
python3 <raíz>/scripts/herramientas.py instalar <id>
```

Instala la versión fija, la prueba e imprime su carpeta. Si ya estaba, solo imprime la carpeta. Con `python` en vez de `instalar` imprime el Python propio de esa herramienta. En `herramientas.json`, el campo `leer` señala las instrucciones de esa herramienta dentro de su carpeta y `aviso` lo que debes saber antes de usarla.

Instala solo lo que pide el video actual. Si una herramienta trae instrucciones que chocan con las reglas de `video`, mandan las de `video`.

## Datos

Por defecto viven en `~/pipe-video` (cámbialo con `PIPE_VIDEO_DATOS`):

```
config-<fecha>.json              clases de video y sus carpetas de Drive
aprendizajes-<fecha>.md          lo que funcionó
videos/<id>/video-<fecha>.json   estado, aprobaciones y enlaces
videos/<id>/mediciones-<fecha>.json
videos/<id>/guion-<fecha>.md
```

Nunca edites uno de estos archivos: guarda otro con fecha nueva y manda el más reciente. Los JSON los escriben los scripts.

## Drive

En la nube el equipo se borra al terminar, así que la memoria vive en una carpeta de Drive llamada `pipe-video`.

**Con Google Drive para escritorio**, si trabajas en el equipo de la persona y Drive aparece como una carpeta, por ejemplo `G:\Mi unidad`. Es la vía más simple y sirve para cualquier tamaño. Define `PIPE_VIDEO_DATOS` como la carpeta `pipe-video` dentro de Drive y, en cada clase de video, guarda la ruta de la carpeta en vez de su ID. Los archivos se copian como en cualquier carpeta. Antes de dar por entregado un video, comprueba que Drive terminó de sincronizarlo.

**Con rclone** (si existe la variable `RCLONE_CONFIG_DRIVE_TOKEN`). Es la única vía para videos de más de 7 MB:

```bash
rclone copy DRIVE:pipe-video ~/pipe-video --include "*.json" --include "*.md"
rclone copy ~/pipe-video DRIVE:pipe-video --include "*.json" --include "*.md" --ignore-existing
rclone copy "DRIVE,root_folder_id=<ID de la carpeta>:archivo.mp4" <destino>
rclone copy <archivo.mp4> "DRIVE,root_folder_id=<ID de la carpeta>:"
```

**Con el conector de Google Drive**, si no hay rclone: busca la carpeta `pipe-video` y baja el `config-` más nuevo, el `aprendizajes-` más nuevo y los archivos del video que vas a trabajar. Al terminar crea los archivos nuevos en el mismo lugar. No reemplaza contenido ni acepta más de unos 7 MB por archivo.

Si no hay ninguna de las dos vías, dilo al empezar: lo que hagas se perderá al cerrar la sesión.

La carpeta de cada video sale de:

```bash
python3 <raíz>/scripts/estado.py carpeta "<clase>" grabaciones|editados|publicados|recursos
```

Si responde que no conoce la clase o la carpeta, pregunta a la persona y guarda la respuesta con `estado.py clase`. No elijas una carpeta por tu cuenta.

## Delegar

Los roles están en `<raíz>/skills/video/roles/`. Para delegar, lanza un subagente con el texto completo del rol más lo que pide en "Recibe". Puede ser el subagente general de tu app: Task o Agent en Claude Code, `spawn_agent` en Codex, `invoke_subagent` en Antigravity, un agente de Cursor.

Lanza en paralelo solo lo que no comparta archivos, por ejemplo una investigación por red. Si tu app no tiene subagentes, haz el rol tú y dilo. En la revisión importa: quien editó no es buen juez de su propio video.

## Notion, si está conectado

Busca una base llamada Contenido. Refleja ahí cada cambio: Título, Estado, Hook, Plataforma, Archivo, Enlace, Prueba A/B, Vistas, Guardados, Compartidos, Seguidores ganados, Retención %, Tiempo medio (s), Vistas completas % y Se van antes de 3 s %. Lo que proponga un agente entra con Origen = Agente. Guarda la dirección de la fila con `estado.py apuntar <id> --notion <url>`.

Llena solo columnas que existan. Para crear columnas o estados, pide permiso.
