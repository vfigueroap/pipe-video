"""Corre la CLI real de Postiz contra un servidor simulado."""
import json
import shutil
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import estado as e
import publicar as p

CUENTAS = [{"id": "c-ig", "name": "mi ig", "identifier": "instagram-standalone", "disabled": False},
           {"id": "c-tt", "name": "mi tt", "identifier": "tiktok", "disabled": False}]


class PostizSimulado(BaseHTTPRequestHandler):
    def responder(self, datos, codigo=200):
        cuerpo = json.dumps(datos).encode()
        self.send_response(codigo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_GET(self):
        if "/integrations" in self.path:
            self.responder(CUENTAS)
        else:
            self.responder({"posts": self.server.publicados})

    def do_POST(self):
        cuerpo = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path in self.server.rotas:
            return self.responder({"error": "se cayó"}, 500)
        if self.path.endswith("/upload"):
            return self.responder({"id": "m1", "path": "https://hp.example/uploads/a.mp4"})
        self.server.recibidos.append(json.loads(cuerpo))
        self.responder([{"postId": "p1", "integration": self.server.recibidos[-1]["posts"][0]["integration"]["id"]}])

    def log_message(self, *a):
        pass


@unittest.skipUnless(shutil.which("npm"), "necesita npm para la CLI de Postiz")
class Publicar(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.datos = Path(tmp.name)
        self.archivo = self.datos / "final.mp4"
        self.archivo.write_bytes(b"video aprobado")
        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), PostizSimulado)
        self.servidor.recibidos, self.servidor.publicados, self.servidor.rotas = [], [], set()
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()
        self.addCleanup(self.servidor.server_close)
        self.addCleanup(self.servidor.shutdown)
        entorno = mock.patch.dict("os.environ", {"POSTIZ_API_KEY": "k", "HOME": tmp.name,
                                                 "POSTIZ_API_URL": f"http://127.0.0.1:{self.servidor.server_port}/api"})
        entorno.start()
        self.addCleanup(entorno.stop)
        e.recordar_clase(self.datos, "Educativo")
        self.id = self.listo("Educativo")
        self.hora = (datetime.now(timezone.utc) + timedelta(hours=2)).replace(microsecond=0)

    def listo(self, clase):
        id_ = e.nuevo(self.datos, "tres errores", clase, "animado")
        for paso in ("Con guion", "Edición", "En revisión", "Listo"):
            e.mover(self.datos, id_, paso)
        return id_

    def aprobar(self, red="instagram", cuenta="c-ig", hora=None, id_=None, **k):
        return p.aprobar(self.datos, id_ or self.id, self.archivo, red, cuenta, "Texto, con coma", "Tres errores", hora or self.hora.isoformat(), **k)

    def test_sube_justo_lo_aprobado(self):
        self.aprobar()
        p.publicar(self.datos, self.id, "instagram")
        [envio] = self.servidor.recibidos
        [post] = envio["posts"]
        self.assertEqual(envio["date"], self.hora.strftime("%Y-%m-%dT%H:%M:%SZ"))
        self.assertIs(envio["shortLink"], False)
        self.assertEqual(post["integration"], {"id": "c-ig"})
        self.assertEqual(post["value"][0]["content"], "Texto, con coma")
        self.assertEqual(post["value"][0]["image"][0]["path"], "https://hp.example/uploads/a.mp4")
        self.assertEqual(e.video(self.datos, self.id)["publicaciones"]["instagram"]["post"], "p1")

    def test_tiktok_va_a_la_bandeja_salvo_que_se_apruebe_directo(self):
        self.aprobar("tiktok", "c-tt")
        p.publicar(self.datos, self.id, "tiktok")
        otro = self.listo("Educativo")
        self.aprobar("tiktok", "c-tt", id_=otro, directo=True)
        p.publicar(self.datos, otro, "tiktok")
        ajustes = [r["posts"][0]["settings"] for r in self.servidor.recibidos]
        self.assertEqual([a["content_posting_method"] for a in ajustes], ["UPLOAD", "DIRECT_POST"])
        self.assertEqual(ajustes[1]["privacy_level"], "PUBLIC_TO_EVERYONE")

    def test_si_cambia_el_archivo_no_sube_nada(self):
        self.aprobar()
        self.archivo.write_bytes(b"otra version")
        with self.assertRaisesRegex(e.Alto, "aprob"):
            p.publicar(self.datos, self.id, "instagram")
        self.assertEqual(self.servidor.recibidos, [])

    def test_el_mismo_video_en_otra_ruta_sigue_aprobado(self):
        self.aprobar()
        otra = self.archivo.rename(self.datos / "bajado-de-drive.mp4")
        with self.assertRaisesRegex(e.Alto, "--archivo"):
            p.publicar(self.datos, self.id, "instagram")
        p.publicar(self.datos, self.id, "instagram", archivo=otra)
        self.assertEqual(len(self.servidor.recibidos), 1)

    def test_otro_video_por_la_opcion_archivo_se_rechaza(self):
        self.aprobar()
        otro = self.datos / "otro.mp4"
        otro.write_bytes(b"otro video")
        with self.assertRaisesRegex(e.Alto, "aprob"):
            p.publicar(self.datos, self.id, "instagram", archivo=otro)
        self.assertEqual(self.servidor.recibidos, [])

    def test_si_alguien_edita_lo_aprobado_no_sube_nada(self):
        for campo, valor in {"texto": "otro", "hora": "2031-01-01T00:00:00Z", "cuenta": "c-tt", "titulo": "x", "directo": True, "con_ia": True}.items():
            with self.subTest(campo):
                self.aprobar()
                v = e.video(self.datos, self.id)
                v["publicaciones"]["instagram"][campo] = valor
                e.guardar_video(self.datos, self.id, v)
                with self.assertRaisesRegex(e.Alto, "aprob"):
                    p.publicar(self.datos, self.id, "instagram")
        self.assertEqual(self.servidor.recibidos, [])

    def test_sin_aprobacion_no_sube(self):
        with self.assertRaisesRegex(e.Alto, "aprob"):
            p.publicar(self.datos, self.id, "instagram")

    def test_no_se_aprueba_un_video_que_no_paso_la_revision(self):
        id_ = e.nuevo(self.datos, "a medias", "Educativo", "animado")
        with self.assertRaisesRegex(e.Alto, "Listo"):
            self.aprobar(id_=id_)

    def test_clase_manual_nunca_se_sube(self):
        e.recordar_clase(self.datos, "Clipping", publicar="manual")
        with self.assertRaisesRegex(e.Alto, "mano"):
            self.aprobar(id_=self.listo("Clipping"))

    def test_no_sube_dos_veces(self):
        self.aprobar()
        p.publicar(self.datos, self.id, "instagram")
        with self.assertRaisesRegex(e.Alto, "ya"):
            p.publicar(self.datos, self.id, "instagram")
        with self.assertRaisesRegex(e.Alto, "ya"):
            self.aprobar()
        self.assertEqual(len(self.servidor.recibidos), 1)

    def test_si_falla_la_carga_se_puede_reintentar(self):
        self.aprobar()
        self.servidor.rotas = {"/api/public/v1/upload"}
        with self.assertRaises(e.Alto):
            p.publicar(self.datos, self.id, "instagram")
        self.servidor.rotas = set()
        p.publicar(self.datos, self.id, "instagram")
        self.assertEqual(len(self.servidor.recibidos), 1)

    def test_si_no_se_sabe_si_salio_no_reintenta_a_ciegas(self):
        self.aprobar()
        self.servidor.rotas = {"/api/public/v1/posts"}
        with self.assertRaises(e.Alto):
            p.publicar(self.datos, self.id, "instagram")
        self.servidor.rotas = set()
        with self.assertRaisesRegex(e.Alto, "Postiz"):
            p.publicar(self.datos, self.id, "instagram")
        self.assertEqual(self.servidor.recibidos, [])

    def test_cuenta_de_otra_red_se_rechaza(self):
        self.aprobar("instagram", "c-tt")
        with self.assertRaisesRegex(e.Alto, "c-tt"):
            p.publicar(self.datos, self.id, "instagram")
        self.assertEqual(self.servidor.recibidos, [])

    def test_hora_vencida_o_sin_zona_se_rechaza(self):
        for hora in ("2020-01-01T10:00:00Z", "2031-01-01T10:00:00"):
            with self.subTest(hora), self.assertRaisesRegex(e.Alto, "hora"):
                self.aprobar(hora=hora)

    def test_trae_el_enlace_y_cierra_el_video(self):
        self.aprobar()
        p.publicar(self.datos, self.id, "instagram")
        self.assertEqual(p.enlaces(self.datos, self.id), {"instagram": "pendiente"})
        self.servidor.publicados = [{"id": "p1", "state": "PUBLISHED", "releaseURL": "https://instagram.com/reel/x"}]
        self.assertEqual(p.enlaces(self.datos, self.id), {"instagram": "https://instagram.com/reel/x"})
        v = e.video(self.datos, self.id)
        self.assertEqual((v["estado"], v["enlaces"]), ("Publicado", ["https://instagram.com/reel/x"]))

    def test_tiktok_en_bandeja_no_cuenta_como_publicado(self):
        self.aprobar("tiktok", "c-tt")
        p.publicar(self.datos, self.id, "tiktok")
        self.servidor.publicados = [{"id": "p1", "state": "PUBLISHED", "releaseURL": "https://www.tiktok.com/messages"}]
        self.assertIn("bandeja", p.enlaces(self.datos, self.id)["tiktok"])
        self.assertEqual(e.video(self.datos, self.id)["estado"], "Listo")

    def test_error_de_la_red_se_informa(self):
        self.aprobar()
        p.publicar(self.datos, self.id, "instagram")
        self.servidor.publicados = [{"id": "p1", "state": "ERROR", "error": "token vencido", "releaseURL": None}]
        self.assertEqual(p.enlaces(self.datos, self.id), {"instagram": "error: token vencido"})
        self.assertEqual(e.video(self.datos, self.id)["estado"], "Listo")


if __name__ == "__main__":
    unittest.main()
