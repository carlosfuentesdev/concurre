---
title: "Concurre"
subtitle: "Qué concursos públicos merece la pena preparar, según la competencia que cabe esperar"
author: "Carlos Fuentes Navarro"
date: "Diciembre de 2026"
---

# Resumen

Preparar una oferta para un concurso público lleva días, y una pyme no puede ir a todos. Muchos acaban desiertos o con
una sola oferta, pero eso solo se sabe después. Concurre lee los anuncios de la Plataforma de Contratación del Sector
Público, ordena los concursos abiertos por la probabilidad de que tengan poca competencia y publica cuánto acierta.

{{RESUMEN: cifras de cobertura, acierto del modelo y de la línea base, conclusión}}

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

{{TABLA DE VOLUMEN}}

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

{{HISTORICO: trabajos, volúmenes, tiempos Spark y DuckDB, filas distintas}}

La primera carga dejó una lección. En 4 de los 120 meses el servidor no respondió, y los trabajos salieron en verde
porque el flujo no propagaba el error. Un mes que falta no rompe ninguna consulta: solo deja cifras equivocadas. Desde
entonces el trabajo falla y la consolidación comprueba que están todos los meses antes de empezar.

# Calidad del dato

{{CALIDAD: número de pruebas dbt, cuarentena}}

- **Contrato de entrada.** Lo que no cumple el esquema va a cuarentena con su motivo; no se descarta en silencio.
- **Pruebas en cada ejecución.** Entre otras: que no se pierda ningún expediente entre capas, que la historia de estados
  no tenga huecos ni solapes, y que ninguna variable del modelo conozca el futuro.
- **Contraste externo.** Los contratos que superan el umbral europeo también se publican en TED.

{{CONTRASTE TED y OIReScon}}

## Datos personales

El filtro actúa antes de la primera escritura. De un adjudicatario que es persona física se guarda solo que lo es. En
los textos se tapan correos, teléfonos, documentos de identidad y los nombres de quienes firman proyectos. Los
seudónimos no bastarían: el dato original sigue siendo público y se podría volver a cruzar.

# El modelo

## La línea base

Antes de usar un modelo hay que saber si hace falta. La línea base es la proporción histórica de poca competencia del
órgano, corregida hacia la de su sector cuando hay pocos casos. Es lo que haría una persona con una hoja de cálculo.

## Las variables

Son {{N_VARIABLES}}: el historial del órgano y del sector, el reparto entre adjudicatarios, el importe, el plazo, el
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

{{RESULTADOS}}

# La web

La portada ordena los concursos abiertos y explica cada posición. El resto de vistas enseñan cuánto acierta la
predicción, dónde suele haber poca competencia, la historia de cada expediente y el estado de los datos. Incluye una
consola SQL que se ejecuta en el propio navegador, sobre una base de DuckDB servida desde la misma web.

Si los datos tienen tres días, avisa. A los catorce retira la lista: un concurso cerrado que parece abierto es peor que
no enseñar nada.

# Limitaciones

{{LIMITACIONES medidas}}

- Poca competencia no equivale a ganar. El concurso puede quedar desierto porque el precio no cubre costes.
- No se leen los pliegos. Solo se usa lo que consta en el anuncio.
- Los contratos menores quedan fuera.
- No hay usuarios reales, así que no se ha medido si cambia las decisiones de una empresa.

# Qué haría con más tiempo

- Leer los pliegos para detectar requisitos que limitan quién puede presentarse.
- Esperar a que se resuelvan los concursos del registro a ciegas, que guarda cada predicción antes de conocerse el
  desenlace, y publicar ese acierto junto al de la evaluación.
- Probar la lista con varias pymes y medir qué ofertas dejan de preparar.
