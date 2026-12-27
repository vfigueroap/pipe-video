#!/usr/bin/env python3
"""Mide los videos publicados y compara cada uno con los demás de la misma cuenta."""
import argparse
import json
import os
import re
import statistics
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

import estado
from estado import Alto, publicacion, red_de
from publicar import postiz

HITOS = (1, 3, 7, 28)
MINIMO = 3  # Con menos videos no hay mediana que sirva.
MARGEN = 0.1  # Diferencias menores al 10 % son ruido.
PERMISO = "https://oauth2.googleapis.com/token"
INFORMES = "https://youtubeanalytics.googleapis.com/v2/reports"
ETIQUETAS = {
    "Views": "vistas", "Impressions": "vistas", "Reach": "alcance", "Likes": "likes", "Reactions": "likes",
    "Comments": "comentarios", "Replies": "comentarios", "Shares": "compartidos", "Retweets": "compartidos", "Quotes": "compartidos",
    "Saves": "guardados", "Bookmarks": "guardados", "Reposts": "compartidos", "Follows": "seguidores", "Average Seconds Watched": "tiempo_medio_s", "Skip Rate": "salto_3s",
}
CAMPOS = ("vistas", "alcance", "likes", "comentarios", "compartidos", "guardados", "seguidores", "tiempo_medio_s",
          "porcentaje_medio", "retencion_3s", "salto_3s", "completas_pct")


def de_postiz(respuesta):
    if isinstance(respuesta, dict):
        raise Alto("Postiz no sabe cuál es la publicación. Usa posts:missing y luego posts:connect de su CLI.")
    datos, reproducciones = {}, None
    for metrica in respuesta:
        campo = ETIQUETAS.get(metrica["label"])
        if campo and metrica["data"]:
            datos[campo] = datos.get(campo, 0) + float(metrica["data"][-1]["total"])
        elif metrica["label"] == "Plays" and metrica["data"]:
            reproducciones = float(metrica["data"][-1]["total"])
    if reproducciones is not None:
        datos.setdefault("vistas", reproducciones)  # Facebook a veces solo manda reproducciones.
    if not datos:
        raise Alto("Postiz no entregó ningún dato. Puede que la cuenta haya que volver a conectarla, o que la red aún no los tenga.")
    return datos


def id_youtube(url):
    r = re.search(r"(?:youtu\.be/|[?&]v=|/shorts/)([\w-]+)", url)
    if not r:
        raise Alto(f"No reconozco el video de YouTube en {url}.")
    return r.group(1)


