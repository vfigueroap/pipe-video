---
name: video-configurar
description: Prepara pipe-video paso a paso. Úsala la primera vez, cuando falten carpetas de Drive, claves o cuentas conectadas, cuando pidan instalar Postiz o conectar Instagram, Facebook, TikTok, YouTube o X, o cuando quieran correr todo en la nube.
license: MIT
---

# Configurar pipe-video

Lee [comun.md](../video/references/comun.md). Haz una cosa a la vez y comprueba cada una antes de seguir. La persona puede parar cuando quiera: con el paso 1 ya puede hacer videos; los demás sirven para publicar y medir.

## 1. Carpetas de Drive

Busca en Drive carpetas que parezcan de video y propón un reparto. Pregunta:

- Qué clases de video hace o quiere hacer, y para quién.
- Qué carpeta usa cada clase para grabaciones, editados, publicados y recursos.
- Si esa clase la sube el agente con su sí (`con_si`) o la persona a mano (`manual`).

Guarda cada clase:

```bash
python3 <raíz>/scripts/estado.py clase "Educativo" --descripcion "Hablo a cámara, consejos para emprendedores" \
  --publicar con_si --grabaciones ID --editados ID --publicados ID --recursos ID
```

Repite el resumen a la persona. Si te corrige, corre la misma orden con lo que cambió: lo demás se conserva. Cuando un video nuevo muestre algo que la descripción no decía, agrégalo con `--ejemplo`.

Crea la carpeta `pipe-video` en Drive si no existe y sube la memoria.

## 2. Postiz y las cuentas

Postiz vive en un equipo de la persona que quede encendido. Ahí se corre:

```bash
python3 <raíz>/scripts/asistente.py
```

Se abre una ventana que la lleva de la mano: revisa el equipo, instala Postiz, crea su usuario, publica la dirección, guía la creación de la app de cada red y pide cada clave en su casilla.

- Si tu sesión está en ese equipo o conectada a él, ábrelo tú y quédate disponible.
- Si estás en la nube sin acceso a ese equipo, entrega las órdenes para clonar el plugin y abrir el asistente.
- Las claves se escriben solo en la ventana. Si la persona pega una en el chat, dile que la cambie y no la uses.
- Si algo falla, pide el texto del error. Está en `~/.pipe-video/postiz/avance.txt`.
- Al terminar, pide que copie `~/.pipe-video/postiz/.env` a un lugar privado. Sin ese archivo se pierde el acceso a la base de datos.

Meta y TikTok pueden tardar en aprobar una app. Mientras tanto se publica a mano, y en TikTok los videos llegan a la bandeja de la app.

## 3. La nube

Lee [references/nube.md](references/nube.md).

## 4. Comprobar

```bash
python3 <raíz>/scripts/publicar.py cuentas
```

Debe listar las cuentas conectadas. Termina diciendo qué quedó listo, qué falta y de quién depende.
