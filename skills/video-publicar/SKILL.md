---
name: video-publicar
description: Sube a Instagram, Facebook, TikTok, YouTube o X un video que la persona aprobó. Úsala cuando un video esté Listo, o cuando pidan subir, programar, publicar o saber si una publicación salió.
license: MIT
---

# Publicar

Lee [comun.md](../video/references/comun.md). Publicar no se puede deshacer del todo, así que sale solo lo aprobado.

## 1. Mostrar

Entrega el video y, por cada red, una ficha: cuenta, texto completo, título, fecha y hora con zona horaria, y si tiene voz o imágenes hechas con IA. En TikTok aclara si llega a la bandeja o se publica directo.

```bash
python3 <raíz>/scripts/publicar.py cuentas
```

## 2. Preguntar

Pide un sí para ese video con esos datos y espera la respuesta en el chat. Una tarea programada no aprueba.

## 3. Registrar el sí y subir

```bash
python3 <raíz>/scripts/publicar.py aprobar <id> --archivo final.mp4 --red instagram --cuenta <id de cuenta> \
  --texto texto.md --titulo "<título>" --hora 2027-01-15T19:00:00-03:00
python3 <raíz>/scripts/publicar.py subir <id> --red instagram
```

- `--hora ahora` publica en un par de minutos.
- `--con-ia` marca el video como hecho con IA.
- `--directo` solo en TikTok, cuando su app ya pasó la auditoría.

Si cambia el archivo, el texto, la red o la hora, el script se niega. Muestra el cambio, pregunta de nuevo y registra otra aprobación. No edites los archivos de estado para saltarte esto.

Si dice que el envío anterior se cortó, revisa en Postiz si salió antes de hacer nada más: repetirlo puede publicar dos veces.

## 4. Traer el enlace

```bash
python3 <raíz>/scripts/publicar.py enlaces <id>
```

Cuando la red confirma, guarda el enlace y pasa el video a Publicado. En TikTok por bandeja, la persona termina en la app antes de 24 horas y te pasa el enlace: `estado.py mover <id> Publicado --enlace <url>`.

Copia el video a la carpeta de publicados si su clase tiene una.

## Clases que se publican a mano

Si la clase es `manual`, entrega el archivo y los textos listos para pegar, y pide el enlace cuando esté arriba.
