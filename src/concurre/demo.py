"""Los ficheros que lee la web. La página es estática: lleva dentro su copia de los datos."""

from __future__ import annotations

import json
import math
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb

LIMITE_BYTES = 50_000_000
MIN_LOTES = 30  # con menos, una proporción no dice nada


def _limpio(v):
    if isinstance(v, float):
        return None if math.isnan(v) or math.isinf(v) else round(v, 4)
    if isinstance(v, datetime):
        return v.astimezone(UTC).isoformat(timespec="seconds")
    if isinstance(v, date):
        return v.isoformat()
    return v


def filas(c: duckdb.DuckDBPyConnection, sql: str, *parametros) -> list[dict]:
    r = c.execute(sql, list(parametros))
    cols = [d[0] for d in r.description]
    return [{k: _limpio(v) for k, v in zip(cols, f, strict=True)} for f in r.fetchall()]


_MEDIDAS = """
    count(*) as lotes,
    avg((ofertas = 1)::integer) filter (desenlace = 'adjudicado' and ofertas >= 1) as un_licitador,
    avg((desenlace = 'desierto')::integer) as desierto,
    median(ofertas) filter (desenlace = 'adjudicado' and ofertas >= 1) as ofertas_mediana,
    avg(ofertas) filter (desenlace = 'adjudicado' and ofertas between 1 and 500) as ofertas_media,
    median(1 - importe / presupuesto) filter (
        desenlace = 'adjudicado' and adjudicatarios = 1 and presupuesto > 1 and importe > 1
        and importe <= presupuesto and coalesce(sistema, '0') = '0') as rebaja_mediana,
    median(date_diff('day', publicado, adjudicado)) filter (
        desenlace = 'adjudicado' and not aviso_fechas_imposibles and publicado is not null) as dias_mediana
"""
# Lo que se compara en «El mercado»: lotes terminados y abiertos a cualquiera.
_BASE = "from fct_adjudicacion as a where abierto_a_todos and desenlace in ('adjudicado', 'desierto')"


def mercado(c) -> dict:
    ultimo = c.execute(f"select max(adjudicado) {_BASE} and adjudicado <= today()").fetchall()[0][0]
    if ultimo is None:
        return {"desde": None, "hasta": None, "total": None, "sectores": [], "territorios": [], "meses": []}
    # Los doce últimos meses completos, para no comparar temporadas distintas.
    hasta = date(ultimo.year, ultimo.month, 1)
    desde = date(hasta.year - 1, hasta.month, 1)
    cobertura = c.execute("select max(primero)::date from (select min(primer_dato) as primero from salud_fuente)")
    leido_desde = cobertura.fetchall()[0][0]
    periodo = f"{_BASE} and adjudicado >= ? and adjudicado < ?"
    return {
        "desde": desde.isoformat(),
        "hasta": hasta.isoformat(),
        # Si la carga empieza dentro del periodo, las cifras son de una parte y la web lo avisa.
        "leido_desde": leido_desde.isoformat(),
        "total": filas(c, f"select {_MEDIDAS} {periodo}", desde, hasta)[0],
        "sectores": filas(
            c,
            f"""select cpv_division as codigo, d.nombre, m.* exclude (cpv_division) from (
                    select cpv_division, {_MEDIDAS} {periodo} group by cpv_division having count(*) >= {MIN_LOTES}
                ) as m inner join dim_cpv as d on d.codigo = m.cpv_division order by lotes desc""",
            desde,
            hasta,
        ),
        "territorios": filas(
            c,
            f"""select t.nuts as codigo, t.nombre, m.* exclude (nuts4) from (
                    select left(nuts, 4) as nuts4, {_MEDIDAS} {periodo} and length(nuts) >= 4
                    group by all having count(*) >= {MIN_LOTES}
                ) as m inner join dim_territorio as t on t.nuts = m.nuts4 order by lotes desc""",
            desde,
            hasta,
        ),
        "meses": filas(
            c,
            f"""select strftime(adjudicado, '%Y-%m') as mes, {_MEDIDAS} {_BASE} and adjudicado < ?
                and adjudicado >= ? group by all having count(*) >= {MIN_LOTES} order by mes""",
            hasta,
            leido_desde,
        ),
    }


def salud(c, pruebas: dict | None) -> dict:
    avisos = filas(
        c,
        """select count(*) as lotes, sum(aviso_sin_ofertas::int) as sin_ofertas,
            sum(aviso_ofertas_inverosimiles::int) as ofertas_inverosimiles,
            sum(aviso_importe_simbolico::int) as importe_simbolico,
            sum(aviso_sobre_presupuesto::int) as sobre_presupuesto,
            sum(aviso_fechas_imposibles::int) as fechas_imposibles from fct_adjudicacion""",
    )[0]
    historia = filas(
        c,
        """select count(*) as versiones, count(distinct expediente_id) as expedientes,
            max(n_version) as maximo,
            (select count(*) from fct_cambio_estado where retrocede) as retrocesos,
            (select count(*) from plata_retirados) as retirados from dim_expediente""",
    )[0]
    ted = filas(
        c,
        "select count(*) as lotes, sum(coincide::int) as coinciden, min(fecha) as desde, max(fecha) as hasta "
        "from contraste_ted",
    )[0]
    return {"fuentes": filas(c, "from salud_fuente order by fuente"), "avisos": avisos, "historia": historia,
            "ted": ted, "pruebas": pruebas}  # fmt: skip


def codigos(c) -> dict:
    return {
        "sectores": {f["codigo"]: f["nombre"] for f in filas(c, "from dim_cpv where nivel = 2")},
        "territorios": {f["nuts"]: f["nombre"] for f in filas(c, "from dim_territorio where nivel >= 2")},
        "campos": {
            campo: {f["codigo"]: f["nombre"] for f in filas(c, "from codigos where campo = ?", campo)}
            for campo in ("procedimiento", "tipo", "estado", "resultado")
        },
    }


def pruebas_dbt(resultados: Path) -> dict | None:
    """Cuántas pruebas de datos ha pasado esta ejecución, según el propio dbt."""
    candidatos = sorted(resultados.glob("**/run_results.json"), key=lambda p: p.stat().st_mtime)
    if not candidatos:
        return None
    r = json.loads(candidatos[-1].read_text(encoding="utf-8"))
    ps = [x for x in r["results"] if x["unique_id"].startswith(("test.", "unit_test."))]
    return {"total": len(ps), "pasan": sum(x["status"] in ("pass", "success") for x in ps)}


def exportar(bd: Path, salida: Path, extra: dict | None = None, dbt_target: Path | None = None) -> dict[str, int]:
    salida.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(bd), read_only=True) as c:
        c.execute("set TimeZone = 'UTC'")
        ficheros = {
            "mercado": mercado(c),
            "salud": salud(c, pruebas_dbt(dbt_target) if dbt_target else None),
            "codigos": codigos(c),
        } | (extra or {})
    ficheros["indice"] = {"generado": datetime.now(UTC).isoformat(timespec="seconds"), "ficheros": sorted(ficheros)}
    for nombre, datos in ficheros.items():
        (salida / f"{nombre}.json").write_text(
            json.dumps(datos, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8"
        )
    tam = {f.name: f.stat().st_size for f in salida.iterdir() if f.is_file()}
    if sum(tam.values()) > LIMITE_BYTES:
        raise RuntimeError(f"los datos de la web pasan de {LIMITE_BYTES} bytes: {tam}")
    return tam
