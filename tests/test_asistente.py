"""Habla con el asistente por HTTP. docker y tailscale son programas de mentira que anotan cómo los llamaron."""
import http.client
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))
import asistente as a

DOCKER_REAL = shutil.which("docker")


class Claves(unittest.TestCase):
    def test_veredicto_segun_la_respuesta_de_cada_red(self):
        casos = [({"error": "invalid_client"}, "rechazada"), ({"error": "invalid_grant"}, "confirmada"),
                 ({"access_token": "t"}, "confirmada"), ({"error": {"message": "Error validating client secret."}}, "rechazada"),
                 ({"error": "server_error"}, "sin confirmar")]
        for respuesta, esperado in casos:
            with self.subTest(respuesta):
                self.assertEqual(a.veredicto(respuesta), esperado)


@unittest.skipIf(os.name == "nt", "los programas de mentira son scripts de sh")
class Ventana(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.ordenes = self.base / "ordenes.txt"
        falsos = self.base / "bin"
        falsos.mkdir()
        for nombre, salida in (("docker", '{"MemTotal":8589934592}'), ("tailscale", '{"Self":{"DNSName":"hp.red.ts.net."}}')):
            (falsos / nombre).write_text(f"#!/bin/sh\necho {nombre} \"$@\" >> '{self.ordenes}'\necho '{salida}'\n")
            (falsos / nombre).chmod(0o755)
        oficial = self.base / "oficial"
        oficial.mkdir()
        (oficial / "docker-compose.yaml").write_text("services: {}\n")
        for parche in (mock.patch.dict(os.environ, {"PATH": f"{falsos}:{os.environ['PATH']}"}),
                       mock.patch.object(a, "carpeta_oficial", lambda: oficial),
                       mock.patch.object(a, "comprobar", lambda red, claves: "sin confirmar")):
            parche.start()
            self.addCleanup(parche.stop)
        self.carpeta = self.base / "postiz"
        self.servidor = a.crear(self.carpeta, puerto=0)
        self.puerto = self.servidor.server_port
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()
        self.addCleanup(self.servidor.server_close)
        self.addCleanup(self.servidor.shutdown)
        self.galleta = None

    def pedir(self, metodo, ruta, campos=None, **cabeceras):
        c = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=10)
        self.addCleanup(c.close)
        if self.galleta:
            cabeceras.setdefault("Cookie", self.galleta)
        cuerpo = urllib.parse.urlencode(campos) if campos is not None else None
        if cuerpo is not None:
            cabeceras["Content-Type"] = "application/x-www-form-urlencoded"
        c.request(metodo, ruta, cuerpo, cabeceras)
        r = c.getresponse()
        return r.status, r.read().decode(), r.headers

    def entrar(self):
        _, _, cabeceras = self.pedir("GET", "/?llave=" + self.servidor.llave)
        self.galleta = cabeceras["Set-Cookie"].split(";")[0]
        return self.pedir("GET", "/")[1]

    def enviar(self, ruta, **campos):
        return self.pedir("POST", ruta, {"marca": self.servidor.marca, **campos})

    def env(self):
        return a.leer_env(self.carpeta / ".env")

    def test_sin_la_llave_no_entra_nadie(self):
        self.assertEqual(self.pedir("GET", "/")[0], 403)
        self.assertEqual(self.pedir("GET", "/?llave=otra")[0], 403)
        self.assertEqual(self.pedir("POST", "/guardar", {"paso": "x"})[0], 403)

    def test_la_llave_sirve_una_sola_vez(self):
        self.entrar()
        self.galleta = None
        self.assertEqual(self.pedir("GET", "/?llave=" + self.servidor.llave)[0], 403)

    def test_rechaza_otro_dominio_que_apunte_a_este_equipo(self):
        self.entrar()
        self.assertEqual(self.pedir("GET", "/", Host="malo.example")[0], 403)

    def test_rechaza_formularios_de_otra_pagina(self):
        self.entrar()
        self.assertEqual(self.pedir("POST", "/guardar", {"paso": "x", "X_CLIENT_ID": "a"})[0], 403)

    def test_guarda_las_claves_en_privado_y_no_las_vuelve_a_mostrar(self):
        self.entrar()
        self.enviar("/guardar", paso="x", X_CLIENT_ID="cliente-1", X_CLIENT_SECRET="secreto-1")
        self.assertEqual(self.env()["X_CLIENT_SECRET"], "secreto-1")
        self.assertEqual(stat.S_IMODE((self.carpeta / ".env").stat().st_mode), 0o600)
        self.assertNotIn("secreto-1", self.pedir("GET", "/")[1])

    def test_solo_guarda_los_campos_del_paso(self):
        self.entrar()
        self.enviar("/guardar", paso="x", X_CLIENT_ID="1", X_CLIENT_SECRET="2", JWT_SECRET="pisado")
        self.assertNotIn("JWT_SECRET", self.env())

    def test_rechaza_una_clave_que_romperia_el_archivo(self):
        self.entrar()
        for malo in ("a\nJWT_SECRET=x", "a'b"):
            with self.subTest(malo):
                pagina = self.enviar("/guardar", paso="x", X_CLIENT_ID=malo, X_CLIENT_SECRET="2")[1]
                self.assertIn("role=\"alert\"", pagina)
                self.assertEqual(self.env(), {})

    def test_casilla_vacia_conserva_la_clave_anterior(self):
        self.entrar()
        self.enviar("/guardar", paso="x", X_CLIENT_ID="1", X_CLIENT_SECRET="2")
        self.enviar("/guardar", paso="x", X_CLIENT_ID="3", X_CLIENT_SECRET="")
        self.assertEqual((self.env()["X_CLIENT_ID"], self.env()["X_CLIENT_SECRET"]), ("3", "2"))

    def test_tras_un_error_queda_abierto_el_paso_donde_ocurrio(self):
        self.entrar()
        pagina = self.enviar("/guardar", paso="meta", FACEBOOK_APP_ID="1", FACEBOOK_APP_SECRET="")[1]
        [abierto] = re.findall(r"<details open>.*?<h2>\d+\. (.*?)</h2>", pagina, re.S)
        self.assertIn("Meta", abierto)

    def test_reinstalar_conserva_las_claves_de_la_base_de_datos(self):
        a.preparar(self.carpeta, "https://hp.red.ts.net")
        antes = self.env()
        a.preparar(self.carpeta, "https://hp.red.ts.net")
        self.assertEqual(self.env(), antes)
        for clave in ("JWT_SECRET", "POSTGRES_PASSWORD", "ENCRYPTION_KEY"):
            self.assertGreaterEqual(len(antes[clave]), 32)

    def test_instalar_y_cerrar_el_registro(self):
        self.entrar()
        self.enviar("/guardar", paso="direccion", POSTIZ_URL="https://hp.red.ts.net/")
        self.enviar("/hacer", accion="instalar")
        self.servidor.tarea.wait(10)
        self.assertEqual(self.env()["POSTIZ_URL"], "https://hp.red.ts.net")
        self.assertEqual(self.env().get("DISABLE_REGISTRATION"), "false")
        self.enviar("/hacer", accion="cerrar_registro")
        self.servidor.tarea.wait(10)
        self.assertEqual(self.env()["DISABLE_REGISTRATION"], "true")
        self.assertEqual(self.ordenes.read_text().count("docker compose up -d"), 2)

    def test_direccion_sin_https_se_rechaza(self):
        self.entrar()
        for mala in ("http://hp.red.ts.net", "https://", "hp.red.ts.net/ruta"):
            with self.subTest(mala):
                self.assertIn("role=\"alert\"", self.enviar("/guardar", paso="direccion", POSTIZ_URL=mala)[1])

    def test_propone_la_direccion_de_tailscale(self):
        self.assertIn("https://hp.red.ts.net", self.entrar())

    def test_la_vuelta_de_google_exige_el_pedido_que_hizo_el_asistente(self):
        self.entrar()
        self.assertIn("role=\"alert\"", self.pedir("GET", "/google?code=x&state=inventado")[1])


