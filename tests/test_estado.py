import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))
import estado as e


class ConDatos(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.datos = Path(tmp.name)


class Memoria(ConDatos):
    def test_manda_la_copia_mas_nueva_aunque_se_guarde_seguido(self):
        for n in range(5):
            e.guardar(self.datos, "config", {"n": n})
        self.assertEqual(e.leer(self.datos, "config"), {"n": 4})
        self.assertEqual(len(list(self.datos.glob("config-*.json"))), 5)

    def test_recuerda_la_carpeta_de_cada_clase(self):
        e.recordar_clase(self.datos, "Educativo", descripcion="hablo a cámara", carpetas={"editados": "ID-E"})
        e.recordar_clase(self.datos, "Clipping", publicar="manual", carpetas={"editados": "ID-C"})
        self.assertEqual(e.carpeta(self.datos, "Educativo", "editados"), "ID-E")
        self.assertEqual(e.carpeta(self.datos, "clipping", "editados"), "ID-C")

    def test_corregir_una_clase_conserva_lo_que_no_se_menciona(self):
        e.recordar_clase(self.datos, "Educativo", descripcion="hablo a cámara", carpetas={"editados": "1", "recursos": "2"})
        e.recordar_clase(self.datos, "Educativo", ejemplo="3 errores", carpetas={"editados": "9"})
        c = e.clase(self.datos, "Educativo")
        self.assertEqual(c["carpetas"], {"editados": "9", "recursos": "2"})
        self.assertEqual((c["descripcion"], c["ejemplos"]), ("hablo a cámara", ["3 errores"]))

    def test_clase_desconocida_obliga_a_preguntar(self):
        e.recordar_clase(self.datos, "Educativo", carpetas={"editados": "1"})
        with self.assertRaisesRegex(e.Alto, "(?s)Reto.*Educativo"):
            e.carpeta(self.datos, "Reto", "editados")

    def test_etapa_sin_carpeta_obliga_a_preguntar(self):
        e.recordar_clase(self.datos, "Educativo", carpetas={"editados": "1"})
        with self.assertRaisesRegex(e.Alto, "publicados"):
            e.carpeta(self.datos, "Educativo", "publicados")


class Recorrido(ConDatos):
    def setUp(self):
        super().setUp()
        e.recordar_clase(self.datos, "Educativo", carpetas={"editados": "1"})

    def nuevo(self, ruta):
        return e.nuevo(self.datos, "¡3 Errores de Edición!", "Educativo", ruta)

    def test_el_id_sirve_como_nombre_de_carpeta(self):
        self.assertRegex(self.nuevo("grabado"), r"^\d{4}-\d{2}-\d{2}-3-errores-de-edicion$")

    def test_dos_videos_con_el_mismo_titulo_no_se_pisan(self):
        self.assertNotEqual(self.nuevo("grabado"), self.nuevo("grabado"))

    def test_grabado_no_se_salta_la_grabacion(self):
        v = self.nuevo("grabado")
        e.mover(self.datos, v, "Con guion")
        with self.assertRaises(e.Alto):
            e.mover(self.datos, v, "Edición")

    def test_animado_pasa_directo_a_edicion(self):
        v = self.nuevo("animado")
        e.mover(self.datos, v, "Con guion")
        e.mover(self.datos, v, "Edición")
        self.assertEqual(e.video(self.datos, v)["estado"], "Edición")

    def test_publicado_exige_el_enlace(self):
        v = self.nuevo("animado")
        for paso in ("Con guion", "Edición", "En revisión", "Listo"):
            e.mover(self.datos, v, paso)
        with self.assertRaisesRegex(e.Alto, "enlace"):
            e.mover(self.datos, v, "Publicado")
        e.mover(self.datos, v, "Publicado", enlace="https://youtu.be/x")
        self.assertEqual(e.video(self.datos, v)["enlaces"], ["https://youtu.be/x"])

    def test_cuenta_las_vueltas_de_revision_entre_sesiones(self):
        v = self.nuevo("animado")
        for paso in ("Con guion", "Edición", "En revisión", "Edición", "En revisión", "Edición"):
            e.mover(self.datos, v, paso)
        self.assertEqual(e.video(self.datos, v)["vueltas"], 2)
        e.mover(self.datos, v, "En revisión")
        self.assertNotIn("vueltas", e.mover(self.datos, v, "Listo"))

    def test_enlace_de_una_red_desconocida_se_rechaza(self):
        v = self.nuevo("animado")
        for paso in ("Con guion", "Edición", "En revisión", "Listo"):
            e.mover(self.datos, v, paso)
        for malo in ("https://www.dropbox.com/s/x", "https://wix.com/a", "sin sentido"):
            with self.subTest(malo), self.assertRaisesRegex(e.Alto, "red"):
                e.mover(self.datos, v, "Publicado", enlace=malo)

    def test_carpeta_a_medio_sincronizar_no_rompe_la_lista(self):
        v = self.nuevo("animado")
        (self.datos / "videos" / "incompleto").mkdir()
        self.assertEqual([x["id"] for x in e.videos(self.datos)], [v])


class Redes(unittest.TestCase):
    def test_reconoce_la_red_por_el_dominio_exacto(self):
        casos = {"https://WWW.TikTok.com/@a/video/1": "tiktok", "https://vm.tiktok.com/x": "tiktok", "https://youtu.be/a": "youtube",
                 "https://m.youtube.com/shorts/a": "youtube", "https://www.instagram.com/reel/a": "instagram", "https://fb.watch/a": "facebook",
                 "https://x.com/a/status/1": "x", "https://twitter.com/a/status/1": "x", "https://dropbox.com/a": None, "https://wix.com": None,
                 "https://nottiktok.com/a": None, "": None}
        for enlace, red in casos.items():
            with self.subTest(enlace):
                self.assertEqual(e.red_de(enlace), red)


class Consola(unittest.TestCase):
    def test_un_emoji_no_rompe_la_salida_en_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run([sys.executable, str(RAIZ / "scripts/estado.py"), "--datos", tmp, "clase", "Educativo", "--descripcion", "tips 🚀"],
                               capture_output=True, env={**os.environ, "PYTHONIOENCODING": "cp1252"})
        self.assertEqual(r.returncode, 0, r.stderr[-300:])
        self.assertIn("🚀", r.stdout.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
