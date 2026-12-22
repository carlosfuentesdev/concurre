"""Predicción diaria y registro a ciegas.

Cada lote abierto se puntúa una sola vez, la primera vez que se ve, y la predicción no se toca más.
Cuando se resuelve, se compara. El modelo es el del mes: entrenado con lo conocido antes de que empezara,
igual que en la evaluación.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import lightgbm as lgb
import numpy as np
import pandas as pd
import pyarrow as pa
from deltalake import DeltaTable, WriterProperties

from .modelo import Modelo, entrenar, leer, medir, preparar
from .tablas import Lago

ESQUEMA = pa.schema(
    [
        ("lote_id", pa.string()), ("predicho", pa.timestamp("us", tz="UTC")), ("modelo", pa.string()),
        ("p_modelo", pa.float64()), ("p_base", pa.float64()), ("fin_presentacion", pa.timestamp("us", tz="UTC")),
    ]
)  # fmt: skip

# Cada variable, en el motivo que entiende una persona.
GRUPOS = {
    "organo": ["tasa_organo", "base", "media_ofertas_organo", "n_organo"],
    "organo_sector": ["tasa_organo_cpv2", "media_ofertas_organo_cpv2", "n_organo_cpv2"],
    "sector": ["tasa_cpv2", "tasa_cpv4", "media_ofertas_cpv4", "n_cpv4", "cpv2"],
    "reparto": ["cuota_principal", "empresas"],
    "importe": ["presupuesto_log", "valor_estimado_log"],
    "plazo": ["dias_plazo"],
    "lotes": ["n_lotes"],
    "tramite": ["procedimiento", "urgencia", "sistema", "presentacion", "sobre_umbral_ue", "tipo", "fuente"],
    "requisitos": ["exige_clasificacion", "n_criterios", "peso_precio", "duracion_meses", "prorroga", "fondos_ue"],
    "lugar": ["comunidad"],
    "epoca": ["mes", "tasa_todo"],
}


# Lo que la web enseña junto a cada motivo.
HISTORIAL = [
    "lote_id", "n_organo", "poca_organo", "n_cpv4", "poca_cpv4", "cuota_principal", "empresas", "dias_plazo"
]  # fmt: skip
# Hasta que los concursos de un mes se resuelven pasan meses. Evaluar antes contaría solo los rápidos.
MADURACION_DIAS = 180
MIN_ENTRENAMIENTO = 5000


def meses_evaluables(desde: date, hoy: date) -> list[date]:
    """Meses cuyo último día ya tiene la maduración mínima."""
    out, m = [], desde.replace(day=1)
    while True:
        siguiente = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
        if (hoy - siguiente).days < MADURACION_DIAS:
            return out
        out.append(m)
        m = siguiente


def modelo_del_mes(lago: Lago, x: pd.DataFrame, mes: date) -> tuple[Modelo, str]:
    """Carga el modelo del mes o lo entrena si aún no existe."""
    version = f"{mes:%Y-%m}"
    d = lago.raiz / "modelo" / version
    if (d / "modelo.txt").exists():
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        return Modelo(lgb.Booster(model_file=str(d / "modelo.txt")), meta["categorias"]), version
    inicio = pd.Timestamp(mes.replace(day=1), tz="UTC")
    ent = x[x.poca.notna() & (pd.to_datetime(x.conocido, utc=True) < inicio)]
    m = entrenar(ent)
    d.mkdir(parents=True, exist_ok=True)
    m.arbol.save_model(str(d / "modelo.txt"))
    meta = {"version": version, "lotes_entrenamiento": len(ent), "categorias": m.categorias}
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return m, version


def motivos(m: Modelo, x: pd.DataFrame) -> list[dict[str, float]]:
    """Aportación de cada grupo en log-odds: positiva si empuja hacia poca competencia."""
    aport, nombres = m.motivos(x)
    pos = {v: i for i, v in enumerate(nombres)}
    sumas = {g: aport[:, [pos[v] for v in vs if v in pos]].sum(axis=1) for g, vs in GRUPOS.items()}
    return [{g: round(float(s[i]), 3) for g, s in sumas.items()} for i in range(len(x))]


def puntuar(m: Modelo, x: pd.DataFrame) -> pd.DataFrame:
    out = x[["lote_id"]].copy()
    out["p_modelo"], out["p_base"] = np.round(m.predecir(x), 4), np.round(x.base, 4)
    out["motivos"] = motivos(m, x)
    return out


def registrar(lago: Lago, puntuados: pd.DataFrame, fin: pd.Series, version: str, ahora: datetime | None = None) -> int:
    """Añade los lotes que no estaban. Nunca modifica una predicción anterior."""
    if not lago.existe("predicciones"):
        DeltaTable.create(lago.ruta("predicciones"), schema=ESQUEMA)
    if puntuados.empty:
        return 0
    t = pa.table(
        {
            "lote_id": puntuados.lote_id.tolist(),
            "predicho": [ahora or datetime.now(UTC)] * len(puntuados),
            "modelo": [version] * len(puntuados),
            "p_modelo": puntuados.p_modelo.tolist(),
            "p_base": puntuados.p_base.tolist(),
            "fin_presentacion": pd.to_datetime(fin, utc=True).dt.to_pydatetime().tolist(),
        },
        schema=ESQUEMA,
    )
    r = (
        lago.tabla("predicciones")
        .merge(t, "d.lote_id = o.lote_id", source_alias="o", target_alias="d",
               writer_properties=WriterProperties(compression="ZSTD"))
        .when_not_matched_insert_all()
        .execute()
    )  # fmt: skip
    return r["num_target_rows_inserted"]


def resultado_a_ciegas(lago: Lago, d: pd.DataFrame, minimo: int = 200) -> dict:
    """Compara lo previsto con lo ocurrido, solo si la predicción se guardó antes de conocerse el desenlace."""
    if not lago.existe("predicciones"):
        return {"predicciones": 0, "resueltas": 0}
    p = lago.tabla("predicciones").to_pyarrow_table(engine="datafusion").to_pandas()
    out: dict = {"predicciones": len(p), "desde": p.predicho.min().isoformat() if len(p) else None}
    t = p.merge(d[["lote_id", "poca", "peso", "conocido", "organo_id"]], on="lote_id")
    t = t[t.poca.notna() & (pd.to_datetime(t.conocido, utc=True) > t.predicho)]
    out["resueltas"] = len(t)
    if len(t) >= minimo and t.poca.nunique() == 2:
        y, w = t.poca.to_numpy(int), t.peso.to_numpy(float)
        out |= {
            "tasa": float(np.average(y, weights=w)),
            "modelo": medir(y, t.p_modelo.to_numpy(), w),
            "base": medir(y, t.p_base.to_numpy(), w),
        }
    return out


def predecir_abiertos(lago: Lago, d: pd.DataFrame, abiertos: pd.DataFrame, hoy: date | None = None):
    """Puntúa lo abierto. Devuelve la tabla puntuada, la versión del modelo y cuántas predicciones son nuevas."""
    hoy = hoy or datetime.now(UTC).date()
    x = preparar(d)
    m, version = modelo_del_mes(lago, x, hoy.replace(day=1))
    sel = x[x.lote_id.isin(abiertos.lote_id)]
    pts = puntuar(m, sel) if len(sel) else sel.assign(p_modelo=[], p_base=[], motivos=[])
    t = abiertos.merge(pts[["lote_id", "p_modelo", "p_base", "motivos"]], on="lote_id")
    t = t.merge(sel[HISTORIAL], on="lote_id")
    nuevas = registrar(lago, t, t.fin_presentacion, version)
    return t, version, nuevas


def guardar_evaluacion(informe: dict, carpeta: Path) -> None:
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "evaluacion.json").write_text(json.dumps(informe, ensure_ascii=False, indent=1), encoding="utf-8")


def leer_evaluacion(carpeta: Path) -> dict | None:
    f = carpeta / "evaluacion.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def del_dia(lago: Lago, bd: Path) -> dict | None:
    """Todo lo que la web necesita de la predicción. Sin desenlaces de los que aprender, nada."""
    d = leer(bd)
    with duckdb.connect(str(bd), read_only=True) as c:
        abiertos = c.sql("from lotes_abiertos").df()
    if d.poca.notna().sum() < MIN_ENTRENAMIENTO:
        print(f"solo hay {int(d.poca.notna().sum())} desenlaces conocidos: no se predice")
        return None
    t, version, nuevas = predecir_abiertos(lago, d, abiertos)
    evaluacion = leer_evaluacion(lago.raiz / "evaluacion")
    # El modelo solo se enseña si ha demostrado ganar a la línea base. Mientras tanto, manda la línea base.
    gana = bool(evaluacion and evaluacion["total"]["supera_linea_base"])
    print(json.dumps({"abiertos": len(t), "nuevas": nuevas, "modelo": version, "se_usa_el_modelo": gana}))
    return {
        "abiertos": t,
        "version": version,
        "columna": "p_modelo" if gana else "p_base",
        "evaluacion": evaluacion,
        "ciegas": resultado_a_ciegas(lago, d),
    }
