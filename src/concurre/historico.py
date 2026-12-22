"""Carga histórica: cada mes se lee en su propio trabajo y al final se consolida todo de una vez.

Dos consolidaciones equivalentes sobre los mismos ficheros:
  spark   PySpark con Delta, repartido en los núcleos de la máquina
  duckdb  un solo proceso con DuckDB y delta-rs
Se miden las dos y se comprueba que dejan las mismas tablas. La que se publica es la de Spark; el
resultado de la comparación está en docs/historico.md.
"""

from __future__ import annotations

import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from deltalake import DeltaTable, write_deltalake

from .carga import leer_fichero
from .fuentes import FUENTES, descargar
from .tablas import _UNICO, _ZSTD, CARGAS, ESQUEMAS, a_tablas

CLAVES = _UNICO | {
    "lotes": [*_UNICO["versiones"], "lote", "nombre"],
    "resultados": [*_UNICO["versiones"], "orden"],
}


def extraer(fuente: str, mes: str, salida: Path, local: Path | None = None) -> dict:
    """Un mes del histórico a Parquet, con el mismo lector y los mismos filtros que la carga diaria."""
    salida.mkdir(parents=True, exist_ok=True)
    if local:
        ruta, seg, huella = local, 0.0, f"local-{fuente}-{mes}"
    else:
        d = descargar(FUENTES[fuente].url_mes(mes), Path("descargas") / f"{fuente}_{mes}.zip", max_segundos=7200)
        ruta, seg, huella = d.ruta, d.segundos, d.huella
    t0 = time.monotonic()
    lectura = leer_fichero(ruta, fuente)
    for nombre, t in a_tablas(lectura, ruta.name).items():
        pq.write_table(t, salida / f"{nombre}__{fuente}_{mes}.parquet", compression="zstd")
    carga = {
        "fichero": ruta.name, "huella": huella, "fuente": fuente, "mes": mes, "bytes": ruta.stat().st_size,
        "cargado": datetime.now(UTC), "entradas": len(lectura.versiones) + len(lectura.cuarentena),
        "nuevas": len(lectura.versiones), "borrados": len(lectura.borrados),
        "cuarentena": len(lectura.cuarentena),
        "ultimo_dato": max((v["actualizado"] for v in lectura.versiones), default=None),
        "segundos_descarga": round(seg, 1), "segundos_proceso": round(time.monotonic() - t0, 1),
    }  # fmt: skip
    pq.write_table(pa.Table.from_pylist([carga], schema=CARGAS), salida / f"cargas__{fuente}_{mes}.parquet")
    return carga


def comprobar_completo(entrada: Path, meses: list[str]) -> None:
    """Un mes que falta no da error en ninguna consulta: solo deja cifras equivocadas."""
    faltan = [
        f"{nombre} {fuente} {mes}"
        for mes in meses
        for fuente in FUENTES
        for nombre in (*ESQUEMAS, "cargas")
        if not (entrada / f"{nombre}__{fuente}_{mes}.parquet").exists()
    ]
    if faltan:
        raise RuntimeError(f"faltan {len(faltan)} ficheros por extraer: {', '.join(faltan[:12])}")


def _anotar_cargas(entrada: Path, lago: Path) -> None:
    t = pa.concat_tables([pq.read_table(f) for f in sorted(entrada.glob("cargas__*.parquet"))])
    write_deltalake(str(lago / "cargas"), t, mode="overwrite", writer_properties=_ZSTD)


def _duckdb(memoria: str = "8GB") -> duckdb.DuckDBPyConnection:
    c = duckdb.connect()
    c.execute(f"set memory_limit = '{memoria}'; set temp_directory = '{Path(tempfile.gettempdir()).as_posix()}/duck'")
    c.execute("set preserve_insertion_order = false; set TimeZone = 'UTC'")
    return c


def consolidar_duckdb(entrada: Path, lago: Path) -> dict[str, float]:
    tiempos = {}
    with _duckdb() as c:
        for nombre, esquema in ESQUEMAS.items():
            t0 = time.monotonic()
            clave = ", ".join(CLAVES[nombre])
            origen = (
                f"read_parquet('{entrada.as_posix()}/{nombre}__*.parquet', filename = true, file_row_number = true)"
            )
            # Primero se elige la fila de cada clave, con pocas columnas; después se leen enteras solo esas.
            c.execute(
                f"""create or replace temp table elegidas as
                    select unnest(arg_min({{'fich': filename, 'fila': file_row_number}},
                                          {{'a': fichero, 'b': visto, 'c': file_row_number}}))
                    from {origen} group by {clave}"""
            )
            lector = c.sql(
                f"""select o.* exclude (filename, file_row_number) from {origen} o
                    semi join elegidas e on o.filename = e.fich and o.file_row_number = e.fila"""
            ).to_arrow_reader(100_000)
            write_deltalake(
                str(lago / nombre),
                pa.RecordBatchReader.from_batches(esquema, (b.cast(esquema) for b in lector)),
                partition_by=["fuente", "mes"],
                writer_properties=_ZSTD,
            )
            tiempos[nombre] = round(time.monotonic() - t0, 1)
            print(f"duckdb {nombre}: {tiempos[nombre]} s", flush=True)
    _anotar_cargas(entrada, lago)
    return tiempos


