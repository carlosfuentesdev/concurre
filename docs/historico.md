# La carga histórica

De enero de 2022 a diciembre de 2026, dos fuentes: 120 ficheros mensuales. Medido el 22 de diciembre de 2026 en máquinas
de GitHub Actions con cuatro núcleos y 16 GB.
([extracción](https://github.com/carlosfuentesdev/concurre/actions/runs/51120336759) ·
[consolidación](https://github.com/carlosfuentesdev/concurre/actions/runs/51163602767) ·
[evaluación vigente](https://github.com/carlosfuentesdev/concurre/actions/runs/51171907759))

## PySpark frente a DuckDB

Los dos consolidan los mismos 797 MB de Parquet y escriben tablas Delta con las mismas particiones.

| Tabla | Filas | PySpark | DuckDB | Filas distintas |
|---|---:|---:|---:|---:|
| versiones | 4.215.284 | 92,1 s | 17,3 s | 0 |
| lotes | 3.609.794 | 22,6 s | 4,9 s | 0 |
| resultados | 3.724.431 | 26,7 s | 4,9 s | 0 |
| borrados | 382.752 | 4,3 s | 0,3 s | 0 |
| cuarentena | 2 | 1,6 s | 0,0 s | 0 |
| Total, con el arranque | 11.932.263 | 168,1 s | 27,7 s | 0 |

Con este volumen Spark no hacía falta. Se mantiene como segunda implementación que comprueba a la primera.

## Lo que falló

- **Cuatro meses perdidos en verde.** El servidor no contestó a cuatro máquinas en ninguno de los cinco intentos, y
  `extraer | tee` sin `pipefail` dio los trabajos por buenos. Ahora fallan, y la consolidación no empieza si falta un mes.
- **Una máquina sin recursos.** Los dos motores corrían en el mismo proceso y Spark no devuelve la memoria hasta que
  acaba. Ahora van en procesos separados y la comparación suma huellas por partición en vez de cruzar las tablas enteras.
- **Un campo que mentía.** Algunos órganos rellenan las ofertas recibidas con el número de ganadores. Está en
  [la memoria](memoria/memoria.md).

## Repetirla

Se lanza a mano desde Actions, «Carga histórica». En «aprovechar» se puede dar el identificador de ejecuciones anteriores
para no volver a descargar lo que ya se extrajo en los últimos siete días.
