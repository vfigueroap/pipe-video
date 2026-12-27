---
name: video-metricas
description: Mide videos publicados (vistas, retención, vistas completas, guardados, compartidos) y explica qué repetir y qué cambiar. Úsala cuando pregunten cómo les fue, por qué un video no funcionó, qué está funcionando, o cuando toque medir en los días 1, 3, 7 o 28.
license: MIT
---

# Medir y aprender

Lee [comun.md](../video/references/comun.md).

## Qué entrega cada red

| Red | Llega sola | Hay que pedirla |
|---|---|---|
| YouTube | Vistas, % medio visto, curva de retención, vistas completas, suscriptores ganados | Nada |
| Instagram | Vistas, alcance, guardados, compartidos, tiempo medio, % que se va antes de 3 s | Vistas completas |
| TikTok | Vistas, me gusta, comentarios, compartidos | Tiempo medio, vistas completas y el gráfico de retención, para leer cuántos siguen al segundo 3 |
| Facebook | Vistas y reacciones | Tiempo medio |
| X | Impresiones, guardados, reposts | Retención |

## Pasos

1. `python3 <raíz>/scripts/metricas.py pendientes`
2. Por cada uno: `metricas.py medir <id>`. Si responde con un aviso, haz lo que dice.
3. Para lo que falta, pide una captura o el CSV de la app y anótalo. Copia solo lo que se lea con claridad. Lo que anotes se suma a lo que ya llegó solo:
   ```bash
   python3 <raíz>/scripts/metricas.py anotar <id> --enlace <el que mostró pendientes> --vistas 5200 --tiempo-medio-s 9.4 --completas-pct 21 --retencion-3s 62
   ```
4. `python3 <raíz>/scripts/metricas.py informe` compara cada video con la mediana de su misma cuenta, entre videos con una cantidad parecida de días publicados.
5. Delega en el [analista](../video/roles/analista.md).
6. Guarda `aprendizajes-<AAAAMMDDTHHMMSS>.md`: lo que sigue en pie del anterior, lo nuevo con sus videos y lo desmentido. Lo leen `video-ideas` y `video-guion`.

## Cómo leer el resultado

| `fallo` | Qué significa | Qué cambiar |
|---|---|---|
| hook | Se van en los primeros segundos | La primera frase y el primer cuadro |
| desarrollo | Ven el inicio y no el resto | Ritmo, orden o duración |
| hook o desarrollo | Ven poco, pero falta el dato de los 3 segundos para saber dónde se van | Pide el gráfico de retención antes de decidir |
| llamada a la acción | Lo ven y no hacen nada | La petición del cierre |
| nada | Igual o mejor que su mediana en todo | Repetir la estructura con otro tema |
| vacío | Faltan datos | Mira `faltan` |

Para juzgar el desarrollo hace falta el porcentaje medio visto. Si la red solo da segundos, el script lo calcula con la duración que guardó al aprobar. En videos subidos a mano, anota `--porcentaje-medio`.

`multiplo` es vistas ÷ mediana de la cuenta. `certeza` dice pista mientras haya menos de 30 videos comparables: dilo así.

Muestra a la persona qué funcionó, qué no, con cuántos videos lo respaldas y un solo experimento para el próximo.
