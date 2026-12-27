#!/usr/bin/env python3
"""Registro de los repos que usa pipe-video: listar, instalar, buscar novedades y aplicarlas."""
import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from estado import Alto

RAIZ = Path(__file__).resolve().parent.parent
CASA = Path(os.environ.get("PIPE_VIDEO_CASA", Path.home() / ".pipe-video"))
MANIFIESTOS = (
    "plugin.json",
    ".claude-plugin/plugin.json",
    ".codex-plugin/plugin.json",
    ".cursor-plugin/plugin.json",
    ".antigravity-plugin/plugin.json",
)


def leer(ruta):
    return json.loads(Path(ruta).read_text(encoding="utf-8"))


def escribir(ruta, datos):
    Path(ruta).write_text(json.dumps(datos, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def ejecutar(args, cwd=None):
    try:
        r = subprocess.run(args, cwd=cwd, capture_output=True, encoding="utf-8", errors="replace")
    except OSError as error:
        raise Alto(f"No pude ejecutar {args[0]}: ¿está instalado? ({error})") from error
    if r.returncode:
        detalle = (r.stderr or r.stdout).strip()[-800:]
        raise Alto(f"Falló {' '.join(map(str, args))}: {detalle}")
    return r.stdout.strip()


def buscar_fila(registro, id_):
    for fila in registro["herramientas"]:
        if fila["id"] == id_:
            return fila
    raise Alto(f"No conozco la herramienta {id_}. Mira la lista con: herramientas.py listar")


def mayor(etiquetas):
    versiones = [e for e in etiquetas if re.fullmatch(r"v?\d+(\.\d+)*", e)]
    return max(versiones, key=lambda e: [int(n) for n in e.lstrip("v").split(".")], default=None)


def ultima(fila):
    """Versión publicada más reciente, con los mismos campos que se fijan en el registro."""
    fuente = fila["fuente"]
    if fuente in ("npm", "pypi"):
        url = {
            "npm": f"https://registry.npmjs.org/{fila['paquete']}/latest",
            "pypi": f"https://pypi.org/pypi/{fila['paquete']}/json",
        }[fuente]
        with urllib.request.urlopen(url, timeout=30) as r:
            datos = json.load(r)
        return {"version": datos["version"] if fuente == "npm" else datos["info"]["version"]}
    if fuente == "sistema":
        return {}
    refs = dict(reversed(l.split("\t")) for l in ejecutar(["git", "ls-remote", fila["repo"], "HEAD", "refs/tags/*"]).splitlines())
    if fila["seguir"] == "etiqueta":
        etiqueta = mayor(r.removeprefix("refs/tags/") for r in refs)
        if etiqueta:
            ref = f"refs/tags/{etiqueta}"
            # Una etiqueta anotada apunta a otro objeto; ^{} es el commit real.
            return {"version": etiqueta, "commit": refs.get(ref + "^{}", refs[ref])}
    return {"version": refs["HEAD"][:7], "commit": refs["HEAD"]}


def huella_texto(texto):
    return hashlib.sha256(" ".join(texto.split()).encode()).hexdigest()


def huella_licencia(carpeta):
    for archivo in sorted(Path(carpeta).glob("LICEN[SC]E*")):
        return huella_texto(archivo.read_text(encoding="utf-8", errors="replace"))
    return None


def python_de(destino):
    entorno = destino / ".venv"
    if not entorno.exists():
        return sys.executable
    return str(entorno / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))


def borrar(carpeta):
    def forzar(accion, ruta, _):
        os.chmod(ruta, stat.S_IWRITE)  # En Windows, git deja archivos de solo lectura.
        accion(ruta)

    if carpeta.exists():
        shutil.rmtree(carpeta, onexc=forzar)


def instalar(fila, casa=CASA):
    """Deja la versión fija en su propia carpeta y devuelve la ruta. Queda lista solo si pasa su prueba."""
    if fila["fuente"] == "sistema":
        raise Alto(f"{fila['id']} se instala con el sistema: {fila['instalar']}")
    destino = Path(casa) / "herramientas" / fila["id"] / fila["version"]
    listo = destino / ".listo"
    if listo.exists():
        return destino
    borrar(destino)
    destino.mkdir(parents=True)
    if fila["fuente"] == "git":
        ejecutar(["git", "init", "-q"], destino)
        ejecutar(["git", "fetch", "-q", "--depth", "1", fila["repo"], fila["commit"]], destino)
        ejecutar(["git", "checkout", "-q", "FETCH_HEAD"], destino)
        # Antes de ejecutar nada del repo.
        if "licencia_sha256" in fila and fila["licencia_sha256"] != huella_licencia(destino):
            raise Alto(f"Cambió la licencia de {fila['id']}. Léela en {destino} antes de aceptar con --acepto-licencia.")
    elif fila["fuente"] == "npm":
        ejecutar([shutil.which("npm") or "npm", "install", "--silent", "--prefix", str(destino), f"{fila['paquete']}@{fila['version']}"])
    paquetes = list(fila.get("pip", []))
    if fila["fuente"] == "pypi":
        paquetes.insert(0, f"{fila['paquete']}=={fila['version']}")
    if paquetes:
        ejecutar([sys.executable, "-m", "venv", str(destino / ".venv")])
        ejecutar([python_de(destino), "-m", "pip", "install", "-q", "--disable-pip-version-check", *paquetes], destino)
    if fila.get("prueba"):
        ejecutar([a.replace("{python}", python_de(destino)) for a in fila["prueba"]], destino)
    listo.touch()
    return destino


def aplicar(id_, raiz=RAIZ, casa=CASA, acepto_licencia=False):
    """Pasa una herramienta a su última versión. Si algo falla, el registro queda igual."""
    raiz = Path(raiz)
    registro = leer(raiz / "herramientas.json")
    fila = buscar_fila(registro, id_)
    nueva = {**fila, **ultima(fila)}
    if nueva == fila:
        return None
    if fila["fuente"] == "git":
        nueva.setdefault("licencia_sha256", None)  # Un repo recién agregado también exige aceptarla.
        if acepto_licencia:
            del nueva["licencia_sha256"]
    destino = instalar(nueva, casa)
    if fila["fuente"] == "git":
        nueva["licencia_sha256"] = huella_licencia(destino)
    fila.update(nueva)
    escribir(raiz / "herramientas.json", registro)
    version = subir_version(raiz)
    return {"id": id_, "version": nueva["version"], "plugin": version}


def subir_version(raiz):
    partes = leer(raiz / MANIFIESTOS[0])["version"].split(".")
    version = ".".join([*partes[:-1], str(int(partes[-1]) + 1)])
    for m in MANIFIESTOS:
        escribir(raiz / m, {**leer(raiz / m), "version": version})
    return version


def novedad(fila):
    try:
        nueva = ultima(fila)
    except (Alto, OSError, KeyError, ValueError) as error:
        return {"id": fila["id"], "error": str(error)}
    if not nueva or all(fila.get(k) == v for k, v in nueva.items()):
        return None
    aviso = {"id": fila["id"], "fija": fila.get("version"), "ultima": nueva["version"], "repo": fila["repo"]}
    if fila["fuente"] == "git":
        aviso["cambios"] = f"{fila['repo']}/compare/{fila.get('commit')}...{nueva['commit']}"
    return aviso


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="orden", required=True)
    sub.add_parser("listar", help="muestra cada repo, su dirección y su versión fija")
    i = sub.add_parser("instalar", help="instala la versión fija e imprime dónde quedó")
    i.add_argument("id")
    y = sub.add_parser("python", help="imprime el Python propio de una herramienta")
    y.add_argument("id")
    sub.add_parser("buscar", help="busca versiones nuevas sin cambiar nada")
    a = sub.add_parser("aplicar", help="instala, prueba y fija la última versión")
    a.add_argument("id")
    a.add_argument("--acepto-licencia", action="store_true")
    args = p.parse_args()
    filas = leer(RAIZ / "herramientas.json")["herramientas"]
    if args.orden == "listar":
        for f in filas:
            print(f"{f['id']:<24}{f['uso']:<10}{f.get('version', 'sistema'):<14}{f['licencia']:<16}{f['repo']}")
    elif args.orden == "instalar":
        print(instalar(buscar_fila({"herramientas": filas}, args.id)))
    elif args.orden == "python":
        print(python_de(instalar(buscar_fila({"herramientas": filas}, args.id))))
    elif args.orden == "buscar":
        with ThreadPoolExecutor(8) as hilos:
            print(json.dumps([n for n in hilos.map(novedad, filas) if n], indent=2, ensure_ascii=False))
    else:
        print(json.dumps(aplicar(args.id, acepto_licencia=args.acepto_licencia), ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Alto as alto:
        sys.exit(str(alto))
