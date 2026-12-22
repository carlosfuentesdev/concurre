---
title: "Concurre"
subtitle: "Qué concursos públicos merece la pena preparar, según la competencia que cabe esperar"
author: "Carlos Fuentes Navarro"
date: "Diciembre de 2026"
papersize: a4
---

# Resumen

Preparar una oferta para un concurso público lleva días, y una pyme no puede ir a todos. Muchos acaban desiertos o con
una sola oferta, pero eso solo se sabe después. Concurre lee los anuncios de la Plataforma de Contratación del Sector
Público, ordena los concursos abiertos por la probabilidad de que tengan poca competencia y publica cuánto acierta.

Los datos cubren de enero de 2022 a diciembre de 2026: 1.111.798 expedientes y 4.215.284 versiones de anuncios. En 35
meses de prueba que el modelo no había visto, el **71,5 %** de los lotes que puso en el 10 % de arriba acabó con poca
competencia. La línea base, que es lo que haría una persona con una hoja de cálculo, llega al 59,8 %. Eligiendo al azar
sería el 38,9 %.

Es un caso propio, hecho con datos públicos reales. No es el encargo de un cliente ni lo ha usado una empresa. Tampoco
habla de irregularidades: que solo se presente una empresa no significa que haya nada raro.

- Web: <https://carlosfuentesdev.github.io/concurre/>
- Código: <https://github.com/carlosfuentesdev/concurre>

# El caso

## El problema

Una pyme que vende a la Administración decide cada semana a qué concursos se presenta. Los buscadores le dicen cuáles
encajan con su actividad, no cuáles tiene opciones de ganar. Cada oferta preparada para un concurso muy disputado es
tiempo que no dedicó a otro con menos rivales.

## Qué se pide

| Requisito | Cómo se comprueba |
|---|---|
| Ordenar los concursos abiertos por la competencia esperada | Lista en la portada, con el motivo de cada posición |
| Demostrar que el orden sirve | Evaluación con meses que el modelo no ha visto, frente a una línea base |
| Usar solo lo que se sabía al publicarse el concurso | Prueba automática sobre todas las filas |
| No guardar datos de personas físicas | Filtro antes de la primera escritura y segunda barrera por lote |
| Funcionar sin coste ni mantenimiento | Sin servidores; se avisa si la fuente se para |
| No publicar un dato que no pase las pruebas | La ejecución se detiene y la web conserva la versión anterior |

## Qué se predice

La unidad es el lote, porque es a lo que se presenta una oferta. El resultado buscado es que acabe **desierto o con una
sola oferta**. Entran suministros, servicios y obras a los que puede presentarse cualquiera. Quedan fuera los contratos
menores, los negociados sin publicidad, los derivados de un acuerdo marco y las ventas o alquileres de bienes públicos.

Estas últimas se quitaron al ver que ocupaban los primeros puestos de la lista. Casi nunca tienen competencia, así que
habrían subido el acierto sin ayudar a nadie. El cambio se hizo antes de medir el modelo.

# Los datos

La fuente principal son los ficheros mensuales de datos abiertos del Ministerio de Hacienda, en formato Atom con el
esquema CODICE. Hay dos conjuntos: los perfiles del contratante alojados en la Plataforma y los de las plataformas
autonómicas que vuelcan en ella. Cada anuncio puede aparecer muchas veces, una por cada cambio de estado.

| | Perfiles del contratante | Plataformas autonómicas | Total |
|---|---:|---:|---:|
| Versiones leídas | 3.010.813 | 1.204.471 | 4.215.284 |
| Expedientes | 808.877 | 302.921 | 1.111.798 |
| Apartadas en cuarentena | 2 | 0 | 2 |

De esas versiones, 3.052.991 traen algún cambio real; el resto repite la anterior. El expediente que más cambió tiene 228
versiones. Dentro del estudio quedan 997.944 lotes terminados, de 659.960 expedientes y 20.323 órganos.

## Lo que complica la fuente

- **El servidor no permite reanudar.** Una descarga cortada empieza de cero. Se reintenta y solo se acepta un ZIP
  completo.
- **La historia llega desordenada.** El mismo expediente está repartido en meses distintos y puede retirarse.
- **Los campos no siempre dicen lo que parece.** Hay importes de relleno de 0 o 1 euro.
- **Los títulos llevan nombres.** Algunos incluyen quién firmó el proyecto de obra.

# Arquitectura

```
 ZIP mensual          Bronce            Plata y oro         Predicción          Web
 (Atom/CODICE)  -->   Delta Lake  -->   dbt + DuckDB  -->   LightGBM     -->    estática
      |                   ^                  ^              y línea base        DuckDB en
      +--> cuarentena     |                  |                                  el navegador
                      PySpark            TED (contraste)
                   (solo histórico)

 Dagster define el grafo. GitHub Actions lo ejecuta. No hay servidores encendidos.
```

