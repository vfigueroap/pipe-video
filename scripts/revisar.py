#!/usr/bin/env python3
"""Mide un video terminado y saca cuadros para que el revisor los mire."""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from estado import Alto

VOLUMEN = (-17, -12)  # LUFS. video-use normaliza a -14.
PICO = -0.5  # dBFS
# Segundos mínimos y máximos. Postiz no los revisa: un video más largo falla después de aprobado.
DURACION = {
    "instagram": (3, 900),  # Referencia de Meta, "Reel Specifications".
    "youtube": (0, 900),  # Ayuda de YouTube, canal sin verificar. Sobre 180 deja de ser Short.
    "x": (0, 140),  # Ayuda de X, cuenta estándar. Su documentación técnica admite más; se usa el menor.
    "facebook": (3, 90),  # Fuentes que citan la Reels Publishing API; original sin leer.
    "tiktok": (0, 600),  # Sin confirmar: el máximo real depende de cada cuenta.
}


def correr(args):
    try:
        r = subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace")
    except OSError as error:
        raise Alto(f"Falta {args[0]}. Instala FFmpeg.") from error
    if r.returncode:
        raise Alto(f"FFmpeg no pudo leer el video: {r.stderr.strip()[-500:]}")
    return r


def datos(ruta):
    d = json.loads(correr(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(ruta)]).stdout)
    imagen = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    if imagen is None:
        raise Alto(f"{ruta} no tiene imagen.")
    segundos = float(d["format"].get("duration") or 0)
    if not segundos:
        raise Alto(f"{ruta} no tiene duración: ¿es un video completo?")
    ancho, alto = imagen["width"], imagen["height"]
    giro = next((s["rotation"] for s in imagen.get("side_data_list", []) if "rotation" in s), 0)
    if abs(int(giro)) % 180 == 90:
        ancho, alto = alto, ancho
    return {"ancho": ancho, "alto": alto, "segundos": segundos, "codec": imagen["codec_name"], "color": imagen.get("pix_fmt"),
            "audio": next((s["codec_name"] for s in d["streams"] if s["codec_type"] == "audio"), None)}


def no_cabe(red, segundos):
    minimo, maximo = DURACION[red]
    if not minimo <= segundos <= maximo:
        return f"Dura {segundos:.1f} s y {red} acepta entre {minimo} y {maximo} s."


def cuadro(video, segundo, salida):
    correr(["ffmpeg", "-v", "error", "-y", "-ss", str(segundo), "-i", str(video), "-frames:v", "1", "-q:v", "2", str(salida)])
    return salida


def hojas_de_cuadros(ruta, segundos, carpeta):
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    planes = {"arranque.jpg": (["-t", "3"], "fps=4", "4x3"), "completo.jpg": ([], f"fps={16 / segundos:.5f}", "4x4")}
    for nombre, (corte, ritmo, tabla) in planes.items():
        correr(["ffmpeg", "-v", "error", "-y", *corte, "-i", str(ruta), "-vf", f"{ritmo},scale=270:-2,tile={tabla}",
                "-frames:v", "1", str(carpeta / nombre)])
    return [str(carpeta / n) for n in planes]


def revisar(ruta, redes=(), maximo=None, hojas=None):
    d = datos(ruta)
    fallas = []

    def falla(prueba, detalle):
        fallas.append({"prueba": prueba, "detalle": detalle})

    if (d["ancho"], d["alto"]) != (1080, 1920):
        falla("medida", f"Mide {d['ancho']}x{d['alto']} y debe medir 1080x1920.")
    if d["codec"] != "h264":
        falla("codec", f"Viene en {d['codec']}. Las redes piden h264.")
    if d["color"] not in ("yuv420p", "yuvj420p"):
        falla("formato", f"Sus colores vienen en {d['color']}. Las redes piden yuv420p.")
    for problema in filter(None, (no_cabe(red, d["segundos"]) for red in redes)):
        falla("duracion", problema)
    if maximo and d["segundos"] > maximo:
        falla("duracion", f"Dura {d['segundos']:.1f} s y el máximo pedido es {maximo} s.")
    filtros = "[0:v]blackdetect=d=0.5:pix_th=0.1,freezedetect=n=-60dB:d=3[v]"
    mapas = ["-map", "[v]"]
    if d["audio"]:
        filtros += ";[0:a]silencedetect=n=-45dB:d=1,ebur128=peak=true[a]"
        mapas += ["-map", "[a]"]
    else:
        falla("audio", "No tiene audio.")
    log = correr(["ffmpeg", "-hide_banner", "-nostats", "-i", str(ruta), "-filter_complex", filtros, *mapas, "-f", "null", "-"]).stderr
    for inicio, fin in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", log):
        falla("negro", f"Pantalla negra de {inicio} a {fin} s.")
    for inicio in re.findall(r"freeze_start: ([\d.]+)", log):
        falla("congelado", f"La imagen no se mueve por 3 s o más desde {inicio} s.")
    if d["audio"]:
        # El silencio total mide -inf, que no existe en JSON.
        d["volumen"] = max(-99.0, float(re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", log)[-1]))
        d["pico"] = max(-99.0, float(re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", log)[-1]))
        if not VOLUMEN[0] <= d["volumen"] <= VOLUMEN[1]:
            falla("volumen", f"Suena a {d['volumen']} LUFS y debe estar entre {VOLUMEN[0]} y {VOLUMEN[1]}.")
        if d["pico"] > PICO:
            falla("pico", f"El audio llega a {d['pico']} dBFS y puede distorsionar.")
        if any(float(s) < 0.1 for s in re.findall(r"silence_start: (-?[\d.]+)", log)):
            falla("arranque", "Empieza con 1 s o más de silencio.")
    return {"pasa": not fallas, "fallas": fallas, "datos": d,
            "hojas": hojas_de_cuadros(ruta, d["segundos"], hojas) if hojas else []}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("video", type=Path)
    p.add_argument("--redes", nargs="+", choices=DURACION, required=True, help="dónde se va a publicar")
    p.add_argument("--maximo", type=float, help="segundos, si una campaña pide menos que la red")
    p.add_argument("--hojas", type=Path, help="carpeta donde dejar los cuadros")
    a = p.parse_args()
    informe = revisar(a.video, a.redes, a.maximo, a.hojas)
    print(json.dumps(informe, indent=2, ensure_ascii=False))
    return 0 if informe["pasa"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Alto as alto:
        sys.exit(str(alto))
