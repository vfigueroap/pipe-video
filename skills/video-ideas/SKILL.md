---
name: video-ideas
description: Busca ideas de video en YouTube, TikTok, Instagram, Facebook y X a partir de lo que ya funcionó en cuentas parecidas. Úsala cuando pidan ideas, tendencias, referentes, "qué está funcionando" o "sobre qué hago un video".
license: MIT
---

# Buscar ideas

Lee [comun.md](../video/references/comun.md) y el `aprendizajes-` más reciente. Si la clase de video no dice para quién es ni de qué trata, pregúntalo y guárdalo en su descripción.

## Dónde buscar

| Red | Con qué | Límite |
|---|---|---|
| YouTube | `yt-dlp` | Desde la nube entrega datos, no el archivo del video |
| TikTok por cuenta | `yt-dlp` | La búsqueda por etiqueta está rota en yt-dlp |
| TikTok, Instagram y X por tema | `last30days` | Necesita clave; sin ella trae poco |
| Instagram, X y Facebook | `agent-reach` | Solo en el equipo de la persona, con su sesión |

```bash
YT="$(python3 "<raíz>/scripts/herramientas.py" python yt-dlp)"
F='%(view_count)s|%(upload_date)s|%(title)s|%(webpage_url)s'
"$YT" -m yt_dlp --flat-playlist --print "$F" "ytsearch20:<tema>"
"$YT" -m yt_dlp --flat-playlist --playlist-end 30 --print "$F" "https://www.tiktok.com/@cuenta"
# En los Shorts de una cuenta, --flat-playlist no trae vistas. Sin él tarda unos segundos por video.
"$YT" -m yt_dlp --js-runtimes node --skip-download --playlist-end 12 --print "$F" "https://www.youtube.com/@cuenta/shorts"

L="$(python3 "<raíz>/scripts/herramientas.py" instalar last30days)"
python3 "$L/skills/last30days/scripts/last30days.py" "<tema>" --emit=json
```

`last30days` envía el tema a servicios externos. Si es confidencial, no lo uses.

## Pasos

1. Elige con la persona entre 3 y 8 cuentas de su nicho, o búscalas por tema.
2. Instala primero las herramientas que usarán. Después lanza un [investigador](../video/roles/investigador.md) por red, en paralelo.
3. Ordena por múltiplo: vistas del video ÷ mediana de su cuenta. Un video de 40.000 vistas en una cuenta que hace 4.000 enseña más que uno de un millón en una que siempre hace un millón.
4. Si un referente vale la pena, desármalo toma por toma con `rea-video`.
5. Reparte: cerca de 80 % sobre lo que ya funciona y 20 % experimentos.
6. Guarda hasta 5 ideas:

```bash
python3 <raíz>/scripts/estado.py nuevo "<título>" --clase "<clase>" --ruta grabado|animado --estado Propuesta
python3 <raíz>/scripts/estado.py apuntar <id> --referencia <enlace>
```

## Qué mostrar

Por cada idea: título, ángulo propio, referente con enlace y múltiplo, y si se graba o se anima. Di qué redes no pudiste consultar. La persona elige, y lo elegido pasa a Idea.