| Pieza | Tecnología | Por qué |
|---|---|---|
| Almacén | Delta Lake (delta-rs) | Inserciones idempotentes y versiones atómicas |
| Transformación | dbt y DuckDB | El volumen diario cabe en una máquina |
| Carga histórica | PySpark | Consolida todos los meses de una vez; se compara con DuckDB |
| Orquestación | Dagster | Dependencias, particiones y reintentos, sin servidor |
| Ejecución | GitHub Actions | Gratis en un repositorio público |
| Modelo | LightGBM | Datos tabulares, con huecos y muchas categorías |
| Web | TypeScript, Vite y DuckDB-Wasm | Estática: sigue en pie aunque el proceso se pare |

La pasada diaria descarga entero el mes en curso y solo inserta lo que no tenía. Si un día falla, el siguiente lo
recupera sin ningún cursor que reparar. El precio es descargar de más.

## La carga histórica

Son 120 ficheros, uno por fuente y mes. Cada uno se descarga y se lee en su propio trabajo, seis a la vez para no cargar
un servicio público. Quedan en 797 MB de Parquet, que se consolidan de una vez con dos motores:

| Consolidación de los 60 meses | PySpark | DuckDB |
|---|---:|---:|
| Tiempo total | 168,1 s | 27,7 s |
| Filas escritas en las cinco tablas | 11.932.263 | 11.932.263 |
| Filas distintas entre los dos | 0 | 0 |

Con este volumen **Spark no hacía falta**: DuckDB tarda seis veces menos en la misma máquina de cuatro núcleos y 16 GB.
Tener los dos sirve para comprobar que la consolidación es correcta, no para ir más deprisa. Compensaría si los datos no
cupieran en una máquina.

La primera carga dejó una lección. En 4 de los 120 meses el servidor no respondió, y los trabajos salieron en verde
porque el flujo no propagaba el error. Un mes que falta no rompe ninguna consulta: solo deja cifras equivocadas. Desde
entonces el trabajo falla y la consolidación comprueba que están todos los meses antes de empezar.

# Calidad del dato

Cada ejecución pasa 67 pruebas de datos antes de publicar. Si una falla, no se publica.

- **Contrato de entrada.** Lo que no cumple el esquema va a cuarentena con su motivo; no se descarta en silencio.
- **Pruebas en cada ejecución.** Entre otras: que no se pierda ningún expediente entre capas, que la historia de estados
  no tenga huecos ni solapes, y que ninguna variable del modelo conozca el futuro.
- **Contraste externo.** Los contratos que superan el umbral europeo también se publican en TED.

El contraste usa dos fuentes independientes:

| Contraste | Resultado |
|---|---|
| Ofertas por lote frente a TED, 70.371 lotes | Coincide el 93,8 % |
| Lo mismo, solo si hubo poca competencia | Coincide el 97,1 % |
| Lotes con un solo licitador en 2025, sin negociados sin publicidad | 41,92 % aquí; 41,93 % en el informe oficial |

La cifra oficial es del *Informe Anual de Supervisión 2026* de la OIReScon (módulo 1, tabla 74), sobre 225.695 lotes. Con
el mismo criterio, aquí salen 232.403.

El plan pedía un 95 % de coincidencia con TED y **no se ha alcanzado**. En los expedientes sin lotes coincide el 99,85 %;
en los que tienen lotes, el 90,2 %. Eso apunta a que cada sitio numera los lotes a su manera, aunque no se ha comprobado
caso a caso.

## Un campo que mentía

La primera evaluación con todos los datos daba buen resultado, pero un servicio de salud aparecía con una sola oferta en el
96 % de sus 15.160 lotes. En 2023 eran 12.305, todos con un 1. No era falta de competencia: el campo «ofertas
recibidas» se rellenaba con el número de ganadores.

La corrección es una regla general y no una lista de nombres. Si un órgano adjudica 50 o más lotes en un año y casi nunca
declara más ofertas que ganadores (2 % o menos), ese recuento se marca y no se usa. Afecta a 19.228 lotes de 24 órganos.
Puede descartar algún caso legítimo, y no detecta a los órganos pequeños que hagan lo mismo.

## Datos personales

El filtro actúa antes de la primera escritura. De un adjudicatario que es persona física se guarda solo que lo es. En
los textos se tapan correos, teléfonos, documentos de identidad y los nombres de quienes firman proyectos. Los
seudónimos no bastarían: el dato original sigue siendo público y se podría volver a cruzar.

# El modelo

## La línea base