@unittest.skipUnless(DOCKER_REAL, "necesita docker compose")
class ComposeReal(unittest.TestCase):
    def test_queda_fijo_privado_y_sin_claves_de_fabrica(self):
        with tempfile.TemporaryDirectory() as tmp:
            carpeta = Path(tmp) / "postiz"
            a.preparar(carpeta, "https://hp.red.ts.net")
            r = subprocess.run([DOCKER_REAL, "compose", "config", "--format", "json"], cwd=carpeta, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            servicios = json.loads(r.stdout)["services"]
            postiz = servicios["postiz"]
            self.assertRegex(postiz["image"], r":v\d+\.\d+\.\d+$")
            self.assertEqual([(p["host_ip"], p["published"]) for p in postiz["ports"]], [("127.0.0.1", "4007")])
            clave = a.leer_env(carpeta / ".env")["POSTGRES_PASSWORD"]
            self.assertIn(clave, postiz["environment"]["DATABASE_URL"])
            self.assertEqual(servicios["postiz-postgres"]["environment"]["POSTGRES_PASSWORD"], clave)
            self.assertNotRegex(r.stdout, r"postiz-password|just type random")
            self.assertEqual(postiz["environment"]["ENCRYPTION_PROVIDER"], "local")


if __name__ == "__main__":
    unittest.main()
