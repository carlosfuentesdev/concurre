"""Grafo de Dagster: el bronce por fuente y mes, y encima los modelos de dbt con sus pruebas.

No hay servidor de Dagster: cada ejecución de GitHub Actions materializa lo que toca y termina.
"""

# Sin `from __future__ import annotations`: Dagster lee los tipos de las anotaciones y no admite texto.

import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import dagster as dg
from dagster_dbt import DbtCliResource, DbtProject, dbt_assets
from deltalake import DeltaTable

from .carga import Resumen, cargar_mes
from .fuentes import FUENTES, meses
from .tablas import ESQUEMAS, Lago

RAIZ = Path(__file__).resolve().parents[2]
PRIMER_MES = "2022-01"


def carpeta_lago() -> Path:
    return Path(os.environ.get("CONCURRE_LAGO", RAIZ / "lago")).resolve()


def carpeta_salida() -> Path:
    return Path(os.environ.get("CONCURRE_SALIDA", RAIZ / "salida")).resolve()


particiones = dg.MultiPartitionsDefinition(
    {
        "fuente": dg.StaticPartitionsDefinition(sorted(FUENTES)),
        "mes": dg.StaticPartitionsDefinition(meses(PRIMER_MES, f"{datetime.now(UTC):%Y-%m}")),
    }
)


class Opciones(dg.Config):
    locales: dict[str, str] = {}
    forzar: bool = False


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
    r = cargar_mes(
        Lago(carpeta_lago()),
        fuente,
        mes,
        RAIZ / "descargas",
        local=Path(local) if local else None,
        forzar=config.forzar,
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
    pares: list[tuple[str, str]], *, locales: dict[str, str] | None = None, forzar: bool = False
) -> list[Resumen]:
    """Materializa el bronce de cada (fuente, mes). Un mes que falla no impide cargar los demás."""
    RESUMENES.clear()
    fallos = []
    with dg.DagsterInstance.ephemeral() as inst:
        for fuente, mes in pares:
            r = dg.materialize(
                [bronce],
                partition_key=dg.MultiPartitionKey({"fuente": fuente, "mes": mes}),
                run_config={"ops": {"bronce": {"config": {"locales": locales or {}, "forzar": forzar}}}},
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
