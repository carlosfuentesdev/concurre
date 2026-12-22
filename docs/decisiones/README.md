# Decisiones

Cada una dice qué se eligió, qué se descartó y qué se pierde.

## 1. Releer el mes entero cada día, en vez de seguir el flujo de novedades

La Plataforma ofrece un flujo Atom con lo último y un ZIP por mes. La pasada diaria descarga el ZIP del mes en
curso (y el del anterior los cinco primeros días) y solo inserta las versiones que no tenía.

- **A favor:** si un día falla, el siguiente lo recupera sin hacer nada. No hay cursor que guardar ni perder.
- **En contra:** a final de mes se descargan casi 200 MB para aprovechar una parte. El plan inicial era una partición
  por día; la partición real es fuente × mes, que es como publica Hacienda.

## 2. Delta Lake y DuckDB cada día; PySpark solo para el histórico

El volumen diario cabe de sobra en una máquina. PySpark se usa donde aporta, al consolidar cinco años de una vez, y
su resultado se compara con el de DuckDB sobre los mismos ficheros: en cada PR con la muestra y en la carga
histórica con todo.

- **En contra:** dos implementaciones de la misma consolidación. La comparación automática es el precio de tenerlas.

## 3. Dagster sin servidor

Las dependencias, los reintentos y las particiones están en Dagster, pero cada ejecución nace y muere en GitHub
Actions con una instancia efímera. No hay nada encendido que mantener ni que pagar.

- **En contra:** no hay interfaz con el historial de Dagster. Lo suplen la bitácora y la vista «Salud del dato».

## 4. El almacén, detrás de una interfaz

`carpeta:`, `releases:` y `hf:` cumplen el mismo contrato y las mismas pruebas: traer, publicar de forma atómica y no
dejar nunca una mezcla de dos versiones. Cambiar de destino es cambiar una variable del repositorio.

## 5. Los datos personales no llegan a entrar

El filtro está antes de escribir el bronce, no al publicar. De un adjudicatario que es persona física se guarda solo
que lo es. Se tapan correos, teléfonos y documentos en los textos, y los títulos pierden la coletilla de quién firmó
el proyecto de obra. Una segunda barrera revisa cada lote de filas antes de guardarlo.

- **En contra:** no se puede estudiar a los autónomos como empresa, y hay que recargar si el filtro mejora.

## 6. Qué se predice, y sobre qué

El objetivo es que un lote acabe desierto o con una sola oferta. Es lo que cambia la decisión de presentarse, y consta
en la fuente. Predecir el ganador o el precio pedía datos que no son públicos.

Entran suministros, servicios y obras a los que puede presentarse cualquiera. Las ventas y alquileres de bienes
públicos se quitaron al ver que copaban la lista: casi nunca tienen competencia y habrían inflado el acierto. Se
decidió antes de medir el modelo.

## 7. El listón es lo que haría una persona con una hoja de cálculo

La línea base es la proporción histórica del órgano, corregida hacia la de su sector cuando hay pocos casos. La web
solo usa el modelo si gana a la línea base con el intervalo del 95 % entero por encima de cero. Si no, enseña la línea
base y lo dice.

## 8. Ninguna variable conoce el futuro

Las proporciones se calculan con los desenlaces hechos públicos antes del mes del concurso, no con los adjudicados
antes: entre una cosa y otra pasan semanas. Hay una prueba que lo vigila. La evaluación entrena de nuevo para cada mes.

Se aprende solo de concursos vistos en plazo y publicados al menos 180 días antes. Los que tienen poca competencia se
resuelven antes, y aprender de lo recién conocido inflaba las probabilidades unos 4 puntos.

- **En contra:** el modelo tarda medio año en enterarse de un cambio del mercado.

## 9. Una web estática que lleva dentro sus datos

No hay servidor ni base de datos encendida: la página sigue en pie aunque el proceso se pare. Las consultas SQL las
ejecuta DuckDB dentro del navegador, con todo servido desde la misma web.

El fichero es una base de DuckDB y no Parquet porque el lector de Parquet del navegador se descarga de un servidor
ajeno. Se guarda en el formato de la versión 1.0, que es el que entienden todas.

## 10. Si algo falla, no se publica

Una prueba de datos que no pasa detiene la ejecución antes de escribir en el almacén. La web se queda con lo anterior,
avisa a los tres días sin novedades y a los catorce retira la lista de concursos.

## 11. Un recuento de ofertas que no puede ser cierto no se usa

Algunos órganos rellenan las ofertas recibidas con el número de ganadores. Si uno adjudica 50 o más lotes en un año y casi
nunca declara más ofertas que ganadores, su recuento de ese año se marca y no cuenta para nada. Es una regla, no una lista
de nombres, y otra prueba comprueba que ninguno se cuela.

- **En contra:** puede descartar a algún órgano que de verdad tenga siempre un solo candidato.

## 12. Un día sin conexión no es un fallo

Hacienda no contesta a algunas máquinas de GitHub. La pasada diaria avisa y sigue con lo que tenga, porque al día siguiente
relee el mes entero. Un cambio de formato sí para la publicación, y tres días sin novedades abren una incidencia.
