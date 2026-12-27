#!/usr/bin/env python3
"""Sube videos por Postiz. Solo sale lo que la persona aprobó, tal como lo aprobó."""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import estado
import herramientas
from estado import Alto

REDES = ("instagram", "facebook", "tiktok", "youtube", "x")
APROBADO = ("archivo_sha256", "red", "cuenta", "texto", "titulo", "hora", "directo", "con_ia")
TOLERANCIA = timedelta(minutes=10)


def postiz(*args):
    """Corre la CLI de Postiz y devuelve su JSON, que viene después de un mensaje."""
    if not os.environ.get("POSTIZ_API_URL"):
        raise Alto("Falta POSTIZ_API_URL, la dirección de tu Postiz terminada en /api.")
    registro = herramientas.leer(herramientas.RAIZ / "herramientas.json")
    cli = herramientas.instalar(herramientas.buscar_fila(registro, "postiz-cli")) / "node_modules/postiz/dist/index.js"
    # En la nube la clave real la agrega el proxy; la CLI solo exige que la variable exista.
    entorno = {"POSTIZ_API_KEY": "la-agrega-el-entorno", **os.environ}
    r = subprocess.run(["node", str(cli), *args], capture_output=True, text=True, env=entorno)
    if r.returncode:
        raise Alto(f"Postiz respondió con error: {(r.stderr or r.stdout).strip()[-600:]}")
    lineas = r.stdout.splitlines()
    inicio = next((i for i, l in enumerate(lineas) if l[:1] in "{[" and l), None)
    if inicio is None:
        raise Alto(f"No entendí la respuesta de Postiz: {r.stdout[-300:]}")
    return json.loads("\n".join(lineas[inicio:]))