def sesion_spark():
    from delta import configure_spark_with_delta_pip
    from pyspark.errors import PySparkRuntimeError
    from pyspark.sql import SparkSession

    b = (
        SparkSession.builder.appName("concurre-historico")
        .master("local[*]")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        .config("spark.sql.session.timeZone", "UTC")
        # delta-rs y DuckDB esperan microsegundos, no el INT96 antiguo.
        .config("spark.sql.parquet.outputTimestampType", "TIMESTAMP_MICROS")
        .config("spark.sql.parquet.compression.codec", "zstd")
        .config("spark.driver.memory", "9g")
        .config("spark.sql.shuffle.partitions", "32")
        .config("spark.ui.enabled", "false")
    )
    # Al arrancar baja Delta de Maven Central, que a veces falla.
    for intento in range(1, 4):
        try:
            return configure_spark_with_delta_pip(b).getOrCreate()
        except PySparkRuntimeError:
            if intento == 3:
                raise
            time.sleep(30 * intento)


def consolidar_spark(entrada: Path, lago: Path) -> dict[str, float]:
    from pyspark.sql import Window
    from pyspark.sql import functions as F

    tiempos = {}
    t0 = time.monotonic()
    spark = sesion_spark()
    spark.sparkContext.setLogLevel("WARN")
    tiempos["arranque"] = round(time.monotonic() - t0, 1)
    try:
        for nombre in ESQUEMAS:
            t0 = time.monotonic()
            w = Window.partitionBy(*CLAVES[nombre]).orderBy("fichero", "visto", "_fila")
            (
                spark.read.parquet(f"{entrada.resolve().as_posix()}/{nombre}__*.parquet")
                .withColumn("_fila", F.col("_metadata.row_index"))
                .withColumn("_n", F.row_number().over(w))
                .where("_n = 1")
                .drop("_n", "_fila")
                # Un fichero por partición: son meses pequeños y luego se leen enteros.
                .repartition("fuente", "mes")
                .write.format("delta")
                .partitionBy("fuente", "mes")
                .save((lago / nombre).resolve().as_posix())
            )
            tiempos[nombre] = round(time.monotonic() - t0, 1)
            print(f"spark {nombre}: {tiempos[nombre]} s", flush=True)
    finally:
        spark.stop()
    _anotar_cargas(entrada, lago)
    return tiempos


def comparar(a: Path, b: Path) -> dict[str, dict]:
    """¿Tienen las dos versiones las mismas filas?

    De cada partición se compara el número de filas y la suma de sus huellas, que no depende del orden y no
    obliga a tener las tablas en memoria. Solo donde no coinciden se cuentan las filas distintas.
    """
    out = {}
    with _duckdb() as c:
        for nombre, esquema in ESQUEMAS.items():
            cols = ", ".join(f'"{x}"' for x in esquema.names)
            resumen = {}
            for alias, lago in (("a", a), ("b", b)):
                c.register(f"{nombre}_{alias}", DeltaTable(str(lago / nombre)).to_pyarrow_dataset())
                filas = c.execute(
                    f"select fuente, mes, count(*), sum(hash({cols})::hugeint) from {nombre}_{alias} group by all"
                ).fetchall()
                resumen[alias] = {(f, m): (n, h) for f, m, n, h in filas}
            distintas = 0
            for k in resumen["a"].keys() | resumen["b"].keys():
                if resumen["a"].get(k) == resumen["b"].get(k):
                    continue
                x, y = (
                    f"""select {cols} from {nombre}_{z}
                        where fuente is not distinct from $1 and mes is not distinct from $2"""
                    for z in "ab"
                )
                distintas += c.execute(
                    f"select count(*) from (({x} except all {y}) union all ({y} except all {x}))", list(k)
                ).fetchall()[0][0]
            na, nb = (sum(n for n, _ in resumen[z].values()) for z in "ab")
            out[nombre] = {"spark": na, "duckdb": nb, "filas_distintas": distintas}
            print(nombre, out[nombre], flush=True)
    return out


def consolidar(entrada: Path, lago: Path, meses: list[str], motor: str) -> dict:
    """Un motor por proceso: la máquina virtual de Spark no devuelve la memoria hasta que el proceso acaba."""
    comprobar_completo(entrada, meses)
    t0 = time.monotonic()
    tablas = {"spark": consolidar_spark, "duckdb": consolidar_duckdb}[motor](entrada, lago)
    return {
        "motor": motor,
        "segundos": round(time.monotonic() - t0, 1),
        "por_tabla": tablas,
        "meses": len(meses),
        "bytes_entrada": sum(f.stat().st_size for f in entrada.glob("*.parquet")),
    }
