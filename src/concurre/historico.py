"""Carga histórica: cada mes se lee en su propio trabajo y al final se consolida todo de una vez.

Dos consolidaciones equivalentes sobre los mismos ficheros:
  spark   PySpark con Delta, repartido en los núcleos de la máquina
  duckdb  un solo proceso con DuckDB y delta-rs
Se miden las dos y se comprueba que dejan las mismas tablas. La que se publica es la de Spark; el
resultado de la comparación está en docs/historico.md.
"""

from __future__ import annotations

import json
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


def consolidar_duckdb(entrada: Path, lago: Path) -> dict[str, float]:
    tiempos = {}
    with duckdb.connect() as c:
        c.execute("set preserve_insertion_order = false; set TimeZone = 'UTC'")
        for nombre, esquema in ESQUEMAS.items():
            t0 = time.monotonic()
            clave = ", ".join(CLAVES[nombre])
            lector = c.execute(
                f"""select * from read_parquet('{entrada.as_posix()}/{nombre}__*.parquet')
                    qualify row_number() over (partition by {clave} order by fichero, visto) = 1"""
            ).to_arrow_reader(200_000)
            write_deltalake(
                str(lago / nombre),
                pa.RecordBatchReader.from_batches(esquema, (b.cast(esquema) for b in lector)),
                partition_by=["fuente", "mes"],
                writer_properties=_ZSTD,
            )
            tiempos[nombre] = round(time.monotonic() - t0, 1)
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
        .config("spark.driver.memory", "10g")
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
            w = Window.partitionBy(*CLAVES[nombre]).orderBy("fichero", "visto")
            (
                spark.read.parquet(f"{entrada.resolve().as_posix()}/{nombre}__*.parquet")
                .withColumn("_n", F.row_number().over(w))
                .where("_n = 1")
                .drop("_n")
                # Un fichero por partición: son meses pequeños y luego se leen enteros.
                .repartition("fuente", "mes")
                .write.format("delta")
                .partitionBy("fuente", "mes")
                .save((lago / nombre).resolve().as_posix())
            )
            tiempos[nombre] = round(time.monotonic() - t0, 1)
    finally:
        spark.stop()
    _anotar_cargas(entrada, lago)
    return tiempos


def comparar(a: Path, b: Path) -> dict[str, dict]:
    """Mismas filas en las dos versiones, columna a columna."""
    out = {}
    with duckdb.connect() as c:
        c.execute("set TimeZone = 'UTC'")
        for nombre, esquema in ESQUEMAS.items():
            cols = ", ".join(f'"{x}"' for x in esquema.names)
            for alias, lago in (("a", a), ("b", b)):
                c.register(f"{nombre}_{alias}", DeltaTable(str(lago / nombre)).to_pyarrow_dataset())
            na, nb = (c.execute(f"select count(*) from {nombre}_{x}").fetchall()[0][0] for x in "ab")
            distintas = c.execute(
                f"""select count(*) from (
                    (select {cols} from {nombre}_a except all select {cols} from {nombre}_b)
                    union all (select {cols} from {nombre}_b except all select {cols} from {nombre}_a))"""
            ).fetchall()[0][0]
            out[nombre] = {"spark": na, "duckdb": nb, "filas_distintas": distintas}
    return out


def consolidar(entrada: Path, lago: Path, meses: list[str], alternativa: Path | None = None) -> dict:
    comprobar_completo(entrada, meses)
    t0 = time.monotonic()
    ts = consolidar_spark(entrada, lago)
    r = {"spark": ts, "segundos_spark": round(time.monotonic() - t0, 1)}
    r["bytes_entrada"] = sum(f.stat().st_size for f in entrada.glob("*.parquet"))
    r["ficheros_entrada"] = sum(1 for _ in entrada.glob("versiones__*.parquet"))
    if alternativa:
        t0 = time.monotonic()
        r["duckdb"] = consolidar_duckdb(entrada, alternativa)
        r["segundos_duckdb"] = round(time.monotonic() - t0, 1)
        r["comparacion"] = comparar(lago, alternativa)
        if any(x["filas_distintas"] for x in r["comparacion"].values()):
            raise RuntimeError(f"las dos consolidaciones no coinciden: {json.dumps(r['comparacion'])}")
    return r
