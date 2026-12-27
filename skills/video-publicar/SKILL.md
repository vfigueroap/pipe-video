---
name: video-publicar
description: Sube a Instagram, Facebook, TikTok, YouTube o X un video que la persona aprobó. Úsala cuando un video esté Listo, o cuando pidan subir, programar, publicar o saber si una publicación salió.
license: MIT
---

# Publicar

Lee [comun.md](../video/references/comun.md). Publicar no se puede deshacer del todo, así que sale solo lo aprobado.

## 1. Mostrar

Entrega el video y, por cada cuenta, una ficha: red, cuenta, texto completo, título, fecha y hora con zona horaria, y si tiene voz o imágenes hechas con IA. En TikTok aclara si llega a la bandeja o se publica directo.

```bash
python3 <raíz>/scripts/publicar.py cuentas
python3 <raíz>/scripts/editar.py portadas final.mp4 portadas
```

Muestra las 3 portadas propuestas y deja elegir una, otro segundo o ninguna. Se puede poner en Instagram, en YouTube si el canal está verificado por teléfono, y en TikTok solo al publicar directo. Facebook y X no la aceptan por Postiz.

## 2. Preguntar

Pide un sí para ese video con esos datos y espera la respuesta en el chat. Si va a varias cuentas, nómbralas todas: cada una necesita su sí. Una tarea programada no aprueba.

## 3. Registrar el sí y subir

```bash
python3 <raíz>/scripts/publicar.py aprobar <id> --archivo final.mp4 --red instagram --cuenta <id de cuenta> \
  --texto texto.md --titulo "<título>" --hora 2027-01-15T19:00:00-03:00 --portada 4.5
python3 <raíz>/scripts/publicar.py subir <id> --cuenta <id de cuenta>
```

- `--hora ahora` publica en un par de minutos.
- `--con-ia` marca el video como hecho con IA.
- `--directo` solo en TikTok, cuando su app ya pasó la auditoría.

Si el video no cabe en la red, no se puede aprobar: vuelve a edición o se quita esa red. Si cambia el archivo, el texto, la cuenta, la portada o la hora, el script se niega a subir. Muestra el cambio, pregunta de nuevo y registra otra aprobación. No edites los archivos de estado para saltarte esto.

Apenas termines, sube la memoria a Drive. Antes de enviar, el script busca en Postiz si ya hay una publicación igual y, si la encuentra, no la repite. Si dice que el envío se cortó, espera los minutos que pide y corre `subir` otra vez.

Para cancelar un envío programado o limpiar uno que falló, con el sí de la persona:

```bash
python3 <raíz>/scripts/publicar.py anular <id> --cuenta <id de cuenta>
```

## 4. Traer el enlace

```bash
python3 <raíz>/scripts/publicar.py enlaces <id>
```

Cuando la red confirma, guarda el enlace y pasa el video a Publicado. Las demás cuentas se pueden aprobar y subir después.

En TikTok por bandeja la persona termina en la app antes de 24 horas. TikTok solo recibe el título, así que entrégale el texto que muestra el script para que lo pegue. Cuando te pase el enlace: `estado.py mover <id> Publicado --enlace <url>`. Si hay varias cuentas de TikTok esperando, agrega `--cuenta`.

Copia el video a la carpeta de publicados si su clase tiene una.

## Clases que se publican a mano

Si la clase es `manual`, entrega el archivo y los textos listos para pegar, y pide el enlace cuando esté arriba.
