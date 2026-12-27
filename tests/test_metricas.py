import json
import sys
import tempfile
import threading
import unittest
import urllib.parse
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import estado as e
import metricas as m


TIKTOK = "https://www.tiktok.com/@yo/video/1"


def etiqueta(nombre, total):
    return {"label": nombre, "percentageChange": 0, "data": [{"total": str(total), "date": "2027-01-01"}]}


class DePostiz(unittest.TestCase):
    def test_instagram_trae_tiempo_medio_y_salto(self):
        r = [etiqueta("Views", 1200), etiqueta("Reach", 900), etiqueta("Saves", 30), etiqueta("Shares", 9), etiqueta("Reposts", 3), etiqueta("Follows", 4), etiqueta("Average Seconds Watched", 8.4), etiqueta("Skip Rate", 41.5)]
        self.assertEqual(m.de_postiz(r), {"vistas": 1200, "alcance": 900, "guardados": 30, "compartidos": 12, "seguidores": 4, "tiempo_medio_s": 8.4, "salto_3s": 41.5})

    def test_x_suma_reposts_y_citas(self):
        r = [etiqueta("Impressions", 500), etiqueta("Retweets", 3), etiqueta("Quotes", 2), etiqueta("Replies", 4), etiqueta("Bookmarks", 6)]
        self.assertEqual(m.de_postiz(r), {"vistas": 500, "compartidos": 5, "comentarios": 4, "guardados": 6})

    def test_facebook_trae_las_vistas_aunque_solo_mande_reproducciones(self):
        self.assertEqual(m.de_postiz([etiqueta("Plays", 700), etiqueta("Reactions", 9)]), {"vistas": 700, "likes": 9})
        self.assertEqual(m.de_postiz([etiqueta("Views", 500), etiqueta("Plays", 700)]), {"vistas": 500})

    def test_respuesta_vacia_no_cuenta_como_medicion(self):
        with self.assertRaisesRegex(e.Alto, "no entregó"):
            m.de_postiz([])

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

    def test_tiempo_medio_cero_no_rompe(self):
        respuestas = iter([{"access_token": "x"}, {"rows": [[3, 0, 1.0, 0, 0, 0, 0]]}, {"rows": [[0.01, 1.0], [1.0, 0.0]]}])
        claves = {"YT_CLIENT_ID": "a", "YT_CLIENT_SECRET": "b", "YT_REFRESH_TOKEN": "c"}
        with mock.patch.dict("os.environ", claves), mock.patch.object(m, "pedir", lambda *a, **k: next(respuestas)):
            self.assertEqual(m.de_youtube("x")["vistas"], 3)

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

    def test_sin_los_primeros_segundos_igual_orienta(self):
        # TikTok no entrega el dato de los 3 segundos: se dice lo que se sabe, sin elegir culpable.
        base = {"vistas": 1000, "porcentaje_medio": 50, "compartidos": 20}
        otras = [dict(base) for _ in range(30)]
        for cambio, esperado in (({"porcentaje_medio": 20}, "hook o desarrollo"), ({"compartidos": 2}, "llamada a la acción"), ({}, "nada")):
            with self.subTest(esperado):
                r = m.diagnosticar({**base, **cambio}, otras)
                self.assertEqual(r["fallo"], esperado)
                self.assertIn("salto_3s o retencion_3s", r["faltan"])

    def test_segundos_sueltos_no_culpan_al_desarrollo(self):
        # Un video corto visto entero dura menos segundos que uno largo visto a medias.
        otras = [{"vistas": 1000, "salto_3s": 40, "tiempo_medio_s": 20, "guardados": 20} for _ in range(30)]
        r = m.diagnosticar({"vistas": 1000, "salto_3s": 40, "tiempo_medio_s": 9, "guardados": 20}, otras)
        self.assertIsNone(r["fallo"])
        self.assertIn("porcentaje_medio", r["faltan"])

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

    def publicado(self, hace, enlace=TIKTOK):
        id_ = e.nuevo(self.datos, "v", "Educativo", "animado")
        for paso in ("Con guion", "Edición", "En revisión", "Listo"):
            e.mover(self.datos, id_, paso)
        v = e.mover(self.datos, id_, "Publicado", enlace=enlace)
        v["publicado"] = (date.today() - timedelta(days=hace)).isoformat()
        e.guardar_video(self.datos, id_, v)
        return id_

    def test_avisa_que_videos_toca_medir(self):
        _, tres, nueve = self.publicado(0), self.publicado(3), self.publicado(9)
        m.anotar(self.datos, nueve, TIKTOK, {"vistas": 1})
        self.assertEqual(m.pendientes(self.datos), [{"id": tres, "red": "tiktok", "hito": 3, "enlace": TIKTOK}])

    def test_anotar_completa_la_medicion_sin_borrar_lo_automatico(self):
        id_ = self.publicado(3)
        m.anotar(self.datos, id_, TIKTOK, {"vistas": 5200, "compartidos": 8})
        m.anotar(self.datos, id_, TIKTOK, {"completas_pct": 21})
        [medicion] = m.mediciones(self.datos, id_)
        self.assertEqual((medicion["vistas"], medicion["compartidos"], medicion["completas_pct"]), (5200, 8, 21))

    def test_con_la_duracion_los_segundos_pasan_a_porcentaje(self):
        id_ = self.publicado(3)
        v = e.video(self.datos, id_)
        e.guardar_video(self.datos, id_, {**v, "segundos": 20})
        self.assertEqual(m.anotar(self.datos, id_, TIKTOK, {"tiempo_medio_s": 9})["porcentaje_medio"], 45)

    def en_cuenta(self, cuenta, vistas, hace=7, enlace=TIKTOK):
        id_ = self.publicado(hace, enlace)
        v = e.video(self.datos, id_)
        v["publicaciones"] = {cuenta: {"red": "tiktok", "cuenta": cuenta, "enlace": enlace, "hora": self.hora(days=hace)}}
        e.guardar_video(self.datos, id_, v)
        m.anotar(self.datos, id_, enlace, {"vistas": vistas})
        return id_

    def hora(self, **hace):
        return (datetime.now(timezone.utc) - timedelta(**hace)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def test_cada_red_cuenta_los_dias_desde_su_propia_publicacion(self):
        id_ = self.publicado(8, "https://youtu.be/a1")
        v = e.video(self.datos, id_)
        v["enlaces"].append(TIKTOK)
        v["publicaciones"] = {"t": {"red": "tiktok", "cuenta": "t", "enlace": TIKTOK, "hora": self.hora(days=1, hours=1)}}
        e.guardar_video(self.datos, id_, v)
        self.assertEqual({(p["red"], p["hito"]) for p in m.pendientes(self.datos)}, {("youtube", 7), ("tiktok", 1)})

    def test_un_dia_son_24_horas_en_cualquier_zona_horaria(self):
        v = {"publicado": "2020-01-01", "clase": "x", "publicaciones": {"t": {"red": "tiktok", "cuenta": "t", "enlace": TIKTOK, "hora": self.hora(hours=23)}}}
        self.assertEqual(m.dias(v, TIKTOK), 0)
        v["publicaciones"]["t"]["hora"] = self.hora(hours=25)
        self.assertEqual(m.dias(v, TIKTOK), 1)
        v["publicaciones"]["t"]["hora"] = self.hora(minutes=-2)  # Recién aprobado para "ahora".
        self.assertEqual(m.dias(v, TIKTOK), 0)

    def test_medir_no_toca_las_aprobaciones(self):
        id_ = self.publicado(3)
        carpeta = self.datos / "videos" / id_
        antes = sorted(carpeta.glob("video-*.json"))
        m.anotar(self.datos, id_, TIKTOK, {"vistas": 5})
        self.assertEqual(sorted(carpeta.glob("video-*.json")), antes)

    def test_el_enlace_a_medir_debe_ser_del_video(self):
        with self.assertRaisesRegex(e.Alto, "enlace"):
            m.anotar(self.datos, self.publicado(3), "https://www.tiktok.com/@otro/video/9", {"vistas": 1})

    def test_medir_tarde_no_se_compara_con_los_medidos_a_tiempo(self):
        for _ in range(3):
            m.anotar(self.datos, self.publicado(7), TIKTOK, {"vistas": 100})
        tarde = self.publicado(26)
        m.anotar(self.datos, tarde, TIKTOK, {"vistas": 900})
        [fila] = [f for f in m.informe(self.datos) if f["id"] == tarde]
        self.assertEqual(fila["comparado_con"], 0)

    def test_no_se_mezclan_dos_cuentas_de_la_misma_red(self):
        for _ in range(3):
            self.en_cuenta("grande", 100_000)
        chica = [self.en_cuenta("chica", 100) for _ in range(4)][-1]
        [fila] = [f for f in m.informe(self.datos) if f["id"] == chica]
        self.assertEqual((fila["multiplo"], fila["comparado_con"]), (1.0, 3))

    def test_un_video_en_dos_cuentas_de_la_misma_red_se_mide_en_cada_una(self):
        segundo = "https://www.tiktok.com/@marca/video/2"
        id_ = self.en_cuenta("a", 100)
        v = e.video(self.datos, id_)
        v["enlaces"].append(segundo)
        v["publicaciones"]["b"] = {"red": "tiktok", "cuenta": "b", "enlace": segundo, "hora": self.hora(days=7)}
        e.guardar_video(self.datos, id_, v)
        self.assertEqual([p["enlace"] for p in m.pendientes(self.datos)], [segundo])
        m.anotar(self.datos, id_, segundo, {"vistas": 900})
        self.assertEqual({x["enlace"]: x["vistas"] for x in m.mediciones(self.datos, id_)}, {TIKTOK: 100, segundo: 900})

    def test_informe_compara_solo_misma_red_y_mismo_hito(self):
        ids = [self.publicado(7) for _ in range(4)]
        for id_, vistas in zip(ids, (100, 100, 100, 300)):
            m.anotar(self.datos, id_, TIKTOK, {"vistas": vistas})
        joven = self.publicado(1)
        m.anotar(self.datos, joven, TIKTOK, {"vistas": 5})
        filas = {f["id"]: f for f in m.informe(self.datos)}
        self.assertEqual(filas[ids[3]]["multiplo"], 3.0)
        self.assertEqual(filas[ids[3]]["comparado_con"], 3)
        self.assertIsNone(filas[joven]["multiplo"])

    def test_informe_muestra_el_hook_y_la_prueba_de_cada_video(self):
        id_ = self.publicado(3)
        e.apuntar(self.datos, id_, hook="Perdí $200.000", prueba="hook con cifra")
        m.anotar(self.datos, id_, TIKTOK, {"vistas": 1})
        [f] = m.informe(self.datos)
        self.assertEqual((f["hook"], f["prueba"]), ("Perdí $200.000", "hook con cifra"))

    def test_no_se_mide_un_video_sin_publicar(self):
        id_ = e.nuevo(self.datos, "v", "Educativo", "animado")
        with self.assertRaisesRegex(e.Alto, "public"):
            m.anotar(self.datos, id_, TIKTOK, {"vistas": 1})


if __name__ == "__main__":
    unittest.main()
