"""Los ficheros que lee la web. La página es estática: lleva dentro su copia de los datos."""

from __future__ import annotations

import json
import math
import shutil
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pandas as pd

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
_BASE = (
    "from fct_adjudicacion as a where en_estudio and not aviso_recuento_dudoso "
    "and desenlace in ('adjudicado', 'desierto')"
)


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
            sum(aviso_recuento_dudoso::int) as recuento_dudoso,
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


MOTIVOS_VISIBLES = 3
N_TROZOS = 64


def abiertos(t: pd.DataFrame, columna: str) -> list[dict]:
    """Un elemento por expediente, con sus lotes. La probabilidad del expediente es la media de sus lotes."""
    out = []
    if t.empty:
        return out
    t = t.assign(p=t[columna].astype(float)).sort_values(["expediente_id", "p"], ascending=[True, False])
    for eid, g in t.groupby("expediente_id", sort=False):
        f = g.iloc[0]
        suma = pd.DataFrame(list(g.motivos)).mean().to_dict() if columna == "p_modelo" else {}
        # La época del año y la media nacional empujan a todos por igual: no explican este concurso.
        fuertes = sorted((k for k in suma if k != "epoca"), key=lambda k: -abs(suma[k]))[:MOTIVOS_VISIBLES]
        total = _num(f.presupuesto_expediente)
        lotes = g[g.lote != "unico"]
        out.append(
            {
                "id": eid,
                "expediente": _corto(f.expediente, 500),
                "titulo": _corto(f.titulo, 220),
                "organo": _corto(f.organo, 500),
                "enlace": _corto(f.enlace, 500),
                "sector": _corto(f.cpv2, 9),
                "nuts": _corto(f.nuts, 9),
                "tramite": _corto(f.procedimiento, 9),
                "importe": total if total and total > 1 else None,
                "fin": _limpio(pd.Timestamp(f.fin_presentacion).to_pydatetime()),
                "p": round(float(g.p.mean()), 3),
                "motivos": [[k, round(suma[k], 2)] for k in fuertes],
                "organo_n": _num(f.n_organo),
                "organo_poca": _num(f.poca_organo),
                "sector_n": _num(f.n_cpv4),
                "sector_poca": _num(f.poca_cpv4),
                "principal": _num(f.cuota_principal),
                "empresas": _num(f.empresas),
                "plazo": _num(f.dias_plazo),
                "n_lotes": len(lotes),
                "lotes": [
                    [x.lote, _corto(x.nombre_lote, 120), _num(x.presupuesto), round(float(x.p), 3)]
                    for x in lotes.head(20).itertuples()
                ],
            }
        )
    return sorted(out, key=lambda e: (-e["p"], e["id"]))


def _num(v) -> float | None:
    return None if v is None or pd.isna(v) else round(float(v), 2)


def _corto(v, n: int) -> str | None:
    if v is None or pd.isna(v):
        return None
    return v if len(v) <= n else v[: v.rfind(" ", 0, n)] + "…"


def trozo(eid: str) -> int:
    """El mismo cálculo que hace la web para saber qué fichero pedir."""
    return sum(eid.encode("utf-16-le")[::2]) % N_TROZOS


def historias(c, ids: list[str], destacadas: int = 1500) -> tuple[dict[int, dict], list[dict]]:
    """Todas las versiones de los concursos abiertos y de los que más han cambiado en el último año."""
    c.register("pedidos", pd.DataFrame({"expediente_id": pd.Series(ids, dtype="string")}))
    c.execute(
        f"""create or replace temp table elegidos as
        select expediente_id from pedidos union
        select expediente_id from (
            select expediente_id, max(n_version) as n from dim_expediente
            group by all having max(valido_desde) > (select max(valido_desde) from dim_expediente) - interval 12 month
                and max(n_version) >= 4
            order by n desc, expediente_id limit {int(destacadas)})"""
    )
    fs = c.execute(
        """select e.expediente_id, e.expediente, e.titulo, o.nombre as organo, e.enlace, e.valido_desde,
            e.conocido_desde, e.estado, e.fin_presentacion, e.presupuesto, e.n_lotes, e.retirado
        from dim_expediente as e inner join elegidos using (expediente_id)
        left join dim_organo as o on o.organo_id = e.organo_id and o.vigente
        order by e.expediente_id, e.n_version"""
    ).fetchall()
    trozos: dict[int, dict] = {i: {} for i in range(N_TROZOS)}
    for eid, exp, titulo, organo, enlace, desde, visto, estado, fin, presupuesto, lotes, retirado in fs:
        e = trozos[trozo(eid)].setdefault(eid, {"versiones": []})
        e |= {"expediente": exp, "titulo": _corto(titulo, 220), "organo": organo, "enlace": enlace,
              "retirado": _limpio(retirado)}  # fmt: skip
        e["versiones"].append([_limpio(desde), _limpio(visto), estado, _limpio(fin), _limpio(presupuesto), lotes])
    todas = [(eid, e) for t in trozos.values() for eid, e in t.items()]
    todas.sort(key=lambda x: (-len(x[1]["versiones"]), x[0]))
    lista = [
        {"id": eid, "titulo": e["titulo"], "organo": e["organo"], "versiones": len(e["versiones"])}
        for eid, e in todas[:40]
    ]
    return trozos, lista