def sha256(archivo):
    with open(archivo, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def huella(registro):
    return hashlib.sha256(json.dumps([registro[c] for c in APROBADO], ensure_ascii=False).encode()).hexdigest()


def leer_hora(texto):
    if texto == "ahora":
        return datetime.now(timezone.utc) + timedelta(minutes=2)
    hora = datetime.fromisoformat(texto)
    if hora.tzinfo is None:
        raise Alto(f"A la hora {texto} le falta la zona horaria. Ejemplo: 2027-01-15T19:00:00-03:00.")
    return hora.astimezone(timezone.utc)


def vigente(hora):
    if hora < datetime.now(timezone.utc) - TOLERANCIA:
        raise Alto(f"La hora aprobada ({hora:%Y-%m-%d %H:%M} UTC) ya pasó. Pide otra a la persona.")
    return hora


def aprobar(datos, id_, archivo, red, cuenta, texto, titulo, hora, directo=False, con_ia=False):
    """Registra el sí de la persona. Llamar solo después de que lo haya dicho para este video."""
    v = estado.video(datos, id_)
    if estado.clase(datos, v["clase"])["publicar"] == "manual":
        raise Alto(f"La clase «{v['clase']}» se publica a mano. Entrega el archivo y pide el enlace.")
    if v["estado"] != "Listo":
        raise Alto(f"El video está en {v['estado']}. Solo se aprueba uno que ya está Listo.")
    if v.get("publicaciones", {}).get(red, {}).get("envio"):
        raise Alto(f"Este video ya se envió a {red}.")
    hora = vigente(leer_hora(hora))
    archivo = Path(archivo).resolve()
    registro = {"archivo": str(archivo), "archivo_sha256": sha256(archivo), "red": red, "cuenta": cuenta, "texto": texto,
                "titulo": titulo, "hora": hora.strftime("%Y-%m-%dT%H:%M:%SZ"), "directo": directo, "con_ia": con_ia}
    registro["huella"] = huella(registro)
    v.setdefault("publicaciones", {})[red] = registro
    estado.guardar_video(datos, id_, v)
    return registro


def ajustes(r):
    ia = {"made_with_ai": True} if r["con_ia"] else {}
    if r["red"] == "instagram":
        return {"post_type": "post", **ia}
    if r["red"] == "youtube":
        return {"title": r["titulo"][:100], "type": "public", "selfDeclaredMadeForKids": "no", "tags": [], **ia}
    if r["red"] == "x":
        return {"who_can_reply_post": "everyone", **ia}
    if r["red"] == "tiktok":
        # Sin auditoría de TikTok, publicar directo deja el video en privado.
        return {"title": r["titulo"][:90], "content_posting_method": "DIRECT_POST" if r["directo"] else "UPLOAD",
                "privacy_level": "PUBLIC_TO_EVERYONE" if r["directo"] else "SELF_ONLY", "duet": True, "stitch": True,
                "comment": True, "autoAddMusic": "no", "brand_content_toggle": False, "brand_organic_toggle": False,
                "video_made_with_ai": r["con_ia"]}
    return {}


def publicar(datos, id_, red, archivo=None):
    v = estado.video(datos, id_)
    r = v.get("publicaciones", {}).get(red)
    if not r:
        raise Alto(f"Falta tu aprobación para subir este video a {red}.")
    if r.get("envio") == "enviado":
        raise Alto(f"Este video ya se envió a {red}.")
    if r.get("envio") == "en duda":
        raise Alto("El envío anterior se cortó a la mitad. Mira en Postiz si salió antes de volver a intentarlo.")
    archivo = Path(archivo or r["archivo"])
    if not archivo.is_file():
        raise Alto(f"No está {archivo}. Baja de Drive el video aprobado e indica dónde quedó con --archivo.")
    if huella(r) != r["huella"] or sha256(archivo) != r["archivo_sha256"]:
        raise Alto("El video o sus datos cambiaron después de tu aprobación. Hay que aprobarlo de nuevo.")
    hora = max(vigente(leer_hora(r["hora"])), datetime.now(timezone.utc) + timedelta(minutes=1))
    cuentas = {c["id"]: c["identifier"] for c in postiz("integrations:list") if not c.get("disabled")}
    if cuentas.get(r["cuenta"], "").split("-")[0] != red:
        raise Alto(f"La cuenta {r['cuenta']} no es una cuenta activa de {red} en Postiz.")
    media = postiz("upload", str(archivo))
    envio = {"type": "schedule", "creationMethod": "CLI", "date": hora.strftime("%Y-%m-%dT%H:%M:%SZ"), "shortLink": False,
             "tags": [], "posts": [{"integration": {"id": r["cuenta"]}, "settings": ajustes(r),
                                    "value": [{"content": r["texto"], "image": [{"id": media["id"], "path": media["path"]}], "delay": 0}]}]}
    # Si esto se corta no hay cómo saber si salió, así que se anota antes de enviar.
    r["envio"] = "en duda"
    estado.guardar_video(datos, id_, v)
    with tempfile.TemporaryDirectory() as tmp:
        archivo = Path(tmp) / "post.json"
        archivo.write_text(json.dumps(envio, ensure_ascii=False), encoding="utf-8")
        [post] = postiz("posts:create", "--json", str(archivo))
    r.update(envio="enviado", post=post["postId"])
    estado.guardar_video(datos, id_, v)
    return r


def enlaces(datos, id_):
    """Pregunta a Postiz cómo le fue a cada envío y cierra el video cuando hay enlace."""
    v = estado.video(datos, id_)
    salida = {}
    for red, r in v.get("publicaciones", {}).items():
        if r.get("envio") != "enviado":
            continue
        hora = leer_hora(r["hora"])
        lista = postiz("posts:list", "--startDate", (hora - timedelta(days=2)).isoformat(), "--endDate", (hora + timedelta(days=2)).isoformat())
        post = next((x for x in lista["posts"] if x["id"] == r["post"]), {})
        if post.get("state") == "ERROR":
            salida[red] = f"error: {post.get('error')}"
        elif post.get("state") != "PUBLISHED":
            salida[red] = "pendiente"
        elif red == "tiktok" and not r["directo"]:
            salida[red] = "en tu bandeja de TikTok: termínalo en la app antes de 24 horas y pásame el enlace"
        else:
            salida[red] = r["enlace"] = post["releaseURL"]
            if post["releaseURL"] not in v["enlaces"]:
                v["enlaces"].append(post["releaseURL"])
    if v["enlaces"] and v["estado"] != "Publicado":
        v["estado"] = "Publicado"
        v["publicado"] = datetime.now().strftime("%Y-%m-%d")
    estado.guardar_video(datos, id_, v)
    return salida


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--datos", type=Path, default=estado.DATOS)
    sub = p.add_subparsers(dest="orden", required=True)
    sub.add_parser("cuentas", help="cuentas conectadas en Postiz")
    a = sub.add_parser("aprobar", help="registra el sí de la persona para un video y una red")
    a.add_argument("id")
    a.add_argument("--archivo", type=Path, required=True)
    a.add_argument("--red", choices=REDES, required=True)
    a.add_argument("--cuenta", required=True, help="id que muestra la orden cuentas")
    a.add_argument("--texto", type=Path, required=True, help="archivo .txt o .md con el texto de la publicación")
    a.add_argument("--titulo", required=True)
    a.add_argument("--hora", required=True, help="fecha ISO con zona horaria, o la palabra ahora")
    a.add_argument("--directo", action="store_true", help="solo TikTok con la app ya auditada")
    a.add_argument("--con-ia", action="store_true", help="marca que tiene imágenes o voz hechas con IA")
    s = sub.add_parser("subir", help="sube un video aprobado")
    s.add_argument("id")
    s.add_argument("--red", choices=REDES, required=True)
    s.add_argument("--archivo", type=Path, help="si el video aprobado ahora está en otra ruta")
    n = sub.add_parser("enlaces", help="trae los enlaces de lo ya enviado")
    n.add_argument("id")
    args = p.parse_args()
    if args.orden == "cuentas":
        salida = [{k: c[k] for k in ("id", "name", "identifier", "disabled")} for c in postiz("integrations:list")]
    elif args.orden == "aprobar":
        salida = aprobar(args.datos, args.id, args.archivo, args.red, args.cuenta, args.texto.read_text(encoding="utf-8").strip(),
                         args.titulo, args.hora, args.directo, args.con_ia)
    elif args.orden == "subir":
        salida = publicar(args.datos, args.id, args.red, args.archivo)
    else:
        salida = enlaces(args.datos, args.id)
    print(json.dumps(salida, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Alto as alto:
        sys.exit(str(alto))
