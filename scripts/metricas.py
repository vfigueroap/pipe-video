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
from datetime import date
from pathlib import Path

import estado
from estado import Alto
from publicar import REDES, postiz

HITOS = (1, 3, 7, 28)
MINIMO = 3  # Con menos videos no hay mediana que sirva.
MARGEN = 0.1  # Diferencias menores al 10 % son ruido.
PERMISO = "https://oauth2.googleapis.com/token"
INFORMES = "https://youtubeanalytics.googleapis.com/v2/reports"
ETIQUETAS = {
    "Views": "vistas", "Impressions": "vistas", "Reach": "alcance", "Likes": "likes", "Reactions": "likes",
    "Comments": "comentarios", "Replies": "comentarios", "Shares": "compartidos", "Retweets": "compartidos", "Quotes": "compartidos",
    "Saves": "guardados", "Bookmarks": "guardados", "Average Seconds Watched": "tiempo_medio_s", "Skip Rate": "salto_3s",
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
    if curva and datos["porcentaje_medio"]:
        segundos = datos["tiempo_medio_s"] / (datos["porcentaje_medio"] / 100)
        en_3s = min(curva, key=lambda p: abs(p[0] - 3 / segundos))
        datos |= {"retencion_3s": round(en_3s[1] * 100, 1), "completas_pct": round(curva[-1][1] * 100, 1), "curva": curva}
    return datos


def red_de(enlace):
    dominios = {"youtu": "youtube", "tiktok.": "tiktok", "instagram.": "instagram", "facebook.": "facebook", "fb.": "facebook", "x.com": "x", "twitter.": "x"}
    dominio = urllib.parse.urlsplit(enlace).netloc
    return next((red for parte, red in dominios.items() if parte in dominio), None)


def dias(v, red):
    """Cada red cuenta desde su propia publicación."""
    hora = v.get("publicaciones", {}).get(red, {}).get("hora", v["publicado"])
    return (date.today() - date.fromisoformat(hora[:10])).days


def hito(v, red):
    return max((h for h in HITOS if h <= dias(v, red)), default=0)


def grupo(v, red):
    """Con qué videos se compara: los de la misma cuenta, o los de la misma clase si se subió a mano."""
    return red, v.get("publicaciones", {}).get(red, {}).get("cuenta", v["clase"])


def anotar(datos, id_, red, valores):
    v = estado.video(datos, id_)
    if v["estado"] != "Publicado":
        raise Alto(f"El video {id_} todavía no está publicado.")
    if "tiempo_medio_s" in valores and "porcentaje_medio" not in valores and v.get("segundos"):
        valores = {**valores, "porcentaje_medio": round(valores["tiempo_medio_s"] / v["segundos"] * 100, 1)}
    mediciones = v.setdefault("mediciones", [])
    medicion = next((x for x in mediciones if (x["red"], x["hito"]) == (red, hito(v, red))), None)
    if medicion is None:
        medicion = {"red": red, "hito": hito(v, red)}
        mediciones.append(medicion)
    medicion.update(dia=dias(v, red), fecha=date.today().isoformat(), **valores)
    estado.guardar_video(datos, id_, v)
    return medicion


def medir(datos, id_):
    v = estado.video(datos, id_)
    salida = {}
    for enlace in v["enlaces"]:
        red = red_de(enlace)
        try:
            if red == "youtube":
                valores = de_youtube(id_youtube(enlace))
            elif post := v.get("publicaciones", {}).get(red, {}).get("post"):
                valores = de_postiz(postiz("analytics:post", post, "-d", "30"))
            else:
                raise Alto("Lo subiste a mano: pide a la persona una captura o el CSV de sus estadísticas.")
            salida[red or enlace] = anotar(datos, id_, red, valores)
        except Alto as alto:
            salida[red or enlace] = {"aviso": str(alto)}
    return salida


def videos(datos):
    carpeta = Path(datos) / "videos"
    return [estado.leer(d, "video") for d in sorted(carpeta.glob("*/"))] if carpeta.exists() else []


def pendientes(datos):
    salida = []
    for v in videos(datos):
        if v["estado"] != "Publicado":
            continue
        medidas = {(x["red"], x["hito"]) for x in v.get("mediciones", [])}
        for enlace in v["enlaces"]:
            red = red_de(enlace)
            if hito(v, red) and (red, hito(v, red)) not in medidas:
                salida.append({"id": v["id"], "red": red, "hito": hito(v, red), "enlace": enlace})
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
    elif inicio and medio and bajo(medio):
        r["fallo"] = "desarrollo"
    elif inicio and medio and accion is not None:
        r["fallo"] = "llamada a la acción" if accion < statistics.median(propias) * (1 - MARGEN) else "nada"
    return r


def informe(datos):
    todos = videos(datos)
    filas = []
    for v in todos:
        for x in v.get("mediciones", []):
            otras = []
            for otro in todos:
                # Un video de 26 días no se compara con uno de 7: solo edades parecidas.
                cerca = [y for y in otro.get("mediciones", []) if grupo(otro, y["red"]) == grupo(v, x["red"]) and abs(y["dia"] - x["dia"]) <= max(1, x["dia"] / 4)]
                if otro["id"] != v["id"] and cerca:
                    otras.append(min(cerca, key=lambda y: abs(y["dia"] - x["dia"])))
            filas.append({"id": v["id"], "titulo": v["titulo"], "clase": v["clase"], "hook": v.get("hook"), "prueba": v.get("prueba"),
                          "red": x["red"], "dia": x["dia"], **{c: x[c] for c in CAMPOS if c in x}, **diagnosticar(x, otras)})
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
    n.add_argument("--red", choices=REDES, required=True)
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
        salida = anotar(a.datos, a.id, a.red, valores)
    else:
        salida = informe(a.datos)
    print(json.dumps(salida, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Alto as alto:
        sys.exit(str(alto))