Antes de usar un modelo hay que saber si hace falta. La línea base es la proporción histórica de poca competencia del
órgano, corregida hacia la de su sector cuando hay pocos casos. Es lo que haría una persona con una hoja de cálculo.

## Las variables

Son 34: el historial del órgano y del sector, el reparto entre adjudicatarios, el importe, el plazo, el
procedimiento, los criterios de adjudicación y el lugar.

El mayor riesgo es que alguna conozca el futuro. Un contrato puede adjudicarse en marzo y hacerse público en mayo: en
abril nadie lo sabía. Por eso el historial cuenta los desenlaces por la fecha en que se publicaron.

## Cómo se evalúa

Para cada mes se entrena de nuevo con lo que se sabía antes de que empezara y se puntúan los concursos publicados en él.
Solo cuentan meses con al menos 180 días de maduración, porque evaluar antes contaría solo los que se resuelven rápido.

La medida principal es el acierto en el 10 % mejor puntuado de cada mes, que es lo que una pyme miraría. El intervalo
de la mejora se calcula remuestreando órganos completos, porque los concursos de un mismo órgano se parecen.

La regla se fijó antes de ver los resultados: la web usa el modelo solo si el intervalo del 95 % de la mejora queda
entero por encima de cero, tanto en ese acierto como en el AUC. Si no, usa la línea base y lo dice.

## Resultados

La prueba cubre 35 meses, de julio de 2023 a mayo de 2026: 499.921 lotes de 14.925 órganos.

| Medida | Modelo | Línea base | Al azar |
|---|---:|---:|---:|
| Acierto en el 10 % de arriba | **71,5 %** | 59,8 % | 38,9 % |
| Acierto en el 20 % de arriba | 65,1 % | 55,2 % | 38,9 % |
| AUC | 0,708 | 0,630 | 0,5 |
| Error de las probabilidades (Brier) | 0,207 | 0,226 | |

La mejora sobre la línea base es de 11,7 puntos, con un intervalo del 95 % entre 10,5 y 12,9. El modelo gana en los 35
meses, así que la web lo usa.

Las probabilidades se pueden leer como tales. En los diez grupos en que se reparten los lotes, la diferencia entre lo
previsto y lo ocurrido no pasa de 1,6 puntos.

### La evaluación se hizo dos veces

La primera dio un 71,7 % frente a un 60,1 %. Al revisarla aparecieron el campo falso del capítulo anterior y un
segundo defecto: las probabilidades salían unos 4 puntos altas. La causa es que los concursos con poca competencia se
resuelven antes, y entre los desenlaces recién conocidos había demasiados. Desde entonces se aprende solo de concursos
vistos en plazo y publicados al menos 180 días antes.

Las dos correcciones se decidieron por la causa y se fijaron antes de repetir la prueba. El acierto bajó dos décimas y las
probabilidades quedaron ajustadas. Aun así, los meses de prueba son los mismos, y conviene saberlo al leer la cifra. El
registro a ciegas, que guarda cada predicción antes del desenlace, dará una medida limpia cuando se resuelvan bastantes.

# La web

La portada ordena los concursos abiertos y explica cada posición. El resto de vistas enseñan cuánto acierta la
predicción, dónde suele haber poca competencia, la historia de cada expediente y el estado de los datos. Incluye una
consola SQL que se ejecuta en el propio navegador, sobre una base de DuckDB servida desde la misma web.

Si los datos tienen tres días, avisa. A los catorce retira la lista: un concurso cerrado que parece abierto es peor que
no enseñar nada.

# Limitaciones

- De cada diez concursos que recomienda, unos tres acaban teniendo competencia.
- En los meses de prueba más recientes falta una parte por resolver: en mayo de 2026 se evaluaron 14.442 lotes de 19.142.
- El registro a ciegas empezó el 22 de diciembre de 2026 con 7.596 predicciones y todavía no tiene ningún desenlace.
- Depende de que Hacienda publique. El 22 de diciembre, los perfiles del contratante llevaban sin novedades desde el día 14.
- Poca competencia no equivale a ganar. El concurso puede quedar desierto porque el precio no cubre costes.
- No se leen los pliegos. Solo se usa lo que consta en el anuncio.
- Los contratos menores quedan fuera.
- No hay usuarios reales, así que no se ha medido si cambia las decisiones de una empresa.

# Qué haría con más tiempo

- Leer los pliegos para detectar requisitos que limitan quién puede presentarse.
- Esperar a que se resuelvan los concursos del registro a ciegas, que guarda cada predicción antes de conocerse el
  desenlace, y publicar ese acierto junto al de la evaluación.
- Probar la lista con varias pymes y medir qué ofertas dejan de preparar.
