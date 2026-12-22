"""Grafo de Dagster: el bronce por fuente y mes, y encima los modelos de dbt con sus pruebas.

No hay servidor de Dagster: cada ejecución de GitHub Actions materializa lo que toca y termina.
"""

# Sin `from __future__ import annotations`: Dagster lee los tipos de las anotaciones y no admite texto.

import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError

import dagster as dg
from dagster_dbt import DbtCliResource, DbtProject, dbt_assets
from deltalake import DeltaTable

from .carga import Resumen, cargar_mes
from .fuentes import FUENTES, DescargaIncompleta, meses
from .rutas import RAIZ, carpeta_lago, carpeta_salida
from .tablas import ESQUEMAS, Lago

PRIMER_MES = "2022-01"

particiones = dg.MultiPartitionsDefinition(
    {
        "fuente": dg.StaticPartitionsDefinition(sorted(FUENTES)),
        "mes": dg.StaticPartitionsDefinition(meses(PRIMER_MES, f"{datetime.now(UTC):%Y-%m}")),
    }
)


class Opciones(dg.Config):
    locales: dict[str, str] = {}
    forzar: bool = False
    tolerar: bool = False


def se_recupera_solo(ex: Exception, mes: str) -> bool:
    """¿Bastará con volver mañana? Hacienda no contesta a algunas máquinas, y el día 1 puede faltar el fichero."""
    if isinstance(ex, HTTPError):
        return ex.code == 404 and mes == f"{datetime.now(UTC):%Y-%m}"
    return True


def cargar_o_avisar(lago: Lago, fuente: str, mes: str, local: Path | None, forzar: bool, *, tolerar: bool) -> Resumen:
    try:
        return cargar_mes(lago, fuente, mes, RAIZ / "descargas", local=local, forzar=forzar)
    except (DescargaIncompleta, HTTPError) as ex:
        if not (tolerar and se_recupera_solo(ex, mes)):
            raise
        print(f"::warning::{fuente} {mes}: no se ha podido descargar y se reintentará mañana ({ex})", flush=True)
        return Resumen(fuente, mes, omitido=True, sin_conexion=True)


@dg.multi_asset(
    specs=[dg.AssetSpec(["bronce", t], group_name="bronce", kinds={"deltalake"}) for t in ESQUEMAS],
    partitions_def=particiones,
    # Un corte de red ya lo reintenta la descarga; esto cubre lo demás.
    retry_policy=dg.RetryPolicy(max_retries=1, delay=60),
)
def bronce(context: dg.AssetExecutionContext, config: Opciones) -> Iterator[dg.MaterializeResult]:
    clave = context.partition_key.keys_by_dimension
    fuente, mes = clave["fuente"], clave["mes"]
    local = config.locales.get(f"{fuente}|{mes}")
    r = cargar_o_avisar(
        Lago(carpeta_lago()), fuente, mes, Path(local) if local else None, config.forzar, tolerar=config.tolerar
    )
    context.log.info(f"{r.dict()}")
    RESUMENES.append(r)
    for t in ESQUEMAS:
        yield dg.MaterializeResult(["bronce", t], metadata={"nuevas": r.nuevas, "omitido": r.omitido, "mes": mes})


RESUMENES: list[Resumen] = []

proyecto_dbt = DbtProject(project_dir=RAIZ / "dbt", profiles_dir=RAIZ / "dbt")


def _preparar_manifiesto() -> Path:
    if not proyecto_dbt.manifest_path.exists():
        proyecto_dbt.preparer.prepare(proyecto_dbt)
    return proyecto_dbt.manifest_path


@dbt_assets(manifest=_preparar_manifiesto(), project=proyecto_dbt)
def modelos(context: dg.AssetExecutionContext, dbt: DbtCliResource):
    yield from dbt.cli(["build"], context=context).stream()


recursos = {"dbt": DbtCliResource(project_dir=proyecto_dbt)}
defs = dg.Definitions(assets=[bronce, modelos], resources=recursos)


def cargar(
    pares: list[tuple[str, str]],
    *,
    locales: dict[str, str] | None = None,
    forzar: bool = False,
    tolerar: bool = False,
) -> list[Resumen]:
    """Materializa el bronce de cada (fuente, mes). Un mes que falla no impide cargar los demás.

    Con `tolerar`, no poder descargar es un aviso y no un error; un fichero que incumple el contrato lo es siempre.
    """
    RESUMENES.clear()
    fallos = []
    with dg.DagsterInstance.ephemeral() as inst:
        for fuente, mes in pares:
            r = dg.materialize(
                [bronce],
                partition_key=dg.MultiPartitionKey({"fuente": fuente, "mes": mes}),
                run_config={
                    "ops": {"bronce": {"config": {"locales": locales or {}, "forzar": forzar, "tolerar": tolerar}}}
                },
                instance=inst,
                raise_on_error=False,
            )
            if not r.success:
                fallos.append(f"{fuente} {mes}")
    if fallos:
        raise RuntimeError(f"no se han podido cargar: {', '.join(fallos)}")
    return list(RESUMENES)


def preparar_opcionales(lago: Lago) -> None:
    """Tablas que se llenan aparte: si todavía no existen, vacías, para que dbt siempre pueda leerlas."""
    from .ted import ESQUEMA

    if not lago.existe("ted"):
        DeltaTable.create(lago.ruta("ted"), schema=ESQUEMA, partition_by=["mes"])


def transformar() -> None:
    """Modelos y pruebas de dbt. Una prueba que falla para la ejecución antes de publicar."""
    os.environ["CONCURRE_LAGO"] = carpeta_lago().as_posix()
    preparar_opcionales(Lago(carpeta_lago()))
    salida = carpeta_salida()
    salida.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("CONCURRE_DUCKDB", (salida / "concurre.duckdb").as_posix())
    with dg.DagsterInstance.ephemeral() as inst:
        dg.materialize([modelos], resources=recursos, instance=inst)
