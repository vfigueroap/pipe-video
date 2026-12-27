"""Corre la CLI real de Postiz contra un servidor simulado."""
import json
import re
import shutil
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PureWindowsPath
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import estado as e
import publicar as p

CUENTAS = [{"id": "c-ig", "name": "mi ig", "identifier": "instagram-standalone", "disabled": False},
           {"id": "c-ig2", "name": "mi marca", "identifier": "instagram", "disabled": False},
           {"id": "c-tt", "name": "mi tt", "identifier": "tiktok", "disabled": False}]


class PostizSimulado(BaseHTTPRequestHandler):
    def responder(self, datos, codigo=200):
        cuerpo = json.dumps(datos).encode()
        self.send_response(codigo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_GET(self):
        if getattr(self.server, "sin_clave", False):
            return self.responder({"msg": "Invalid API key"}, 401)
        if "/integrations" in self.path:
            self.responder(CUENTAS)
        else:
            self.responder({"posts": self.server.publicados})

    def do_POST(self):
        cuerpo = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path in self.server.rotas:
            return self.responder({"error": "se cayó"}, 500)
        if self.path.endswith("/upload"):
            nombre = re.search(rb'filename="([^"]+)"', cuerpo).group(1).decode()
            self.server.subidos.append(cuerpo)
            return self.responder({"id": "m1", "path": f"https://hp.example/uploads/{nombre}"})
        if self.server.rechazo:
            return self.responder({"message": self.server.rechazo}, 400)
        envio = json.loads(cuerpo)
        self.server.recibidos.append(envio)
        id_ = f"p{len(self.server.recibidos)}"
        [post] = envio["posts"]
        self.server.publicados.append({"id": id_, "state": "QUEUE", "releaseURL": None, "publishDate": envio["date"], "content": post["value"][0]["content"],
                                       "integration": {"id": post["integration"]["id"]}})
        self.responder([{"postId": id_, "integration": post["integration"]["id"]}])

    def do_DELETE(self):
        id_ = self.path.rsplit("/", 1)[1]
        self.server.publicados = [x for x in self.server.publicados if x["id"] != id_]
        self.responder({"id": id_})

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
        self.servidor.recibidos, self.servidor.publicados, self.servidor.rotas, self.servidor.rechazo = [], [], set(), None
        self.servidor.subidos = []
        self.segundos = 20
        parche = mock.patch.object(p, "datos_video", lambda _: {"segundos": self.segundos})
        parche.start()
        self.addCleanup(parche.stop)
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

    def en_postiz(self, **cambios):
        self.servidor.publicados[-1].update(cambios)

    def aprobar(self, red="instagram", cuenta="c-ig", hora=None, id_=None, **k):
        return p.aprobar(self.datos, id_ or self.id, self.archivo, red, cuenta, "Texto, con coma", "Tres errores", hora or self.hora.isoformat(), **k)

    def test_sube_justo_lo_aprobado(self):
        self.aprobar()
        p.publicar(self.datos, self.id, "c-ig")
        [envio] = self.servidor.recibidos
        [post] = envio["posts"]
        self.assertEqual(envio["date"], self.hora.strftime("%Y-%m-%dT%H:%M:%SZ"))
        self.assertIs(envio["shortLink"], False)
        self.assertEqual(post["integration"], {"id": "c-ig"})
        self.assertEqual(post["value"][0]["content"], "Texto, con coma")
        self.assertEqual(post["value"][0]["image"][0]["path"], "https://hp.example/uploads/final.mp4")
        self.assertEqual(e.video(self.datos, self.id)["publicaciones"]["c-ig"]["post"], "p1")

    def test_al_aprobar_queda_la_duracion_para_las_metricas(self):
        self.segundos = 21.5
        self.aprobar()
        self.assertEqual(e.video(self.datos, self.id)["segundos"], 21.5)

    def test_la_ruta_del_equipo_no_viaja_a_postiz(self):
        # La CLI corta el nombre por "/", así que una ruta de Windows llegaría completa.
        rutas = []
        with mock.patch.object(p, "postiz", lambda orden, ruta: rutas.append(ruta) or {"id": "1", "path": "x"}):
            p.subir_medios({"portada": None}, PureWindowsPath(r"C:\Users\yo\final.mp4"))
        self.assertEqual(rutas, ["C:/Users/yo/final.mp4"])

    def test_tiktok_va_a_la_bandeja_salvo_que_se_apruebe_directo(self):
        self.aprobar("tiktok", "c-tt")
        p.publicar(self.datos, self.id, "c-tt")
        otro = self.listo("Educativo")
        # Mismo texto y cuenta, otro día: es otro video, no un duplicado.
        self.aprobar("tiktok", "c-tt", id_=otro, directo=True, hora=(self.hora + timedelta(days=1)).isoformat())
        p.publicar(self.datos, otro, "c-tt")
        ajustes = [r["posts"][0]["settings"] for r in self.servidor.recibidos]
        self.assertEqual([a["content_posting_method"] for a in ajustes], ["UPLOAD", "DIRECT_POST"])
        self.assertEqual(ajustes[1]["privacy_level"], "PUBLIC_TO_EVERYONE")

    def test_si_cambia_el_archivo_no_sube_nada(self):
        self.aprobar()
        self.archivo.write_bytes(b"otra version")
        with self.assertRaisesRegex(e.Alto, "aprob"):
            p.publicar(self.datos, self.id, "c-ig")
        self.assertEqual(self.servidor.recibidos, [])

    def test_el_mismo_video_en_otra_ruta_sigue_aprobado(self):
        self.aprobar()
        otra = self.archivo.rename(self.datos / "bajado-de-drive.mp4")
        with self.assertRaisesRegex(e.Alto, "--archivo"):
            p.publicar(self.datos, self.id, "c-ig")
        p.publicar(self.datos, self.id, "c-ig", archivo=otra)
        self.assertEqual(len(self.servidor.recibidos), 1)

    def test_otro_video_por_la_opcion_archivo_se_rechaza(self):
        self.aprobar()
        otro = self.datos / "otro.mp4"
        otro.write_bytes(b"otro video")
        with self.assertRaisesRegex(e.Alto, "aprob"):
            p.publicar(self.datos, self.id, "c-ig", archivo=otro)
        self.assertEqual(self.servidor.recibidos, [])

    def test_si_alguien_edita_lo_aprobado_no_sube_nada(self):
        for campo, valor in {"texto": "otro", "hora": "2031-01-01T00:00:00Z", "cuenta": "c-tt", "titulo": "x", "directo": True, "con_ia": True, "portada": 3.0}.items():
            with self.subTest(campo):
                self.aprobar()
                v = e.video(self.datos, self.id)
                v["publicaciones"]["c-ig"][campo] = valor
                e.guardar_video(self.datos, self.id, v)
                with self.assertRaisesRegex(e.Alto, "aprob"):
                    p.publicar(self.datos, self.id, "c-ig")
        self.assertEqual(self.servidor.recibidos, [])

    def test_sin_aprobacion_no_sube(self):
        with self.assertRaisesRegex(e.Alto, "aprob"):
            p.publicar(self.datos, self.id, "c-ig")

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
        p.publicar(self.datos, self.id, "c-ig")
        with self.assertRaisesRegex(e.Alto, "ya"):
            p.publicar(self.datos, self.id, "c-ig")
        with self.assertRaisesRegex(e.Alto, "ya"):
            self.aprobar()
        self.assertEqual(len(self.servidor.recibidos), 1)

    def test_si_falla_la_carga_se_puede_reintentar(self):
        self.aprobar()
        self.servidor.rotas = {"/api/public/v1/upload"}
        with self.assertRaises(e.Alto):
            p.publicar(self.datos, self.id, "c-ig")
        self.servidor.rotas = set()
        p.publicar(self.datos, self.id, "c-ig")
        self.assertEqual(len(self.servidor.recibidos), 1)

    def test_si_no_se_sabe_si_salio_espera_y_recien_ahi_reintenta(self):
        self.aprobar()
        self.servidor.rotas = {"/api/public/v1/posts"}
        with self.assertRaises(e.Alto):
            p.publicar(self.datos, self.id, "c-ig")
        self.servidor.rotas = set()
        with self.assertRaisesRegex(e.Alto, "minutos"):
            p.publicar(self.datos, self.id, "c-ig")
        self.assertEqual(self.servidor.recibidos, [])
        with mock.patch.object(p, "ESPERA", timedelta(0)):
            p.publicar(self.datos, self.id, "c-ig")
        self.assertEqual(len(self.servidor.recibidos), 1)

    def test_si_otra_sesion_ya_lo_subio_no_sale_dos_veces(self):
        self.aprobar()
        vieja = e.video(self.datos, self.id)
        p.publicar(self.datos, self.id, "c-ig")
        # Otra sesión guarda encima una copia anterior al envío.
        e.guardar_video(self.datos, self.id, vieja)
        p.publicar(self.datos, self.id, "c-ig")
        self.assertEqual(len(self.servidor.recibidos), 1)
        self.assertEqual(e.video(self.datos, self.id)["publicaciones"]["c-ig"]["post"], "p1")

    def test_un_rechazo_de_la_red_permite_corregir_y_reintentar(self):
        self.aprobar()
        self.servidor.rechazo = "texto muy largo"
        with self.assertRaisesRegex(e.Alto, "texto muy largo"):
            p.publicar(self.datos, self.id, "c-ig")
        self.servidor.rechazo = None
        self.aprobar()
        p.publicar(self.datos, self.id, "c-ig")
        self.assertEqual(len(self.servidor.recibidos), 1)

    def test_un_video_retirado_no_sale(self):
        self.aprobar()
        e.mover(self.datos, self.id, "Edición")
        with self.assertRaises(e.Alto):
            p.publicar(self.datos, self.id, "c-ig")
        for paso in ("En revisión", "Listo"):
            e.mover(self.datos, self.id, paso)
        with self.assertRaisesRegex(e.Alto, "aprob"):
            p.publicar(self.datos, self.id, "c-ig")
        self.assertEqual(self.servidor.recibidos, [])

    def test_no_se_retira_un_video_que_ya_esta_programado(self):
        self.aprobar()
        p.publicar(self.datos, self.id, "c-ig")
        with self.assertRaisesRegex(e.Alto, "anular"):
            e.mover(self.datos, self.id, "Edición")
        p.anular(self.datos, self.id, "c-ig")
        self.assertEqual(self.servidor.publicados, [])
        e.mover(self.datos, self.id, "Edición")

    def test_lo_ya_publicado_no_se_anula(self):
        self.aprobar()
        p.publicar(self.datos, self.id, "c-ig")
        self.en_postiz(state="PUBLISHED", releaseURL="https://instagram.com/reel/x")
        with self.assertRaisesRegex(e.Alto, "ya se public"):
            p.anular(self.datos, self.id, "c-ig")
        self.assertEqual(len(self.servidor.publicados), 1)

    def test_clase_que_pasa_a_manual_despues_de_aprobar_no_sale(self):
        self.aprobar()
        e.recordar_clase(self.datos, "Educativo", publicar="manual")
        with self.assertRaisesRegex(e.Alto, "mano"):
            p.publicar(self.datos, self.id, "c-ig")

    def test_despues_de_una_red_se_puede_seguir_con_las_demas(self):
        self.aprobar()
        p.publicar(self.datos, self.id, "c-ig")
        self.en_postiz(state="PUBLISHED", releaseURL="https://instagram.com/reel/x")
        p.enlaces(self.datos, self.id)
        self.aprobar("tiktok", "c-tt")
        p.publicar(self.datos, self.id, "c-tt")
        v = e.mover(self.datos, self.id, "Publicado", enlace="https://www.tiktok.com/@yo/video/1")
        self.assertEqual(v["enlaces"], ["https://instagram.com/reel/x", "https://www.tiktok.com/@yo/video/1"])

    def test_dos_cuentas_de_la_misma_red_llevan_cada_una_su_aprobacion(self):
        self.aprobar()
        with self.assertRaisesRegex(e.Alto, "aprob"):
            p.publicar(self.datos, self.id, "c-ig2")
        self.aprobar(cuenta="c-ig2")
        p.publicar(self.datos, self.id, "c-ig")
        p.publicar(self.datos, self.id, "c-ig2")
        self.assertEqual([r["posts"][0]["integration"]["id"] for r in self.servidor.recibidos], ["c-ig", "c-ig2"])
        self.servidor.publicados[0].update(state="PUBLISHED", releaseURL="https://instagram.com/reel/a")
        self.assertEqual(p.enlaces(self.datos, self.id), {"c-ig": "https://instagram.com/reel/a", "c-ig2": "pendiente"})

    def test_con_dos_cuentas_pendientes_el_enlace_exige_decir_cual(self):
        for cuenta in ("c-ig", "c-ig2"):
            self.aprobar(cuenta=cuenta)
            p.publicar(self.datos, self.id, cuenta)
        with self.assertRaisesRegex(e.Alto, "--cuenta"):
            e.mover(self.datos, self.id, "Publicado", enlace="https://instagram.com/reel/b")
        v = e.mover(self.datos, self.id, "Publicado", enlace="https://instagram.com/reel/b", cuenta="c-ig2")
        self.assertEqual(v["publicaciones"]["c-ig2"]["enlace"], "https://instagram.com/reel/b")
        self.assertNotIn("enlace", v["publicaciones"]["c-ig"])

    def test_no_se_aprueba_un_video_que_no_cabe_en_la_red(self):
        for red, segundos in (("facebook", 91), ("x", 141), ("instagram", 2), ("instagram", 901), ("youtube", 901), ("tiktok", 601)):
            self.segundos = segundos
            with self.subTest(red=red, segundos=segundos), self.assertRaisesRegex(e.Alto, red):
                self.aprobar(red, "c")
        self.segundos = 91
        self.aprobar("x", "c")

    def test_no_se_aprueba_si_no_se_puede_medir_la_duracion(self):
        def ilegible(_):
            raise e.Alto("FFmpeg no pudo leer el video")
        with mock.patch.object(p, "datos_video", ilegible), self.assertRaisesRegex(e.Alto, "leer"):
            self.aprobar()
        self.assertEqual(e.video(self.datos, self.id).get("publicaciones", {}), {})

    def test_la_portada_sale_del_video_aprobado(self):
        pedidos = []
        def cuadro(video, segundo, salida):
            pedidos.append((Path(video).read_bytes(), segundo))
            Path(salida).write_bytes(b"jpg")
            return salida
        with mock.patch.object(p, "cuadro", cuadro):
            self.aprobar(portada=4.5)
            p.publicar(self.datos, self.id, "c-ig")
        self.assertEqual(pedidos, [(b"video aprobado", 4.5)])
        imagen = self.servidor.recibidos[0]["posts"][0]["value"][0]["image"][0]
        self.assertEqual((imagen["thumbnail"], imagen["thumbnailTimestamp"]), ("https://hp.example/uploads/portada.jpg", 4500))

    def test_portada_donde_no_se_puede_se_avisa_al_aprobar(self):
        for red, extra in (("facebook", {}), ("x", {}), ("tiktok", {})):
            with self.subTest(red), self.assertRaisesRegex(e.Alto, "portada"):
                self.aprobar(red, "c", portada=1.0, **extra)
        with self.assertRaisesRegex(e.Alto, "portada"):
            self.aprobar(portada=25.0)
        self.aprobar("tiktok", "c-tt", portada=1.0, directo=True)

    def test_publicado_sin_enlace_todavia_espera(self):
        self.aprobar()
        p.publicar(self.datos, self.id, "c-ig")
        for vacio in (None, ""):
            self.en_postiz(state="PUBLISHED", releaseURL=vacio)
            self.assertIn("todavía", p.enlaces(self.datos, self.id)["c-ig"])
        self.assertEqual((e.video(self.datos, self.id)["estado"], e.video(self.datos, self.id)["enlaces"]), ("Listo", []))

    def test_preguntar_por_los_enlaces_no_acumula_copias(self):
        self.aprobar()
        p.publicar(self.datos, self.id, "c-ig")
        copias = lambda: len(list((self.datos / "videos" / self.id).glob("video-*.json")))
        antes = copias()
        p.enlaces(self.datos, self.id)
        self.assertEqual(copias(), antes)

    def test_errores_de_quien_llama_se_explican(self):
        with self.assertRaisesRegex(e.Alto, "hora"):
            self.aprobar(hora="mañana a las 7")
        self.archivo.unlink()
        with self.assertRaisesRegex(e.Alto, "final.mp4"):
            self.aprobar()

    def test_clave_rechazada_dice_que_hacer(self):
        self.servidor.sin_clave = True
        with self.assertRaisesRegex(e.Alto, "POSTIZ_API_KEY"):
            p.postiz("integrations:list")

    def test_titulo_que_la_red_cortaria_se_rechaza_al_aprobar(self):
        for red, largo in (("youtube", 101), ("tiktok", 91)):
            with self.subTest(red), self.assertRaisesRegex(e.Alto, "título"):
                p.aprobar(self.datos, self.id, self.archivo, red, "c", "t", "x" * largo, "ahora")

    def test_la_marca_de_ia_viaja_a_todas_las_redes(self):
        base = {"titulo": "t", "directo": True, "con_ia": True}
        for red in p.REDES:
            with self.subTest(red):
                ajustes = p.ajustes({**base, "red": red})
                self.assertTrue(ajustes.get("made_with_ai") or ajustes.get("video_made_with_ai"))

    def test_cuenta_de_otra_red_se_rechaza(self):
        self.aprobar("instagram", "c-tt")
        with self.assertRaisesRegex(e.Alto, "c-tt"):
            p.publicar(self.datos, self.id, "c-tt")
        self.assertEqual(self.servidor.recibidos, [])

    def test_hora_vencida_o_sin_zona_se_rechaza(self):
        for hora in ("2020-01-01T10:00:00Z", "2031-01-01T10:00:00"):
            with self.subTest(hora), self.assertRaisesRegex(e.Alto, "hora"):
                self.aprobar(hora=hora)

    def test_trae_el_enlace_y_cierra_el_video(self):
        self.aprobar()
        p.publicar(self.datos, self.id, "c-ig")
        self.assertEqual(p.enlaces(self.datos, self.id), {"c-ig": "pendiente"})
        self.en_postiz(state="PUBLISHED", releaseURL="https://instagram.com/reel/x")
        self.assertEqual(p.enlaces(self.datos, self.id), {"c-ig": "https://instagram.com/reel/x"})
        v = e.video(self.datos, self.id)
        self.assertEqual((v["estado"], v["enlaces"]), ("Publicado", ["https://instagram.com/reel/x"]))

    def test_tiktok_en_bandeja_no_cuenta_como_publicado(self):
        self.aprobar("tiktok", "c-tt")
        p.publicar(self.datos, self.id, "c-tt")
        self.en_postiz(state="PUBLISHED", releaseURL="https://www.tiktok.com/messages")
        aviso = p.enlaces(self.datos, self.id)["c-tt"]
        self.assertIn("bandeja", aviso)
        # TikTok solo recibe el título: la persona necesita el texto para pegarlo.
        self.assertIn("Texto, con coma", aviso)
        self.assertEqual(e.video(self.datos, self.id)["estado"], "Listo")

    def test_error_de_la_red_se_informa(self):
        self.aprobar()
        p.publicar(self.datos, self.id, "c-ig")
        self.en_postiz(state="ERROR", error="token vencido")
        self.assertEqual(p.enlaces(self.datos, self.id), {"c-ig": "error: token vencido"})
        self.assertEqual(e.video(self.datos, self.id)["estado"], "Listo")


if __name__ == "__main__":
    unittest.main()
