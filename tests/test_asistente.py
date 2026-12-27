"""Habla con el asistente por HTTP. docker y tailscale son de mentira y anotan cómo los llamaron."""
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
from http.server import BaseHTTPRequestHandler, HTTPServer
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


FALSO = """
import sys, time
from pathlib import Path
base, orden = Path(sys.argv[1]), sys.argv[2:]
with open(base / "ordenes.txt", "a") as f:
    f.write(" ".join(orden) + "\\n")
if orden[1:3] == ["volume", "inspect"] and not (base / "hay-volumen").exists():
    sys.exit(1)
if orden[1] == "funnel" and (base / "pide-permiso").exists():
    print("To enable, visit: https://login.tailscale.com/f/funnel?node=abc", flush=True)
    time.sleep(30)
print({"docker": '{"MemTotal":8589934592}', "tailscale": '{"Self":{"DNSName":"hp.red.ts.net."}}'}[orden[0]])
"""
class Ventana(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.ordenes = self.base / "ordenes.txt"
        (self.base / "falso.py").write_text(FALSO)
        self.instalados = {"docker", "tailscale"}
        abrir = subprocess.Popen

        def abrir_falso(orden, *args, **k):
            if orden[0] in ("docker", "tailscale"):
                if orden[0] not in self.instalados:
                    raise FileNotFoundError(orden[0])
                orden = [sys.executable, str(self.base / "falso.py"), str(self.base), *orden]
            return abrir(orden, *args, **k)

        oficial = self.base / "oficial"
        oficial.mkdir()
        (oficial / "docker-compose.yaml").write_text("services: {}\n")
        for parche in (mock.patch.object(subprocess, "Popen", abrir_falso),
                       mock.patch.object(a, "carpeta_oficial", lambda: oficial),
                       mock.patch.object(a, "comprobar", lambda red, claves: "sin confirmar"),
                       mock.patch.object(a, "ESPERA_TAILSCALE", 1)):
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
        return self.seguir(self.pedir("POST", ruta, {"marca": self.servidor.marca, **campos}))

    def seguir(self, respuesta):
        """Como el navegador: tras una acción, el asistente manda de vuelta a la página."""
        self.assertEqual((respuesta[0], respuesta[2]["Location"]), (303, "/"))
        return self.pedir("GET", "/")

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
        if os.name != "nt":  # En Windows lo protege la carpeta del usuario.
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

    def test_recargar_no_repite_el_aviso_ni_la_accion(self):
        self.entrar()
        self.assertIn('role="status"', self.enviar("/guardar", paso="direccion", POSTIZ_URL="https://hp.red.ts.net")[1])
        self.assertNotIn('role="status"', self.pedir("GET", "/")[1])

    def test_guardar_dos_veces_a_la_vez_no_falla(self):
        self.entrar()
        codigos = []
        hilos = [threading.Thread(target=lambda i=i: codigos.append(self.pedir("POST", "/guardar", {"marca": self.servidor.marca, "paso": "x", "X_CLIENT_ID": f"id{i}", "X_CLIENT_SECRET": "s"})[0])) for i in range(12)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        self.assertEqual(codigos, [303] * 12)
        self.assertRegex(self.env()["X_CLIENT_ID"], r"^id\d+$")

    def test_google_no_esta_listo_sin_los_dos_permisos(self):
        a.escribir_env(self.carpeta / ".env", {"YOUTUBE_CLIENT_ID": "1", "YOUTUBE_CLIENT_SECRET": "2", "YT_REFRESH_TOKEN": "3"})
        hecho = lambda: next(p["hecho"] for p in a.pasos(self.env(), []) if p["id"] == "google")
        self.assertFalse(hecho())
        a.escribir_env(self.carpeta / ".env", {"DRIVE_REFRESH_TOKEN": "4"})
        self.assertTrue(hecho())

    def test_reinstalar_conserva_las_claves_de_la_base_de_datos(self):
        a.preparar(self.carpeta, "https://hp.red.ts.net")
        antes = self.env()
        a.preparar(self.carpeta, "https://hp.red.ts.net")
        self.assertEqual(self.env(), antes)
        for clave in ("JWT_SECRET", "POSTGRES_PASSWORD", "ENCRYPTION_KEY"):
            self.assertGreaterEqual(len(antes[clave]), 32)

    def instalado(self):
        self.entrar()
        self.enviar("/guardar", paso="direccion", POSTIZ_URL="https://hp.red.ts.net/")
        self.enviar("/hacer", accion="instalar")
        self.servidor.tarea.wait(10)

    def postiz(self, codigo):
        """Un Postiz local que acepta o rechaza el registro."""
        recibidos = []

        class Registro(BaseHTTPRequestHandler):
            def do_POST(self):
                recibidos.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.send_response(codigo)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *x):
                pass

        servidor = HTTPServer(("127.0.0.1", 0), Registro)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        parche = mock.patch.object(a, "POSTIZ_LOCAL", f"http://127.0.0.1:{servidor.server_port}")
        parche.start()
        self.addCleanup(parche.stop)
        return recibidos

    def test_instalar_deja_la_direccion_y_levanta_postiz(self):
        self.instalado()
        self.assertEqual((self.env()["POSTIZ_URL"], self.env()["DISABLE_REGISTRATION"]), ("https://hp.red.ts.net", "false"))
        self.assertIn("docker compose up -d", self.ordenes.read_text())

    def test_crea_el_usuario_y_cierra_el_registro_antes_de_salir_a_internet(self):
        self.instalado()
        recibidos = self.postiz(200)
        self.assertNotIn('value="abrir"', self.pedir("GET", "/")[1])
        self.assertIn('role="alert"', self.enviar("/hacer", accion="abrir")[1])
        self.assertNotIn("funnel", self.ordenes.read_text())
        pagina = self.enviar("/hacer", accion="crear_usuario", correo="yo@example.com", clave="clave-larga")[1]
        [(ruta, datos)] = recibidos
        self.assertEqual((ruta, datos["email"], datos["password"], datos["provider"]), ("/api/auth/register", "yo@example.com", "clave-larga", "LOCAL"))
        self.assertEqual(self.env()["DISABLE_REGISTRATION"], "true")
        self.assertNotIn("clave-larga", pagina + (self.carpeta / ".env").read_text())
        self.servidor.tarea.wait(10)
        self.enviar("/hacer", accion="abrir")
        self.assertIn("tailscale funnel --bg 4007", self.ordenes.read_text())

    def test_si_postiz_rechaza_el_usuario_el_registro_sigue_abierto(self):
        self.instalado()
        self.postiz(400)
        self.assertIn('role="alert"', self.enviar("/hacer", accion="crear_usuario", correo="yo@example.com", clave="clave-larga")[1])
        self.assertEqual(self.env()["DISABLE_REGISTRATION"], "false")

    def test_no_guarda_claves_que_no_alcanzaria_a_aplicar(self):
        self.instalado()
        self.servidor.tarea = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.addCleanup(self.servidor.tarea.wait)
        self.addCleanup(self.servidor.tarea.kill)
        self.assertIn('role="alert"', self.enviar("/guardar", paso="x", X_CLIENT_ID="1", X_CLIENT_SECRET="2")[1])
        self.assertNotIn("X_CLIENT_ID", self.env())
        self.enviar("/hacer", accion="cerrar_registro")
        self.assertEqual(self.env()["DISABLE_REGISTRATION"], "false")

    def test_si_falta_un_programa_lo_dice(self):
        self.entrar()
        self.enviar("/guardar", paso="direccion", POSTIZ_URL="https://hp.red.ts.net")
        self.instalados.clear()
        codigo, pagina, _ = self.enviar("/hacer", accion="instalar")
        self.assertEqual(codigo, 200)
        self.assertRegex(pagina, r'role="alert">[^<]*docker')

    def test_la_salida_de_un_programa_que_no_termina_se_lee_en_todo_sistema(self):
        # Al vencer la espera, Python entrega texto en Windows y bytes en los demás.
        for texto in ("Visit https://login.tailscale.com/f/x", b"Visit https://login.tailscale.com/f/x"):
            vencido = subprocess.TimeoutExpired("tailscale", 1, output=texto)
            with self.subTest(type(texto).__name__), mock.patch.object(subprocess, "run", side_effect=vencido), self.assertRaisesRegex(a.Alto, "https://login.tailscale.com/f/x"):
                a.embudo("4007")

    def test_si_tailscale_pide_permiso_muestra_el_enlace(self):
        self.instalado()
        a.escribir_env(self.carpeta / ".env", {"DISABLE_REGISTRATION": "true"})
        (self.base / "pide-permiso").touch()
        self.assertIn("https://login.tailscale.com/f/funnel?node=abc", self.enviar("/hacer", accion="abrir")[1])
        self.assertNotEqual(self.env().get("FUNNEL"), "true")

    def test_no_inventa_claves_nuevas_si_ya_hay_una_base_de_datos(self):
        (self.base / "hay-volumen").touch()
        with self.assertRaisesRegex(a.Alto, "respaldo"):
            a.preparar(self.carpeta, "https://hp.red.ts.net")
        self.assertEqual(self.env(), {})

    def test_direccion_sin_https_se_rechaza(self):
        self.entrar()
        for mala in ("http://hp.red.ts.net", "https://", "hp.red.ts.net/ruta"):
            with self.subTest(mala):
                self.assertIn("role=\"alert\"", self.enviar("/guardar", paso="direccion", POSTIZ_URL=mala)[1])

    def test_propone_la_direccion_de_tailscale(self):
        self.assertIn("https://hp.red.ts.net", self.entrar())

    def test_la_vuelta_de_google_exige_el_pedido_que_hizo_el_asistente(self):
        self.entrar()
        self.assertIn("role=\"alert\"", self.seguir(self.pedir("GET", "/google?code=x&state=inventado"))[1])


@unittest.skipUnless(DOCKER_REAL, "necesita docker compose")
class ComposeReal(unittest.TestCase):
    def test_queda_fijo_privado_y_sin_claves_de_fabrica(self):
        # Sin mirar los volúmenes de este equipo, donde puede haber un Postiz de verdad.
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(a, "salida", lambda *orden: None):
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
            self.assertEqual(postiz["environment"]["NOT_SECURED"], "true")


if __name__ == "__main__":
    unittest.main()
