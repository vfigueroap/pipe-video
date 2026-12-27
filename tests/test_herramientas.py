import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))
import herramientas as h


def git(cwd, *args):
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args],
        cwd=cwd, check=True, capture_output=True, text=True,
    ).stdout.strip()


class RegistroReal(unittest.TestCase):
    def test_cada_repo_tiene_direccion_y_version_fija(self):
        filas = h.leer(RAIZ / "herramientas.json")["herramientas"]
        self.assertEqual(len(filas), len({f["id"] for f in filas}))
        for f in filas:
            with self.subTest(f["id"]):
                self.assertRegex(f["repo"], r"^https://github\.com/[\w.-]+/[\w.-]+$")
                self.assertTrue(f["licencia"])
                if f["fuente"] == "git":
                    self.assertRegex(f["commit"], r"^[0-9a-f]{40}$")
                elif f["fuente"] != "sistema":
                    self.assertRegex(f["version"], r"^\d")

    def test_manifiestos_con_mismo_nombre_y_version(self):
        datos = [json.loads((RAIZ / m).read_text()) for m in h.MANIFIESTOS]
        self.assertEqual({(d["name"], d["version"]) for d in datos}, {("pipe-video", datos[0]["version"])})


class Etiquetas(unittest.TestCase):
    def test_elige_la_version_mayor_e_ignora_lo_que_no_es_version(self):
        self.assertEqual(h.mayor(["showcase-media", "v1.9.0", "v1.10.0", "web", "v2.0.0-beta.1"]), "v1.10.0")

    def test_sin_versiones_devuelve_nada(self):
        self.assertIsNone(h.mayor(["web", "showcase-media"]))


class Actualizar(unittest.TestCase):
    """Usa un repo git real y local: v1 sirve, luego se publica otra versión."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.origen, self.raiz, self.casa = base / "origen", base / "plugin", base / "casa"
        self.origen.mkdir()
        git(self.origen, "init", "-q", "-b", "main")
        self.commit_v1 = self.publicar("v1.0.0", "print('ok')", "MIT")
        for m in h.MANIFIESTOS:
            (self.raiz / m).parent.mkdir(parents=True, exist_ok=True)
            (self.raiz / m).write_text(json.dumps({"name": "pipe-video", "version": "0.1.9"}))
        self.registro = self.raiz / "herramientas.json"
        self.registro.write_text(json.dumps({"herramientas": [{
            "id": "demo", "repo": str(self.origen), "fuente": "git", "seguir": "etiqueta",
            "version": "v1.0.0", "commit": self.commit_v1, "licencia": "MIT",
            "licencia_sha256": h.huella_texto("MIT"), "prueba": ["{python}", "prueba.py"],
        }]}))

    def publicar(self, etiqueta, codigo, licencia):
        (self.origen / "prueba.py").write_text(codigo)
        (self.origen / "LICENSE").write_text(licencia)
        git(self.origen, "add", "-A")
        git(self.origen, "commit", "-q", "-m", etiqueta)
        git(self.origen, "tag", "-a", etiqueta, "-m", etiqueta)
        return git(self.origen, "rev-parse", "HEAD")

    def fila(self):
        return json.loads(self.registro.read_text())["herramientas"][0]

    def test_instalar_deja_el_commit_fijo_aunque_haya_uno_mas_nuevo(self):
        self.publicar("v2.0.0", "print('nuevo')", "MIT")
        destino = h.instalar(self.fila(), self.casa)
        self.assertEqual((destino / "prueba.py").read_text(), "print('ok')")

    def test_instalacion_a_medias_se_rehace(self):
        roto = self.casa / "herramientas" / "demo" / "v1.0.0"
        roto.mkdir(parents=True)
        (roto / "basura").write_text("x")
        destino = h.instalar(self.fila(), self.casa)
        self.assertTrue((destino / "prueba.py").exists())
        self.assertFalse((destino / "basura").exists())

    def test_pip_resuelve_rutas_dentro_de_la_herramienta(self):
        (self.origen / "requisitos.txt").write_text("# sin dependencias\n")
        commit = self.publicar("v1.1.0", "print('ok')", "MIT")
        destino = h.instalar({**self.fila(), "version": "v1.1.0", "commit": commit, "pip": ["-r", "requisitos.txt"]}, self.casa)
        self.assertTrue((destino / ".venv").exists())

    def test_buscar_avisa_la_version_nueva(self):
        nuevo = self.publicar("v2.0.0", "print('nuevo')", "MIT")
        self.assertEqual(h.ultima(self.fila()), {"version": "v2.0.0", "commit": nuevo})

    def test_aplicar_cambia_la_version_fija_y_sube_la_del_plugin(self):
        nuevo = self.publicar("v2.0.0", "print('nuevo')", "MIT")
        h.aplicar("demo", self.raiz, self.casa)
        self.assertEqual((self.fila()["version"], self.fila()["commit"]), ("v2.0.0", nuevo))
        versiones = {json.loads((self.raiz / m).read_text())["version"] for m in h.MANIFIESTOS}
        self.assertEqual(versiones, {"0.1.10"})

    def test_si_la_prueba_falla_no_cambia_nada(self):
        antes = self.registro.read_bytes()
        self.publicar("v2.0.0", "raise SystemExit('roto')", "MIT")
        with self.assertRaisesRegex(h.Alto, "roto"):
            h.aplicar("demo", self.raiz, self.casa)
        self.assertEqual(self.registro.read_bytes(), antes)
        self.assertEqual(json.loads((self.raiz / "plugin.json").read_text())["version"], "0.1.9")

    def test_una_instalacion_que_no_funciona_no_queda_como_lista(self):
        commit = self.publicar("v1.1.0", "raise SystemExit('roto')", "MIT")
        rota = {**self.fila(), "version": "v1.1.0", "commit": commit}
        for _ in range(2):
            with self.assertRaisesRegex(h.Alto, "roto"):
                h.instalar(rota, self.casa)

    def test_la_licencia_se_compara_antes_de_ejecutar_nada(self):
        rastro = self.origen.parent / "se-ejecuto"
        self.publicar("v2.0.0", f"open({str(rastro)!r}, 'w')", "AGPL")
        with self.assertRaisesRegex(h.Alto, "licencia"):
            h.aplicar("demo", self.raiz, self.casa)
        self.assertFalse(rastro.exists())

    def test_licencia_distinta_se_detiene_hasta_aceptarla(self):
        self.publicar("v2.0.0", "print('nuevo')", "AGPL")
        with self.assertRaisesRegex(h.Alto, "licencia"):
            h.aplicar("demo", self.raiz, self.casa)
        self.assertEqual(self.fila()["version"], "v1.0.0")
        h.aplicar("demo", self.raiz, self.casa, acepto_licencia=True)
        self.assertEqual(self.fila()["licencia_sha256"], h.huella_texto("AGPL"))

    def test_sin_novedad_no_toca_el_plugin(self):
        antes = self.registro.read_bytes()
        self.assertIsNone(h.aplicar("demo", self.raiz, self.casa))
        self.assertEqual(self.registro.read_bytes(), antes)


if __name__ == "__main__":
    unittest.main()
