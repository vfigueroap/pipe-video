---
name: video-guion
description: Escribe hooks, guion, texto en pantalla, textos por red y la prueba A/B de un video corto. Úsala cuando pidan un guion, un gancho, "cómo empiezo este video", variantes, una estrategia para una idea o adaptar un video a otra red.
license: MIT
---

# Escribir el guion

Lee [comun.md](../video/references/comun.md), el `aprendizajes-` más reciente y el rol [guionista](../video/roles/guionista.md).

## Pasos

1. **Redes.** Pregunta dónde se publicará. La duración la manda la más corta: Facebook 90 s, X 140 s, TikTok 10 min, Instagram y YouTube 15 min. En YouTube, sobre 3 min deja de ser Short. Un video que no cabe no se podrá aprobar.
2. **Material.** Reúne la idea, su referente y 2 o 3 textos donde la persona hable a su manera. Si necesitas una historia o cifra suya, pídela.
3. **Hooks.** Escribe entre 3 y 5, cada uno con una fórmula distinta. Las 26 fórmulas están en `skills/ig-reel/hooks.json` de `instagram-agent`:
   ```bash
   I="$(python3 "<raíz>/scripts/herramientas.py" instalar instagram-agent)"
   python3 "$I/skills/ig-reel/hookscore.py" --hook "<hook>"
   python3 "$I/skills/ig-reel/beats.py" <guion.txt> --target 35
   ```
   El puntaje está hecho para inglés: sirve para comparar tus variantes, no como nota.
4. **Guion.** Hook, promesa, desarrollo, cierre con una sola petición. Pon el tiempo de cada parte y el texto en pantalla.
5. **Lectura en voz alta.** Quita lo que nadie diría hablando. Aplica `humanizer` sin cambiar datos ni opiniones.
6. **Textos por red.** Misma idea, primera línea distinta. En YouTube importa el título; en X, que se entienda sin abrir el video.
7. **Prueba.** Elige una sola cosa para probar y escribe la hipótesis: "Si abro con la cifra, menos gente se va antes del segundo 3".

## Guardar

Escribe `videos/<id>/guion-<AAAAMMDDTHHMMSS>.md` y corre:

```bash
python3 <raíz>/scripts/estado.py apuntar <id> --hook "<hook elegido>" --prueba "<hipótesis>" --redes "instagram facebook"
python3 <raíz>/scripts/estado.py mover <id> "Con guion"
```

Muestra el guion completo y pide el sí. Si se graba, agrega un plan de tomas corto: encuadre, luz, qué decir en cada toma y qué tomas de apoyo faltan.
