import json
import sys
import tempfile
import threading
import unittest
import urllib.parse
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import estado as e
import metricas as m


def etiqueta(nombre, total):
    return {"label": nombre, "percentageChange": 0, "data": [{"total": str(total), "date": "2027-01-01"}]}


class DePostiz(unittest.TestCase):
    def test_instagram_trae_tiempo_medio_y_salto(self):
        r = [etiqueta("Views", 1200), etiqueta("Reach", 900), etiqueta("Saves", 30), etiqueta("Shares", 12), etiqueta("Average Seconds Watched", 8.4), etiqueta("Skip Rate", 41.5)]
        self.assertEqual(m.de_postiz(r), {"vistas": 1200, "alcance": 900, "guardados": 30, "compartidos": 12, "tiempo_medio_s": 8.4, "salto_3s": 41.5})

    def test_x_suma_reposts_y_citas(self):
        r = [etiqueta("Impressions", 500), etiqueta("Retweets", 3), etiqueta("Quotes", 2), etiqueta("Replies", 4), etiqueta("Bookmarks", 6)]
        self.assertEqual(m.de_postiz(r), {"vistas": 500, "compartidos": 5, "comentarios": 4, "guardados": 6})

    def test_publicacion_sin_conectar_se_explica(self):
        with self.assertRaisesRegex(e.Alto, "posts:connect"):
            m.de_postiz({"missing": True})


class GoogleSimulado(BaseHTTPRequestHandler):
    def responder(self, datos):
        cuerpo = json.dumps(datos).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.responder({"access_token": "vigente"})

    def do_GET(self):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
        assert self.headers["Authorization"] == "Bearer vigente" and q["filters"] == "video==abc123"
        if q.get("dimensions") == "elapsedVideoTimeRatio":
            # Video de 20 s: el segundo 3 cae en 0.15.
            self.responder({"rows": [[0.01, 1.2], [0.15, 0.7], [0.5, 0.5], [1.0, 0.32]]})
        else:
            nombres = q["metrics"].split(",")
            valores = {"views": 1000, "averageViewDuration": 11, "averageViewPercentage": 55.0, "likes": 50, "comments": 5, "shares": 9, "subscribersGained": 4}
            self.responder({"rows": [[valores[n] for n in nombres]]})

    def log_message(self, *a):
        pass


class DeYouTube(unittest.TestCase):
    def test_retencion_por_video(self):
        s = ThreadingHTTPServer(("127.0.0.1", 0), GoogleSimulado)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        base = f"http://127.0.0.1:{s.server_port}/"
        claves = {"YT_CLIENT_ID": "a", "YT_CLIENT_SECRET": "b", "YT_REFRESH_TOKEN": "c"}
        with mock.patch.dict("os.environ", claves), mock.patch.object(m, "PERMISO", base), mock.patch.object(m, "INFORMES", base):
            r = m.de_youtube("abc123")
        self.assertEqual({k: r[k] for k in ("vistas", "tiempo_medio_s", "porcentaje_medio", "retencion_3s", "completas_pct", "seguidores")},
                         {"vistas": 1000, "tiempo_medio_s": 11, "porcentaje_medio": 55.0, "retencion_3s": 70.0, "completas_pct": 32.0, "seguidores": 4})
        self.assertEqual(len(r["curva"]), 4)

    def test_saca_el_id_de_cualquier_enlace(self):
        for url in ("https://youtu.be/abc123?si=x", "https://www.youtube.com/watch?v=abc123&t=1", "https://youtube.com/shorts/abc123"):
            self.assertEqual(m.id_youtube(url), "abc123")


class Diagnostico(unittest.TestCase):
    def otras(self, n=30, **k):
        return [{"vistas": 1000, "salto_3s": 40, "porcentaje_medio": 50, "guardados": 20, "compartidos": 10, **k} for _ in range(n)]

    def test_dice_que_parte_fallo(self):
        casos = {"hook": {"salto_3s": 60}, "desarrollo": {"porcentaje_medio": 30}, "llamada a la acción": {"guardados": 2, "compartidos": 1}, "nada": {}}
        for esperado, cambio in casos.items():
            with self.subTest(esperado):
                r = m.diagnosticar({**self.otras(1)[0], **cambio}, self.otras())
                self.assertEqual((r["fallo"], r["certeza"]), (esperado, "patrón"))

    def test_multiplo_contra_la_mediana_no_contra_el_promedio(self):
        otras = self.otras(4) + [{"vistas": 1_000_000}]
        self.assertEqual(m.diagnosticar({"vistas": 2500}, otras)["multiplo"], 2.5)

    def test_con_menos_de_30_videos_es_una_pista(self):
        self.assertEqual(m.diagnosticar(self.otras(1)[0], self.otras(29))["certeza"], "pista")

    def test_sin_retencion_no_inventa_un_culpable(self):
        r = m.diagnosticar({"vistas": 100}, self.otras())
        self.assertIsNone(r["fallo"])
        self.assertIn("salto_3s o retencion_3s", r["faltan"])

    def test_sin_historial_no_compara(self):
        r = m.diagnosticar(self.otras(1)[0], self.otras(2))
        self.assertIsNone(r["multiplo"])
        self.assertIsNone(r["fallo"])


class Registro(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.datos = Path(tmp.name)
        e.recordar_clase(self.datos, "Educativo")

    def publicado(self, hace, enlace="https://www.tiktok.com/@yo/video/1"):
        id_ = e.nuevo(self.datos, "v", "Educativo", "animado")
        for paso in ("Con guion", "Edición", "En revisión", "Listo"):
            e.mover(self.datos, id_, paso)
        v = e.mover(self.datos, id_, "Publicado", enlace=enlace)
        v["publicado"] = (date.today() - timedelta(days=hace)).isoformat()
        e.guardar_video(self.datos, id_, v)
        return id_

    def test_avisa_que_videos_toca_medir(self):
        _, tres, nueve = self.publicado(0), self.publicado(3), self.publicado(9)
        m.anotar(self.datos, nueve, "tiktok", {"vistas": 1})
        self.assertEqual(m.pendientes(self.datos), [{"id": tres, "red": "tiktok", "hito": 3, "enlace": "https://www.tiktok.com/@yo/video/1"}])

    def test_informe_compara_solo_misma_red_y_mismo_hito(self):
        ids = [self.publicado(7) for _ in range(4)]
        for id_, vistas in zip(ids, (100, 100, 100, 300)):
            m.anotar(self.datos, id_, "tiktok", {"vistas": vistas})
        joven = self.publicado(1)
        m.anotar(self.datos, joven, "tiktok", {"vistas": 5})
        filas = {f["id"]: f for f in m.informe(self.datos)}
        self.assertEqual(filas[ids[3]]["multiplo"], 3.0)
        self.assertEqual(filas[ids[3]]["comparado_con"], 3)
        self.assertIsNone(filas[joven]["multiplo"])

    def test_informe_muestra_el_hook_y_la_prueba_de_cada_video(self):
        id_ = self.publicado(3)
        e.apuntar(self.datos, id_, hook="Perdí $200.000", prueba="hook con cifra")
        m.anotar(self.datos, id_, "tiktok", {"vistas": 1})
        [f] = m.informe(self.datos)
        self.assertEqual((f["hook"], f["prueba"]), ("Perdí $200.000", "hook con cifra"))

    def test_no_se_mide_un_video_sin_publicar(self):
        id_ = e.nuevo(self.datos, "v", "Educativo", "animado")
        with self.assertRaisesRegex(e.Alto, "public"):
            m.anotar(self.datos, id_, "tiktok", {"vistas": 1})


if __name__ == "__main__":
    unittest.main()
