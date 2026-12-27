#!/usr/bin/env python3
"""Lo que falta entre las herramientas: pasar a vertical, transcribir sin claves y ajustar el volumen."""
import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

import herramientas
from estado import Alto
from revisar import correr, cuadro, datos


def a_palabras(whisper):
    """Pasa la salida de Whisper al formato que leen los scripts de video-use."""
    palabras = [{"type": "word", "text": p["word"].strip(), "start": p["start"], "end": p["end"]}
                for s in whisper["segments"] for p in s.get("words", [])]
    if not palabras:
        raise Alto("Whisper no encontró voz en la grabación.")
    return {"words": palabras}


def silencios(video):
    # shortcut: umbral fijo de -35 dB; con mucho ruido de fondo no detecta pausas y los tiempos quedan como los dio Whisper.
    log = correr(["ffmpeg", "-hide_banner", "-nostats", "-i", str(video), "-vn", "-af", "silencedetect=n=-35dB:d=0.3", "-f", "null", "-"]).stderr
    inicios = [max(0.0, float(x)) for x in re.findall(r"silence_start: (-?[\d.]+)", log)]
    fines = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", log)]
    return list(zip(inicios, [*fines, float("inf")]))


def ajustar(palabras, pausas):
    """Whisper alarga las palabras hacia el silencio vecino. Con eso, los cortes dejarían las pausas adentro."""
    ajustadas = []
    for p in palabras:
        inicio, fin = p["start"], p["end"]
        for a, b in pausas:
            if a <= inicio < b < fin:
                inicio = b
            if inicio < a < fin <= b:
                fin = a
        ajustadas.append({**p, "start": round(inicio, 3), "end": round(fin, 3)})
    return ajustadas


def transcribir(video, edicion, idioma="es", modelo="small"):
    video, edicion = Path(video), Path(edicion)
    salida = edicion / "transcripts" / f"{video.stem}.json"
    registro = herramientas.leer(herramientas.RAIZ / "herramientas.json")
    python = herramientas.python_de(herramientas.instalar(herramientas.buscar_fila(registro, "whisper")))
    with tempfile.TemporaryDirectory() as tmp:
        herramientas.ejecutar([python, "-m", "whisper", str(video.resolve()), "--model", modelo, "--language", idioma,
                               "--word_timestamps", "True", "--output_format", "json", "--output_dir", tmp, "--fp16", "False"])
        palabras = a_palabras(json.loads((Path(tmp) / f"{video.stem}.json").read_text(encoding="utf-8")))
    palabras["words"] = ajustar(palabras["words"], silencios(video))
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps(palabras, ensure_ascii=False), encoding="utf-8")
    return salida


def exigir_otra_ruta(origen, salida):
    if Path(origen).resolve() == Path(salida).resolve():
        raise Alto("Eso escribiría sobre el original. Elige otro nombre para la salida.")


def vertical(origen, salida, centro=0.5):
    """Deja la toma en 1080x1920 y sin giro pendiente. `centro` es dónde está la persona: 0 es el borde izquierdo y 1 el derecho."""
    exigir_otra_ruta(origen, salida)
    recorte = rf"crop=1080:1920:max(0\,min(iw*{centro}-540\,iw-1080)):(ih-1920)/2"
    correr(["ffmpeg", "-v", "error", "-y", "-i", str(origen),
            "-vf", f"scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,{recorte},setsar=1",
            "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", str(salida)])
    return Path(salida)


def volumen(origen, salida):
    """Lleva la mezcla completa a -14 LUFS en dos pasadas: medir y ajustar."""
    exigir_otra_ruta(origen, salida)
    if not datos(origen)["audio"]:
        raise Alto(f"{origen} no tiene sonido.")
    objetivo = "loudnorm=I=-14:TP=-1.5:LRA=11"
    log = correr(["ffmpeg", "-hide_banner", "-nostats", "-i", str(origen), "-vn", "-af", f"{objetivo}:print_format=json", "-f", "null", "-"]).stderr
    m = json.loads(log[log.rindex("{"):log.rindex("}") + 1])
    if m["input_i"] == "-inf":
        raise Alto(f"{origen} no tiene sonido: su audio está en silencio.")
    medido = ":".join(f"measured_{k}={m[f'input_{v}']}" for k, v in (("I", "i"), ("TP", "tp"), ("LRA", "lra"), ("thresh", "thresh")))
    correr(["ffmpeg", "-v", "error", "-y", "-i", str(origen), "-map", "0:v", "-map", "0:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-af", f"{objetivo}:{medido}:offset={m['target_offset']}:linear=true", "-movflags", "+faststart", str(salida)])
    return Path(salida)


def portadas(video, carpeta):
    """Propone el cuadro más representativo de cada tercio del video."""
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    tercio = datos(video)["segundos"] / 3
    propuestas = []
    for n in range(3):
        log = correr(["ffmpeg", "-hide_banner", "-nostats", "-ss", str(n * tercio), "-t", str(tercio), "-i", str(video),
                      "-vf", "scale=270:-2,thumbnail=100,showinfo", "-frames:v", "1", "-an", "-f", "null", "-"]).stderr
        segundo = round(n * tercio + float(re.search(r"pts_time:([\d.]+)", log).group(1)), 2)
        propuestas.append({"segundo": segundo, "imagen": str(cuadro(video, segundo, carpeta / f"portada-{n + 1}.jpg"))})
    return propuestas


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="orden", required=True)
    v = sub.add_parser("vertical")
    v.add_argument("origen", type=Path)
    v.add_argument("salida", type=Path)
    v.add_argument("--centro", type=float, default=0.5, help="posición horizontal de la persona, de 0 a 1")
    n = sub.add_parser("volumen", help="deja el audio a -14 LUFS sin tocar la imagen")
    n.add_argument("origen", type=Path)
    n.add_argument("salida", type=Path)
    c = sub.add_parser("portadas", help="propone 3 cuadros para la portada")
    c.add_argument("video", type=Path)
    c.add_argument("carpeta", type=Path)
    t = sub.add_parser("transcribir")
    t.add_argument("video", type=Path)
    t.add_argument("--edicion", type=Path, help="carpeta edit de video-use (por defecto, junto al video)")
    t.add_argument("--idioma", default="es")
    t.add_argument("--modelo", default="small", help="tiny, base, small, medium, large o turbo")
    a = p.parse_args()
    if a.orden == "vertical":
        print(vertical(a.origen, a.salida, a.centro))
    elif a.orden == "volumen":
        print(volumen(a.origen, a.salida))
    elif a.orden == "portadas":
        print(json.dumps(portadas(a.video, a.carpeta), indent=2, ensure_ascii=False))
    else:
        print(transcribir(a.video, a.edicion or a.video.parent / "edit", a.idioma, a.modelo))


if __name__ == "__main__":
    try:
        main()
    except Alto as alto:
        sys.exit(str(alto))
