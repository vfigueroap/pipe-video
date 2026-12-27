#!/usr/bin/env python3
"""Sube videos por Postiz. Solo sale lo que la persona aprobó, tal como lo aprobó."""
import argparse
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import estado
import herramientas
from estado import Alto
from revisar import cuadro, no_cabe
from revisar import datos as datos_video

REDES = ("instagram", "facebook", "tiktok", "youtube", "x")
APROBADO = ("archivo_sha256", "red", "cuenta", "texto", "titulo", "hora", "directo", "con_ia", "portada")
TITULO_MAXIMO = {"youtube": 100, "tiktok": 90}
TOLERANCIA = timedelta(minutes=10)
ESPERA = timedelta(minutes=2)


def cli_postiz(*args):
    if not os.environ.get("POSTIZ_API_URL"):
        raise Alto("Falta POSTIZ_API_URL, la dirección de tu Postiz terminada en /api.")
    registro = herramientas.leer(herramientas.RAIZ / "herramientas.json")
    cli = herramientas.instalar(herramientas.buscar_fila(registro, "postiz-cli")) / "node_modules/postiz/dist/index.js"
    # En la nube la clave real la agrega el proxy; la CLI solo exige que la variable exista.
    entorno = {"POSTIZ_API_KEY": "la-agrega-el-entorno", **os.environ}
    r = subprocess.run(["node", str(cli), *args], capture_output=True, encoding="utf-8", env=entorno)
    if r.returncode:
        if "(401)" in r.stderr:
            raise Alto("Postiz no aceptó la clave. En la nube de Claude se guarda con el formulario seguro; en otra parte, en la variable POSTIZ_API_KEY.")
        raise Alto(f"Postiz respondió con error: {(r.stderr or r.stdout).strip()[-600:]}")
    return r.stdout


def postiz(*args):
    """Devuelve el JSON que la CLI imprime después de su mensaje."""
    texto = cli_postiz(*args)
    lineas = texto.splitlines()
    inicio = next((i for i, l in enumerate(lineas) if l[:1] in "{[" and l), None)
    if inicio is None:
        raise Alto(f"No entendí la respuesta de Postiz: {texto[-300:]}")
    return json.loads("\n".join(lineas[inicio:]))


