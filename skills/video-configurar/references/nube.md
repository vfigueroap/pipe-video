# Correr pipe-video en la nube

Todo corre en la nube menos Postiz, el asistente y las búsquedas que piden la sesión de la persona, como Facebook.

## Qué necesita el entorno

**Sitios permitidos**

| Sitio | Para qué |
|---|---|
| La dirección pública de Postiz (`*.ts.net`) | Subir y medir |
| `openaipublic.azureedge.net` | Modelos de Whisper |
| `download.pytorch.org`, `download-r2.pytorch.org` | Whisper sin los 5 GB de soporte para GPU |
| `www.youtube.com`, `www.tiktok.com` | Buscar ideas con yt-dlp |
| `api.scrapecreators.com` | TikTok e Instagram con last30days, si hay clave |

Google Drive, YouTube Analytics, npm, PyPI y GitHub suelen venir permitidos.

**Variables:** las entrega el asistente en "Conectar la nube". Incluyen un permiso para leer las estadísticas de YouTube y otro para todo Drive. Quien pueda editar el entorno puede leerlas, así que va en un entorno personal.

**Clave de Postiz:** no va como variable. En Claude, pídela con la herramienta `request_credential` para el dominio de Postiz, y se agrega sola a cada pedido. En otra app, guárdala como secreto con el nombre `POSTIZ_API_KEY`.

**Programas:** `ffmpeg`, `rclone`, Node 22.19 o posterior y Python 3.12 o posterior.

## En Claude Code

Propón un entorno personal llamado `pipe-video` con `create_environment`, sin tocar el que la persona usa para lo demás. En el script de inicio deja lo que ya hayas visto funcionar en esa sesión.

Con el sí de la persona, crea dos tareas programadas: medir cada día lo que esté pendiente y proponer ideas una vez por semana. Las tareas programadas nunca aprueban ni publican.

## En Codex, Cursor y Antigravity

Los scripts son los mismos. Agrega los sitios, las variables y los programas en la configuración de su entorno, y guarda `POSTIZ_API_KEY` como secreto. Drive funciona con `rclone` y las mismas variables. Para medir cada día usa las tareas programadas de la app, si las tiene, o pídelo a mano. Falta probarlo: anota lo que encuentres.
