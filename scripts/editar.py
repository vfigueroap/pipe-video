#!/usr/bin/env python3
"""Prepara una grabación para video-use: la pasa a vertical y la transcribe sin claves."""
import argparse
import json
import sys
import tempfile
from pathlib import Path

import herramientas
from estado import Alto
from revisar import correr, datos


def a_palabras(whisper):
    """Pasa la salida de Whisper al formato que leen los scripts de video-use."""
    palabras = [{"type": "word", "text": p["word"].strip(), "start": p["start"], "end": p["end"]}
                for s in whisper["segments"] for p in s.get("words", [])]
    if not palabras:
        raise Alto("Whisper no encontró voz en la grabación.")
    return {"words": palabras}


def transcribir(video, edicion, idioma="es", modelo="small"):
    video, edicion = Path(video), Path(edicion)
    salida = edicion / "transcripts" / f"{video.stem}.json"
    registro = herramientas.leer(herramientas.RAIZ / "herramientas.json")
    python = herramientas.python_de(herramientas.instalar(herramientas.buscar_fila(registro, "whisper")))
    with tempfile.TemporaryDirectory() as tmp:
        herramientas.ejecutar([python, "-m", "whisper", str(video.resolve()), "--model", modelo, "--language", idioma,
                               "--word_timestamps", "True", "--output_format", "json", "--output_dir", tmp, "--fp16", "False"])
        palabras = a_palabras(json.loads((Path(tmp) / f"{video.stem}.json").read_text(encoding="utf-8")))
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps(palabras, ensure_ascii=False), encoding="utf-8")
    return salida


def vertical(origen, salida, centro=0.5):
    """Recorta a 1080x1920. `centro` es dónde está la persona: 0 es el borde izquierdo y 1 el derecho."""
    d = datos(origen)
    if (d["ancho"], d["alto"]) == (1080, 1920):
        return Path(origen)
    recorte = rf"crop=1080:1920:max(0\,min(iw*{centro}-540\,iw-1080)):(ih-1920)/2"
    correr(["ffmpeg", "-v", "error", "-y", "-i", str(origen),
            "-vf", f"scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,{recorte},setsar=1",
            "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p", "-c:a", "copy", str(salida)])
    return Path(salida)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="orden", required=True)
    v = sub.add_parser("vertical")
    v.add_argument("origen", type=Path)
    v.add_argument("salida", type=Path)
    v.add_argument("--centro", type=float, default=0.5, help="posición horizontal de la persona, de 0 a 1")
    t = sub.add_parser("transcribir")
    t.add_argument("video", type=Path)
    t.add_argument("--edicion", type=Path, help="carpeta edit de video-use (por defecto, junto al video)")
    t.add_argument("--idioma", default="es")
    t.add_argument("--modelo", default="small", help="tiny, base, small, medium, large o turbo")
    a = p.parse_args()
    if a.orden == "vertical":
        print(vertical(a.origen, a.salida, a.centro))
    else:
        print(transcribir(a.video, a.edicion or a.video.parent / "edit", a.idioma, a.modelo))


if __name__ == "__main__":
    try:
        main()
    except Alto as alto:
        sys.exit(str(alto))
