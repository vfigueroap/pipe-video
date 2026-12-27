"""Usa videos de verdad, hechos con FFmpeg. Cada uno dura pocos segundos."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import editar
import revisar


def video(ruta, medida="1080x1920", segundos=4, imagen="testsrc2=s={m}:r=30", audio="sine=f=300:r=48000,volume=-3dB", extra=()):
    entradas = ["-f", "lavfi", "-i", imagen.format(m=medida)]
    if audio:
        entradas += ["-f", "lavfi", "-i", audio]
    subprocess.run(["ffmpeg", "-v", "error", "-y", *entradas, "-t", str(segundos), "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", *(["-c:a", "aac"] if audio else []), *extra, str(ruta)], check=True)
    return ruta


class ConCarpeta(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)


class Transcripcion(unittest.TestCase):
    def test_whisper_queda_en_el_formato_que_lee_video_use(self):
        whisper = {"segments": [
            {"words": [{"word": " Hola", "start": 0.1, "end": 0.4}, {"word": " mundo.", "start": 0.5, "end": 0.9}]},
            {"words": [{"word": " Chao", "start": 2.0, "end": 2.3}]},
            {"text": "segmento sin palabras"},
        ]}
        self.assertEqual(editar.a_palabras(whisper), {"words": [
            {"type": "word", "text": "Hola", "start": 0.1, "end": 0.4},
            {"type": "word", "text": "mundo.", "start": 0.5, "end": 0.9},
            {"type": "word", "text": "Chao", "start": 2.0, "end": 2.3},
        ]})

    def test_las_palabras_no_se_estiran_hacia_el_silencio(self):
        palabras = [{"type": "word", "text": "Tres", "start": 0.0, "end": 1.22}, {"type": "word", "text": "videos.", "start": 2.5, "end": 3.4},
                    {"type": "word", "text": "El", "start": 5.6, "end": 6.4}, {"type": "word", "text": "fin", "start": 6.4, "end": 6.9}]
        ajustadas = editar.ajustar(palabras, [(0.0, 1.04), (3.17, 6.25)])
        self.assertEqual([(p["start"], p["end"]) for p in ajustadas], [(1.04, 1.22), (2.5, 3.17), (6.25, 6.4), (6.4, 6.9)])

    def test_palabra_dicha_muy_bajo_no_desaparece(self):
        palabra = [{"type": "word", "text": "eh", "start": 1.2, "end": 1.5}]
        self.assertEqual(editar.ajustar(palabra, [(1.0, 2.0)]), palabra)

    def test_mide_los_silencios_del_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = video(Path(tmp) / "s.mp4", "320x240", 3, audio="sine=f=300:r=48000,volume=0:enable='between(t,1,2)'")
            [(inicio, fin)] = editar.silencios(ruta)
        self.assertAlmostEqual(inicio, 1, delta=0.1)
        self.assertAlmostEqual(fin, 2, delta=0.1)

    def test_sin_palabras_avisa_en_vez_de_editar_a_ciegas(self):
        with self.assertRaisesRegex(editar.Alto, "voz"):
            editar.a_palabras({"segments": []})


class Vertical(ConCarpeta):
    def medidas(self, ruta):
        return revisar.datos(ruta)["ancho"], revisar.datos(ruta)["alto"]

    def test_horizontal_se_recorta_a_vertical_en_el_lado_pedido(self):
        # Mitad izquierda roja, derecha azul: el color del centro delata qué lado quedó.
        origen = video(self.dir / "h.mp4", "1920x1080", 1, "color=red:s=960x1080:r=30,pad=1920:1080:0:0:blue")
        for centro, canal in ((0.2, 0), (0.8, 2)):
            with self.subTest(centro):
                salida = editar.vertical(origen, self.dir / f"{canal}.mp4", centro)
                self.assertEqual(self.medidas(salida), (1080, 1920))
                pixel = subprocess.run(["ffmpeg", "-v", "error", "-i", str(salida), "-frames:v", "1", "-vf", "scale=1:1",
                                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
                self.assertEqual(max(range(3), key=lambda i: pixel[i]), canal)

    def test_grabacion_de_celular_con_giro_no_se_recorta(self):
        plano = video(self.dir / "p.mp4", "1920x1080", 1)
        girado = self.dir / "g.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-display_rotation", "90", "-i", str(plano), "-c", "copy", str(girado)], check=True)
        self.assertEqual(self.medidas(girado), (1080, 1920))
        self.assertEqual(self.medidas(editar.vertical(girado, self.dir / "v.mp4")), (1080, 1920))


class Volumen(ConCarpeta):
    def test_deja_la_mezcla_lista_para_redes_sin_tocar_la_imagen(self):
        bajo = video(self.dir / "b.mp4", audio="sine=f=300:r=48000,volume=-30dB")
        informe = revisar.revisar(editar.volumen(bajo, self.dir / "n.mp4"))
        self.assertEqual(informe["fallas"], [])
        self.assertAlmostEqual(informe["datos"]["volumen"], -14, delta=1)
        imagenes = [subprocess.run(["ffmpeg", "-v", "error", "-i", str(self.dir / v), "-map", "0:v", "-c", "copy", "-f", "md5", "-"],
                                   capture_output=True, check=True).stdout for v in ("b.mp4", "n.mp4")]
        self.assertEqual(*imagenes)


class Revision(ConCarpeta):
    def fallas(self, ruta, **k):
        return {f["prueba"] for f in revisar.revisar(ruta, **k)["fallas"]}

    def test_video_correcto_pasa(self):
        bueno = video(self.dir / "ok.mp4", extra=("-af", "loudnorm=I=-14:TP=-2"))
        self.assertEqual(self.fallas(bueno), set())

    def test_detecta_medida_equivocada(self):
        self.assertIn("medida", self.fallas(video(self.dir / "h.mp4", "1920x1080")))

    def test_detecta_que_no_hay_audio(self):
        self.assertIn("audio", self.fallas(video(self.dir / "m.mp4", audio=None)))

    def test_detecta_volumen_bajo(self):
        self.assertIn("volumen", self.fallas(video(self.dir / "b.mp4", audio="sine=f=300:r=48000,volume=-40dB")))

    def test_detecta_tramo_en_negro(self):
        negro = video(self.dir / "n.mp4", imagen="testsrc2=s={m}:r=30,drawbox=t=fill:c=black:enable='between(t,1,2.5)'")
        self.assertIn("negro", self.fallas(negro))

    def test_detecta_imagen_congelada(self):
        self.assertIn("congelado", self.fallas(video(self.dir / "c.mp4", imagen="color=green:s={m}:r=30", segundos=5)))

    def test_detecta_silencio_al_empezar(self):
        mudo = video(self.dir / "s.mp4", audio="sine=f=300:r=48000,volume=0:enable='lt(t,1.5)'")
        self.assertIn("arranque", self.fallas(mudo))

    def test_detecta_duracion_mayor_a_la_de_la_red(self):
        self.assertIn("duracion", self.fallas(video(self.dir / "l.mp4"), maximo=3))

    def test_deja_una_hoja_de_cuadros_para_mirar(self):
        informe = revisar.revisar(video(self.dir / "ok.mp4"), hojas=self.dir / "rev")
        for hoja in informe["hojas"]:
            self.assertGreater(Path(hoja).stat().st_size, 1000)
        self.assertEqual(len(informe["hojas"]), 2)


if __name__ == "__main__":
    unittest.main()