def base_consultable(c, fichero: Path) -> int:
    """Un año de lotes terminados en un fichero DuckDB que el navegador abre tal cual."""
    fichero.unlink(missing_ok=True)
    # Formato de la 1.0: la DuckDB del navegador va por detrás de la que usa el proceso.
    c.execute(f"attach '{fichero.as_posix()}' as web (storage_version 'v1.0.0')")
    c.execute(
        """create table web.lotes as
        select a.expediente_id, e.expediente, o.nombre as organo, t.nombre as comunidad, s.nombre as sector, a.cpv,
            p.nombre as procedimiento, a.publicado, a.adjudicado, a.desenlace, a.ofertas,
            a.presupuesto::decimal(15, 2) as presupuesto, a.importe::decimal(15, 2) as importe,
            m.nombre as empresa
        from fct_adjudicacion as a
        inner join dim_expediente as e on e.expediente_id = a.expediente_id and e.vigente
        left join dim_organo as o on o.organo_id = a.organo_id and o.vigente
        left join dim_territorio as t on t.nuts = left(a.nuts, 4)
        left join dim_cpv as s on s.codigo = a.cpv_division
        left join codigos as p on p.campo = 'procedimiento' and p.codigo = a.procedimiento
        left join dim_empresa as m on m.nif = a.adjudicatario_nif
        where a.en_estudio and not a.aviso_recuento_dudoso and a.desenlace in ('adjudicado', 'desierto')
            and a.adjudicado > (select max(informado) from fct_adjudicacion)::date - interval 12 month
        order by a.adjudicado, a.expediente_id"""
    )
    n = c.execute("select count(*) from web.lotes").fetchall()[0][0]
    c.execute("detach web")
    return n


def exportar(bd: Path, salida: Path, *, dbt_target: Path | None = None, prediccion: dict | None = None,
             ejecuciones: list[dict] | None = None) -> dict[str, int]:  # fmt: skip
    if salida.exists():
        shutil.rmtree(salida)
    (salida / "historias").mkdir(parents=True)
    pred = prediccion or {}
    lista = abiertos(pred["abiertos"], pred["columna"]) if pred else []
    with duckdb.connect() as c:
        # La base del proceso, solo de lectura; el fichero para el navegador se adjunta aparte.
        c.execute(f"attach '{bd.as_posix()}' as proceso (read_only)")
        c.execute("use proceso")
        c.execute("set TimeZone = 'UTC'")
        trozos, destacadas = historias(c, [e["id"] for e in lista])
        ficheros: dict = {
            "mercado": mercado(c),
            "salud": salud(c, pruebas_dbt(dbt_target) if dbt_target else None) | {"ejecuciones": ejecuciones or []},
            "codigos": codigos(c),
            "destacadas": destacadas,
            "abiertos": {"metodo": pred.get("columna"), "version": pred.get("version"), "concursos": lista},
            "acierta": {"evaluacion": pred.get("evaluacion"), "ciegas": pred.get("ciegas")},
        }
        ficheros |= {f"historias/{i}": t for i, t in trozos.items() if t}
        filas_sql = base_consultable(c, salida / "concurre.duckdb")
    ultimo = max((f["ultimo_dato"] for f in ficheros["salud"]["fuentes"]), default=None)
    ficheros["indice"] = {
        "generado": datetime.now(UTC).isoformat(timespec="seconds"),
        "ultimo_dato": ultimo,
        "abiertos": len(lista),
        "lotes_consultables": filas_sql,
    }
    for nombre, datos in ficheros.items():
        (salida / f"{nombre}.json").write_text(
            json.dumps(datos, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8"
        )
    tam = {f.relative_to(salida).as_posix(): f.stat().st_size for f in salida.rglob("*") if f.is_file()}
    if sum(tam.values()) > LIMITE_BYTES:
        raise RuntimeError(f"los datos de la web pasan de {LIMITE_BYTES} bytes: {tam}")
    return {k: v for k, v in tam.items() if "/" not in k} | {"historias": sum(v for k, v in tam.items() if "/" in k)}