def sha256(archivo):
    with open(archivo, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def huella(registro):
    return hashlib.sha256(json.dumps([registro[c] for c in APROBADO], ensure_ascii=False).encode()).hexdigest()


def leer_hora(texto):
    if texto == "ahora":
        return datetime.now(timezone.utc) + timedelta(minutes=2)
    try:
        hora = datetime.fromisoformat(texto)
    except ValueError:
        raise Alto(f"No entiendo la hora «{texto}». Ejemplo: 2027-01-15T19:00:00-03:00.") from None
    if hora.tzinfo is None:
        raise Alto(f"A la hora {texto} le falta la zona horaria. Ejemplo: 2027-01-15T19:00:00-03:00.")
    return hora.astimezone(timezone.utc)


def vigente(hora):
    if hora < datetime.now(timezone.utc) - TOLERANCIA:
        raise Alto(f"La hora aprobada ({hora:%Y-%m-%d %H:%M} UTC) ya pasó. Pide otra a la persona.")
    return hora


def publicable(datos, id_):
    v = estado.video(datos, id_)
    if estado.clase(datos, v["clase"])["publicar"] == "manual":
        raise Alto(f"La clase «{v['clase']}» se publica a mano. Entrega el archivo y pide el enlace.")
    if v["estado"] not in ("Listo", "Publicado"):
        raise Alto(f"El video está en {v['estado']}. Solo se publica uno que ya está Listo.")
    return v


def aprobar(datos, id_, archivo, red, cuenta, texto, titulo, hora, directo=False, con_ia=False, portada=None):
    """Registra el sí de la persona. Llamar solo después de que lo haya dicho para este video."""
    v = publicable(datos, id_)
    if v.get("publicaciones", {}).get(cuenta, {}).get("envio"):
        raise Alto(f"Este video ya se envió a la cuenta {cuenta}, o quedó en duda. Corre subir para averiguarlo, o anular para partir de nuevo.")
    if len(titulo) > TITULO_MAXIMO.get(red, 10_000):
        raise Alto(f"El título tiene {len(titulo)} letras y {red} acepta {TITULO_MAXIMO[red]}.")
    hora = vigente(leer_hora(hora))
    archivo = Path(archivo).resolve()
    if not archivo.is_file():
        raise Alto(f"No está {archivo}.")
    segundos = datos_video(archivo)["segundos"]
    if problema := no_cabe(red, segundos):
        raise Alto(f"{problema} Vuelve a edición o elige otra red.")
    if portada is not None:
        if red not in ("instagram", "youtube") and not (red == "tiktok" and directo):
            raise Alto(f"Postiz no puede poner la portada en {red}{' por bandeja: se elige en la app' if red == 'tiktok' else ''}. Aprueba sin portada.")
        if not 0 <= portada < segundos:
            raise Alto(f"La portada debe ser un segundo del video, entre 0 y {segundos:.1f}.")
    registro = {"archivo": str(archivo), "archivo_sha256": sha256(archivo), "red": red, "cuenta": cuenta, "texto": texto,
                "titulo": titulo, "hora": hora.strftime("%Y-%m-%dT%H:%M:%SZ"), "directo": directo, "con_ia": con_ia, "portada": portada}
    registro["huella"] = huella(registro)
    v.setdefault("publicaciones", {})[cuenta] = registro
    v["segundos"] = segundos  # Para pasar el tiempo medio a porcentaje.
    estado.guardar_video(datos, id_, v)
    return registro


def ajustes(r):
    ia = {"made_with_ai": True} if r["con_ia"] else {}
    if r["red"] == "instagram":
        return {"post_type": "post", **ia}
    if r["red"] == "youtube":
        return {"title": r["titulo"], "type": "public", "selfDeclaredMadeForKids": "no", "tags": [], **ia}
    if r["red"] == "x":
        return {"who_can_reply_post": "everyone", **ia}
    if r["red"] == "tiktok":
        # Sin auditoría de TikTok, publicar directo deja el video en privado.
        return {"title": r["titulo"], "content_posting_method": "DIRECT_POST" if r["directo"] else "UPLOAD",
                "privacy_level": "PUBLIC_TO_EVERYONE" if r["directo"] else "SELF_ONLY", "duet": True, "stitch": True,
                "comment": True, "autoAddMusic": "no", "brand_content_toggle": False, "brand_organic_toggle": False,
                "video_made_with_ai": r["con_ia"]}
    return ia


def en_postiz(r):
    """Las publicaciones de Postiz cercanas a la hora de este envío."""
    hora = leer_hora(r["hora"])
    return postiz("posts:list", "--startDate", (hora - timedelta(days=2)).isoformat(), "--endDate", (hora + timedelta(days=2)).isoformat())["posts"]


def igual_en_postiz(r):
    """Otra sesión pudo subirlo sin que esta copia de los datos lo sepa: misma cuenta, mismo texto, misma hora."""
    plano = lambda t: " ".join(re.sub(r"<[^>]+>", " ", html.unescape(t)).split())
    hora = leer_hora(r["hora"])
    for x in en_postiz(r):
        desfase = datetime.fromisoformat(x["publishDate"]) - hora
        if x["integration"]["id"] == r["cuenta"] and plano(x["content"]) == plano(r["texto"]) and -ESPERA < desfase < TOLERANCIA + ESPERA:
            return x["id"]
    return None


def subir_medios(r, archivo):
    media = postiz("upload", archivo.as_posix())  # La CLI saca el nombre cortando por "/".
    imagen = {"id": media["id"], "path": media["path"]}
    if r["portada"] is not None:
        with tempfile.TemporaryDirectory() as tmp:
            portada = postiz("upload", cuadro(archivo, r["portada"], Path(tmp) / "portada.jpg").as_posix())
        # Instagram y YouTube usan la imagen; TikTok, el instante.
        imagen |= {"thumbnail": portada["path"], "thumbnailTimestamp": round(r["portada"] * 1000)}
    return imagen


def publicar(datos, id_, cuenta, archivo=None):
    v = publicable(datos, id_)
    r = v.get("publicaciones", {}).get(cuenta)
    if not r:
        raise Alto(f"Falta tu aprobación para subir este video a la cuenta {cuenta}.")
    if r.get("envio") == "enviado":
        raise Alto(f"Este video ya se envió a la cuenta {cuenta}.")
    archivo = Path(archivo or r["archivo"])
    if not archivo.is_file():
        raise Alto(f"No está {archivo}. Baja de Drive el video aprobado e indica dónde quedó con --archivo.")
    if huella(r) != r["huella"] or sha256(archivo) != r["archivo_sha256"]:
        raise Alto("El video o sus datos cambiaron después de tu aprobación. Hay que aprobarlo de nuevo.")
    hora = max(vigente(leer_hora(r["hora"])), datetime.now(timezone.utc) + timedelta(minutes=1))
    cuentas = {c["id"]: c["identifier"] for c in postiz("integrations:list") if not c.get("disabled")}
    if cuentas.get(r["cuenta"], "").split("-")[0] != r["red"]:
        raise Alto(f"La cuenta {cuenta} no es una cuenta activa de {r['red']} en Postiz.")
    if existente := igual_en_postiz(r):
        r.update(envio="enviado", post=existente)
        estado.guardar_video(datos, id_, v)
        return r
    if r.get("envio") == "en duda" and datetime.now(timezone.utc) - datetime.fromisoformat(r["intento"]) < ESPERA:
        raise Alto("El envío anterior se cortó y todavía podría aparecer en Postiz. Espera un par de minutos y vuelve a intentarlo.")
    imagen = subir_medios(r, archivo)
    envio = {"type": "schedule", "creationMethod": "CLI", "date": hora.strftime("%Y-%m-%dT%H:%M:%SZ"), "shortLink": False,
             "tags": [], "posts": [{"integration": {"id": r["cuenta"]}, "settings": ajustes(r),
                                    "value": [{"content": r["texto"], "image": [imagen], "delay": 0}]}]}
    # Si esto se corta no hay cómo saber si salió, así que se anota antes de enviar.
    r.update(envio="en duda", intento=datetime.now(timezone.utc).isoformat())
    estado.guardar_video(datos, id_, v)
    with tempfile.TemporaryDirectory() as tmp:
        archivo = Path(tmp) / "post.json"
        archivo.write_text(json.dumps(envio, ensure_ascii=False), encoding="utf-8")
        try:
            [post] = postiz("posts:create", "--json", str(archivo))
        except Alto as alto:
            if "API Error (4" in str(alto):  # Rechazado: no salió y se puede corregir.
                del r["envio"]
                estado.guardar_video(datos, id_, v)
            raise
    r.update(envio="enviado", post=post["postId"])
    estado.guardar_video(datos, id_, v)
    return r


def anular(datos, id_, cuenta):
    """Cancela un envío programado o fallido. Lo que ya salió se borra en la red, no aquí."""
    v = estado.video(datos, id_)
    r = v.get("publicaciones", {}).get(cuenta, {})
    if not r.get("envio"):
        raise Alto(f"No hay un envío a la cuenta {cuenta} que anular.")
    post = r.get("post") or igual_en_postiz(r)
    actual = next((x for x in en_postiz(r) if x["id"] == post), None)
    if actual and actual["state"] == "PUBLISHED":
        raise Alto(f"El video ya se publicó en {r['red']}. Bórralo desde la app de la red.")
    if actual:
        cli_postiz("posts:delete", post)
    del v["publicaciones"][cuenta]
    estado.guardar_video(datos, id_, v)
    return f"Envío a la cuenta {cuenta} anulado."


def enlaces(datos, id_):
    """Pregunta a Postiz cómo le fue a cada envío y cierra el video cuando hay enlace."""
    v = estado.video(datos, id_)
    antes = json.dumps(v)
    salida = {}
    for cuenta, r in v.get("publicaciones", {}).items():
        if r.get("envio") != "enviado":
            continue
        post = next((x for x in en_postiz(r) if x["id"] == r["post"]), {})
        if post.get("state") == "ERROR":
            salida[cuenta] = f"error: {post.get('error')}"
        elif post.get("state") != "PUBLISHED":
            salida[cuenta] = "pendiente"
        elif r["red"] == "tiktok" and not r["directo"]:
            salida[cuenta] = r.get("enlace") or ("en tu bandeja de TikTok. Termínalo en la app antes de 24 horas y pásame el enlace. "
                           f"Pega este texto, que TikTok no recibe solo: {r['texto']}" + (" Marca también que tiene contenido hecho con IA." if r["con_ia"] else ""))
        elif not post.get("releaseURL"):
            salida[cuenta] = "publicado, pero la red todavía no entrega el enlace"
        else:
            salida[cuenta] = r["enlace"] = post["releaseURL"]
            if post["releaseURL"] not in v["enlaces"]:
                v["enlaces"].append(post["releaseURL"])
    if v["enlaces"] and v["estado"] != "Publicado":
        v["estado"] = "Publicado"
        v["publicado"] = datetime.now().strftime("%Y-%m-%d")
    if json.dumps(v) != antes:
        estado.guardar_video(datos, id_, v)
    return salida


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--datos", type=Path, default=estado.DATOS)
    sub = p.add_subparsers(dest="orden", required=True)
    sub.add_parser("cuentas", help="cuentas conectadas en Postiz")
    a = sub.add_parser("aprobar", help="registra el sí de la persona para un video y una cuenta")
    a.add_argument("id")
    a.add_argument("--archivo", type=Path, required=True)
    a.add_argument("--red", choices=REDES, required=True)
    a.add_argument("--cuenta", required=True, help="id que muestra la orden cuentas")
    a.add_argument("--texto", type=Path, required=True, help="archivo .txt o .md con el texto de la publicación")
    a.add_argument("--titulo", required=True)
    a.add_argument("--hora", required=True, help="fecha ISO con zona horaria, o la palabra ahora")
    a.add_argument("--directo", action="store_true", help="solo TikTok con la app ya auditada")
    a.add_argument("--con-ia", action="store_true", help="marca que tiene imágenes o voz hechas con IA")
    a.add_argument("--portada", type=float, metavar="SEGUNDO", help="instante del video que se usa como portada")
    s = sub.add_parser("subir", help="sube un video aprobado")
    s.add_argument("id")
    s.add_argument("--cuenta", required=True)
    s.add_argument("--archivo", type=Path, help="si el video aprobado ahora está en otra ruta")
    x = sub.add_parser("anular", help="cancela un envío programado o fallido")
    x.add_argument("id")
    x.add_argument("--cuenta", required=True)
    n = sub.add_parser("enlaces", help="trae los enlaces de lo ya enviado")
    n.add_argument("id")
    args = p.parse_args()
    if args.orden == "cuentas":
        salida = [{k: c[k] for k in ("id", "name", "identifier", "disabled")} for c in postiz("integrations:list")]
    elif args.orden == "aprobar":
        salida = aprobar(args.datos, args.id, args.archivo, args.red, args.cuenta, args.texto.read_text(encoding="utf-8").strip(),
                         args.titulo, args.hora, args.directo, args.con_ia, args.portada)
    elif args.orden == "subir":
        salida = publicar(args.datos, args.id, args.cuenta, args.archivo)
    elif args.orden == "anular":
        salida = anular(args.datos, args.id, args.cuenta)
    else:
        salida = enlaces(args.datos, args.id)
    print(json.dumps(salida, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Alto as alto:
        sys.exit(str(alto))