def pedir(url, campos=None, permiso=None):
    pedido = urllib.request.Request(url, data=urllib.parse.urlencode(campos).encode() if campos else None)
    if permiso:
        pedido.add_header("Authorization", f"Bearer {permiso}")
    try:
        with urllib.request.urlopen(pedido, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as error:
        raise Alto(f"Google respondió {error.code}: {error.read().decode(errors='replace')[:300]}") from error


def de_youtube(id_video):
    """YouTube entrega la curva completa: qué parte de la audiencia sigue viendo en cada punto."""
    faltan = [c for c in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN") if not os.environ.get(c)]
    if faltan:
        raise Alto(f"Faltan {', '.join(faltan)}. Las entrega el asistente en el paso «Conectar la nube».")
    permiso = pedir(PERMISO, {"client_id": os.environ["YT_CLIENT_ID"], "client_secret": os.environ["YT_CLIENT_SECRET"],
                              "refresh_token": os.environ["YT_REFRESH_TOKEN"], "grant_type": "refresh_token"})["access_token"]

    def informe(**k):
        consulta = {"ids": "channel==MINE", "startDate": "2005-01-01", "endDate": date.today().isoformat(), "filters": f"video=={id_video}", **k}
        return pedir(f"{INFORMES}?{urllib.parse.urlencode(consulta)}", permiso=permiso).get("rows") or []

    campos = {"views": "vistas", "averageViewDuration": "tiempo_medio_s", "averageViewPercentage": "porcentaje_medio", "likes": "likes",
              "comments": "comentarios", "shares": "compartidos", "subscribersGained": "seguidores"}
    filas = informe(metrics=",".join(campos))
    if not filas:
        raise Alto("YouTube todavía no tiene datos de este video. Suele tardar unos días.")
    datos = dict(zip(campos.values(), filas[0]))
    curva = informe(metrics="audienceWatchRatio", dimensions="elapsedVideoTimeRatio")
    if curva and datos["porcentaje_medio"] and datos["tiempo_medio_s"]:
        segundos = datos["tiempo_medio_s"] / (datos["porcentaje_medio"] / 100)
        en_3s = min(curva, key=lambda p: abs(p[0] - 3 / segundos))
        datos |= {"retencion_3s": round(en_3s[1] * 100, 1), "completas_pct": round(curva[-1][1] * 100, 1), "curva": curva}
    return datos


def dias(v, enlace):
    """Cada publicación cuenta desde su propia hora."""
    hora = publicacion(v, enlace).get("hora")
    if hora:
        return max(0, (datetime.now(timezone.utc) - datetime.fromisoformat(hora)).days)
    return (date.today() - date.fromisoformat(v["publicado"])).days


def hito(v, enlace):
    return max((h for h in HITOS if h <= dias(v, enlace)), default=0)


def grupo(v, enlace):
    """Con qué videos se compara: los de la misma cuenta, o los de la misma clase si se subió a mano."""
    return red_de(enlace), publicacion(v, enlace).get("cuenta", v["clase"])


def mediciones(datos, id_):
    """Viven en su propio archivo: medir nunca debe pisar una aprobación o un envío hechos en otra sesión."""
    return estado.leer(estado.dir_video(datos, id_), "mediciones") or []


def anotar(datos, id_, enlace, valores):
    v = estado.video(datos, id_)
    if v["estado"] != "Publicado":
        raise Alto(f"El video {id_} todavía no está publicado.")
    if enlace not in v["enlaces"]:
        raise Alto(f"Ese enlace no es de este video. Los suyos son: {', '.join(v['enlaces'])}.")
    if "tiempo_medio_s" in valores and "porcentaje_medio" not in valores and v.get("segundos"):
        valores = {**valores, "porcentaje_medio": round(valores["tiempo_medio_s"] / v["segundos"] * 100, 1)}
    todas = mediciones(datos, id_)
    medicion = next((x for x in todas if (x["enlace"], x["hito"]) == (enlace, hito(v, enlace))), None)
    if medicion is None:
        medicion = {"enlace": enlace, "red": red_de(enlace), "hito": hito(v, enlace)}
        todas.append(medicion)
    medicion.update(dia=dias(v, enlace), fecha=date.today().isoformat(), **valores)
    estado.guardar(estado.dir_video(datos, id_), "mediciones", todas)
    return medicion


def medir(datos, id_):
    v = estado.video(datos, id_)
    salida = {}
    for enlace in v["enlaces"]:
        try:
            if red_de(enlace) == "youtube":
                valores = de_youtube(id_youtube(enlace))
            elif post := publicacion(v, enlace).get("post"):
                valores = de_postiz(postiz("analytics:post", post, "-d", "30"))
            else:
                raise Alto("Lo subiste a mano: pide a la persona una captura o el CSV de sus estadísticas.")
            salida[enlace] = anotar(datos, id_, enlace, valores)
        except Alto as alto:
            salida[enlace] = {"aviso": str(alto)}
    return salida


def pendientes(datos):
    salida = []
    for v in estado.videos(datos):
        if v["estado"] != "Publicado":
            continue
        medidas = {(x["enlace"], x["hito"]) for x in mediciones(datos, v["id"])}
        for enlace in v["enlaces"]:
            if hito(v, enlace) and (enlace, hito(v, enlace)) not in medidas:
                salida.append({"id": v["id"], "red": red_de(enlace), "hito": hito(v, enlace), "enlace": enlace})
    return salida


def interaccion(x):
    partes = [x[c] for c in ("guardados", "compartidos", "seguidores") if c in x]
    return sum(partes) / x["vistas"] if partes and x.get("vistas") else None


def diagnosticar(medicion, otras):
    """La misma lectura de siempre: se van al inicio, falla el hook; se van después, el desarrollo; no hacen nada, la llamada."""
    r = {"multiplo": None, "fallo": None, "comparado_con": len(otras), "certeza": "patrón" if len(otras) >= 30 else "pista", "faltan": []}
    if len(otras) < MINIMO:
        r["faltan"].append(f"al menos {MINIMO} videos con qué comparar")
        return r

    def mediana(campo):
        valores = [o[campo] for o in otras if campo in o]
        return statistics.median(valores) if len(valores) >= MINIMO else None

    if medicion.get("vistas") is not None and mediana("vistas"):
        r["multiplo"] = round(medicion["vistas"] / mediana("vistas"), 2)

    def comparable(*campos):
        campo = next((c for c in campos if c in medicion and mediana(c) is not None), None)
        if campo is None:
            r["faltan"].append(" o ".join(campos))
        return campo

    inicio = comparable("salto_3s", "retencion_3s")
    medio = comparable("porcentaje_medio")
    propias = [i for i in map(interaccion, otras) if i is not None]
    accion = interaccion(medicion)
    if accion is None or len(propias) < MINIMO:
        r["faltan"].append("guardados o compartidos")
        accion = None
    peor = {"salto_3s": lambda x, m: x > m * (1 + MARGEN)}
    bajo = lambda campo: peor.get(campo, lambda x, m: x < m * (1 - MARGEN))(medicion[campo], mediana(campo))
    if inicio and bajo(inicio):
        r["fallo"] = "hook"
    elif medio and bajo(medio):
        r["fallo"] = "desarrollo" if inicio else "hook o desarrollo"
    elif medio and accion is not None:
        r["fallo"] = "llamada a la acción" if accion < statistics.median(propias) * (1 - MARGEN) else "nada"
    return r


def informe(datos):
    todos = [(v, mediciones(datos, v["id"])) for v in estado.videos(datos)]
    filas = []
    for v, propias in todos:
        for x in propias:
            otras = []
            for otro, ajenas in todos:
                # Un video de 26 días no se compara con uno de 7: solo edades parecidas.
                cerca = [y for y in ajenas if grupo(otro, y["enlace"]) == grupo(v, x["enlace"]) and abs(y["dia"] - x["dia"]) <= max(1, x["dia"] / 4)]
                if otro["id"] != v["id"] and cerca:
                    otras.append(min(cerca, key=lambda y: abs(y["dia"] - x["dia"])))
            filas.append({"id": v["id"], "titulo": v["titulo"], "clase": v["clase"], "hook": v.get("hook"), "prueba": v.get("prueba"),
                          "red": x["red"], "enlace": x["enlace"], "dia": x["dia"], **{c: x[c] for c in CAMPOS if c in x}, **diagnosticar(x, otras)})
    return sorted(filas, key=lambda f: f["multiplo"] or 0, reverse=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--datos", type=Path, default=estado.DATOS)
    sub = p.add_subparsers(dest="orden", required=True)
    sub.add_parser("pendientes", help="videos que toca medir hoy (días 1, 3, 7 y 28)")
    x = sub.add_parser("medir", help="trae las estadísticas que la red entrega sola")
    x.add_argument("id")
    n = sub.add_parser("anotar", help="guarda lo que la persona mostró en una captura o CSV")
    n.add_argument("id")
    n.add_argument("--enlace", required=True, help="el que muestra la orden pendientes")
    for campo in CAMPOS:
        n.add_argument(f"--{campo.replace('_', '-')}", type=float)
    sub.add_parser("informe", help="compara cada video con la mediana de su cuenta")
    a = p.parse_args()
    if a.orden == "pendientes":
        salida = pendientes(a.datos)
    elif a.orden == "medir":
        salida = medir(a.datos, a.id)
    elif a.orden == "anotar":
        valores = {c: getattr(a, c) for c in CAMPOS if getattr(a, c) is not None}
        if not valores:
            raise Alto("Falta al menos un dato.")
        salida = anotar(a.datos, a.id, a.enlace, valores)
    else:
        salida = informe(a.datos)
    print(json.dumps(salida, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Alto as alto:
        sys.exit(str(alto))
