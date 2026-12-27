#!/usr/bin/env python3
"""Memoria de pipe-video: clases de video con sus carpetas y el estado de cada video.

Nada se sobrescribe. Cada cambio es un archivo nuevo con fecha y manda el más reciente,
porque el conector de Drive crea archivos pero no reemplaza su contenido.
"""
import argparse
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
from pathlib import Path

for salida in (sys.stdout, sys.stderr):
    if hasattr(salida, "reconfigure"):
        salida.reconfigure(encoding="utf-8")  # En Windows, un emoji rompe la salida por defecto.

DATOS = Path(os.environ.get("PIPE_VIDEO_DATOS", Path.home() / "pipe-video"))
ETAPAS = ("grabaciones", "editados", "publicados", "recursos")
APUNTES = ("hook", "prueba", "redes", "referencia", "archivo", "notion")
DOMINIOS = {"youtube.com": "youtube", "youtu.be": "youtube", "tiktok.com": "tiktok", "instagram.com": "instagram",
            "facebook.com": "facebook", "fb.watch": "facebook", "x.com": "x", "twitter.com": "x"}
# Mismos estados que la base Contenido de Notion.
PASOS = {
    "Propuesta": ("Idea", "Archivado"),
    "Idea": ("Con guion", "Archivado"),
    "Con guion": ("Para grabar", "Edición", "Idea", "Archivado"),
    "Para grabar": ("Rodaje", "Archivado"),
    "Rodaje": ("Edición", "Para grabar", "Archivado"),
    "Edición": ("En revisión", "Archivado"),
    "En revisión": ("Listo", "Edición", "Archivado"),
    "Listo": ("Publicado", "Edición", "Archivado"),
    "Publicado": ("Publicado",),  # Para sumar el enlace de otra red.
    "Archivado": ("Idea",),
}


class Alto(Exception):
    """Algo que la persona debe saber o decidir antes de seguir."""


def guardar(carpeta, prefijo, datos):
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    texto = json.dumps(datos, indent=2, ensure_ascii=False) + "\n"
    while True:
        ns = time.time_ns()
        sello = time.strftime("%Y%m%dT%H%M%S", time.gmtime(ns // 10**9)) + f"{ns % 10**9:09d}Z"
        ruta = carpeta / f"{prefijo}-{sello}.json"
        try:
            with open(ruta, "x", encoding="utf-8") as f:
                f.write(texto)
            return ruta
        except FileExistsError:
            continue


def leer(carpeta, prefijo):
    archivos = sorted(Path(carpeta).glob(f"{prefijo}-*.json"))
    return json.loads(archivos[-1].read_text(encoding="utf-8")) if archivos else None


def configuracion(datos):
    return leer(datos, "config") or {"clases": []}


def recordar_clase(datos, nombre, descripcion=None, publicar=None, ejemplo=None, carpetas=None):
    config = configuracion(datos)
    c = next((c for c in config["clases"] if c["nombre"].casefold() == nombre.casefold()), None)
    if c is None:
        c = {"nombre": nombre, "descripcion": "", "ejemplos": [], "publicar": "con_si", "carpetas": {}}
        config["clases"].append(c)
    if descripcion:
        c["descripcion"] = descripcion
    if publicar:
        c["publicar"] = publicar
    if ejemplo:
        c["ejemplos"].append(ejemplo)
    c["carpetas"].update(carpetas or {})
    guardar(datos, "config", config)
    return c


def clase(datos, nombre):
    clases = configuracion(datos)["clases"]
    for c in clases:
        if c["nombre"].casefold() == nombre.casefold():
            return c
    conocidas = ", ".join(c["nombre"] for c in clases) or "ninguna todavía"
    raise Alto(f"No sé en qué carpeta va la clase «{nombre}». Pregunta a la persona. Clases conocidas: {conocidas}.")


def carpeta(datos, nombre, etapa):
    c = clase(datos, nombre)
    if etapa not in c["carpetas"]:
        raise Alto(f"La clase «{c['nombre']}» no tiene carpeta de {etapa}. Pregunta a la persona cuál es.")
    return c["carpetas"][etapa]


def dir_video(datos, id_):
    ruta = Path(datos) / "videos" / id_
    if not ruta.is_dir():
        raise Alto(f"No existe el video {id_}.")
    return ruta


def video(datos, id_):
    return leer(dir_video(datos, id_), "video")


def guardar_video(datos, id_, v):
    return guardar(dir_video(datos, id_), "video", v)


def videos(datos):
    """Todos los videos. Una carpeta a medio sincronizar todavía no tiene datos y se salta."""
    carpeta = Path(datos) / "videos"
    return [v for d in sorted(carpeta.glob("*/")) if (v := leer(d, "video"))] if carpeta.exists() else []


def red_de(enlace):
    dominio = (urllib.parse.urlsplit(enlace).hostname or "").lower()
    return next((red for d, red in DOMINIOS.items() if dominio == d or dominio.endswith("." + d)), None)


def publicacion(v, enlace):
    """El envío que produjo este enlace. Vacío si el video se subió a mano."""
    return next((r for r in v.get("publicaciones", {}).values() if r.get("enlace") == enlace), {})


def nuevo(datos, titulo, nombre_clase, ruta, estado="Idea"):
    c = clase(datos, nombre_clase)
    plano = unicodedata.normalize("NFKD", titulo).encode("ascii", "ignore").decode().lower()
    base = time.strftime("%Y-%m-%d-") + (re.sub(r"[^a-z0-9]+", "-", plano).strip("-")[:60] or "video")
    id_, n = base, 2
    while True:
        try:
            (Path(datos) / "videos" / id_).mkdir(parents=True)
            break
        except FileExistsError:
            id_, n = f"{base}-{n}", n + 1
    guardar_video(datos, id_, {"id": id_, "titulo": titulo, "clase": c["nombre"], "ruta": ruta, "estado": estado, "enlaces": []})
    return id_


def asignar_enlace(v, enlace, cuenta=None):
    """Anota a qué cuenta pertenece un enlace que entregó la persona."""
    red = red_de(enlace)
    if red is None:
        raise Alto(f"No reconozco la red de {enlace}. Debe ser el enlace del video en YouTube, TikTok, Instagram, Facebook o X.")
    esperan = {c: r for c, r in v.get("publicaciones", {}).items() if r["red"] == red and r.get("envio") and not r.get("enlace")}
    if cuenta is None and len(esperan) > 1:
        raise Alto(f"Hay varias cuentas de {red} esperando enlace: {', '.join(esperan)}. Indica cuál con --cuenta.")
    if cuenta is not None and cuenta not in esperan:
        raise Alto(f"La cuenta {cuenta} no espera un enlace de {red}.")
    for c, r in esperan.items():
        if cuenta in (None, c):
            r["enlace"] = enlace


def mover(datos, id_, destino, enlace=None, cuenta=None):
    v = video(datos, id_)
    if destino not in PASOS[v["estado"]]:
        raise Alto(f"De {v['estado']} no se pasa a {destino}. Opciones: {', '.join(PASOS[v['estado']]) or 'ninguna'}.")
    if v["estado"] == "Con guion" and destino == "Edición" and v["ruta"] != "animado":
        raise Alto("Este video se graba: antes de Edición va Para grabar y Rodaje.")
    if destino == "Publicado":
        if not enlace:
            raise Alto("Falta el enlace de la publicación.")
        if enlace not in v["enlaces"]:
            asignar_enlace(v, enlace, cuenta)
            v["enlaces"].append(enlace)
        v.setdefault("publicado", time.strftime("%Y-%m-%d"))
    elif v["estado"] == "Listo":
        envios = v.get("publicaciones", {})
        programadas = [cuenta for cuenta, r in envios.items() if r.get("envio")]
        if programadas:
            raise Alto(f"Ya se envió a {', '.join(programadas)}. Primero hay que anular ese envío con publicar.py anular.")
        envios.clear()  # Un video que vuelve atrás pierde su aprobación.
    if (v["estado"], destino) == ("En revisión", "Edición"):
        v["vueltas"] = v.get("vueltas", 0) + 1
    elif destino == "Listo":
        v.pop("vueltas", None)
    v["estado"] = destino
    guardar_video(datos, id_, v)
    return v


def apuntar(datos, id_, **apuntes):
    v = video(datos, id_)
    v.update({k: x for k, x in apuntes.items() if x})
    guardar_video(datos, id_, v)
    return v


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--datos", type=Path, default=DATOS)
    sub = p.add_subparsers(dest="orden", required=True)
    sub.add_parser("ver", help="clases conocidas y estado de cada video")
    c = sub.add_parser("clase", help="recuerda una clase de video y sus carpetas de Drive")
    c.add_argument("nombre")
    c.add_argument("--descripcion")
    c.add_argument("--ejemplo")
    c.add_argument("--publicar", choices=("con_si", "manual"))
    for etapa in ETAPAS:
        c.add_argument(f"--{etapa}", metavar="ID_DE_DRIVE")
    k = sub.add_parser("carpeta", help="id de la carpeta de Drive que corresponde")
    k.add_argument("clase")
    k.add_argument("etapa", choices=ETAPAS)
    n = sub.add_parser("nuevo", help="crea un video")
    n.add_argument("titulo")
    n.add_argument("--clase", required=True)
    n.add_argument("--ruta", required=True, choices=("grabado", "animado"))
    n.add_argument("--estado", default="Idea", choices=("Propuesta", "Idea"))
    m = sub.add_parser("mover", help="cambia el estado de un video")
    m.add_argument("id")
    m.add_argument("estado", choices=PASOS)
    m.add_argument("--enlace")
    m.add_argument("--cuenta", help="de qué cuenta es el enlace, si hay varias de la misma red")
    t = sub.add_parser("apuntar", help="guarda datos sueltos de un video")
    t.add_argument("id")
    for campo in APUNTES:
        t.add_argument(f"--{campo}")
    a = p.parse_args()
    if a.orden == "ver":
        salida = {**configuracion(a.datos), "videos": videos(a.datos)}
    elif a.orden == "clase":
        carpetas = {et: getattr(a, et) for et in ETAPAS if getattr(a, et)}
        salida = recordar_clase(a.datos, a.nombre, a.descripcion, a.publicar, a.ejemplo, carpetas)
    elif a.orden == "carpeta":
        salida = carpeta(a.datos, a.clase, a.etapa)
    elif a.orden == "nuevo":
        salida = nuevo(a.datos, a.titulo, a.clase, a.ruta, a.estado)
    elif a.orden == "apuntar":
        salida = apuntar(a.datos, a.id, **{c: getattr(a, c) for c in APUNTES})
    else:
        salida = mover(a.datos, a.id, a.estado, a.enlace, a.cuenta)
    print(salida if isinstance(salida, str) else json.dumps(salida, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Alto as alto:
        sys.exit(str(alto))
