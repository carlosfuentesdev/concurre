"""Línea base, modelo y evaluación por meses sucesivos.

Pregunta: ¿este lote acabará desierto o con una sola oferta?

Línea base: la proporción histórica del órgano, suavizada hacia la de su sector. Es lo que haría a mano
alguien con experiencia, y el listón que el modelo tiene que superar para publicarse.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

SEMILLA = 7
# Lo que tiene poca competencia se resuelve antes. Aprender de concursos recientes, o evaluarlos, contaría de más esos.
MADURACION_DIAS = 180
CORTE = 0.10  # se juzga el 10 % mejor puntuado: lo que una pyme miraría de verdad

NUMERICAS = [
    "presupuesto_log", "valor_estimado_log", "n_lotes", "n_criterios", "peso_precio", "duracion_meses",
    "dias_plazo", "mes", "tasa_todo", "tasa_cpv2", "tasa_cpv4", "tasa_organo", "tasa_organo_cpv2",
    "media_ofertas_cpv4", "media_ofertas_organo", "media_ofertas_organo_cpv2", "n_organo", "n_cpv4",
    "n_organo_cpv2", "cuota_principal", "empresas", "base",
]  # fmt: skip
CATEGORICAS = ["fuente", "tipo", "procedimiento", "urgencia", "sistema", "presentacion", "cpv2", "comunidad"]
LOGICAS = ["sobre_umbral_ue", "fondos_ue", "prorroga", "exige_clasificacion"]
VARIABLES = NUMERICAS + CATEGORICAS + LOGICAS

PARAMETROS = {
    "objective": "binary",
    "learning_rate": 0.04,
    "num_leaves": 63,
    "min_data_in_leaf": 200,
    "feature_fraction": 0.7,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "lambda_l2": 5.0,
    "cat_smooth": 50,
    "seed": SEMILLA,
    "deterministic": True,
    "force_col_wise": True,
    "verbosity": -1,
}
RONDAS = 400


def _suavizar(poca, n, previa, k: float):
    """Proporción con k observaciones ficticias iguales a la previa: con pocos datos manda la previa."""
    return (poca.fillna(0) + k * previa) / (n.fillna(0) + k)


def preparar(d: pd.DataFrame) -> pd.DataFrame:
    """Variables a partir de los recuentos ya fechados que calcula dbt. No aprende nada de `d`."""
    x = d.copy()
    x["tasa_todo"] = _suavizar(x.poca_todo, x.n_todo, 0.4, 10)
    x["tasa_cpv2"] = _suavizar(x.poca_cpv2, x.n_cpv2, x.tasa_todo, 20)
    x["tasa_cpv4"] = _suavizar(x.poca_cpv4, x.n_cpv4, x.tasa_cpv2, 20)
    x["tasa_organo"] = _suavizar(x.poca_organo, x.n_organo, x.tasa_todo, 10)
    x["base"] = _suavizar(x.poca_organo, x.n_organo, x.tasa_cpv4, 10)
    x["tasa_organo_cpv2"] = _suavizar(x.poca_organo_cpv2, x.n_organo_cpv2, x.base, 5)
    for c in ("cpv4", "organo", "organo_cpv2"):
        x[f"media_ofertas_{c}"] = x[f"ofertas_{c}"] / x[f"n_{c}"]
    # Un presupuesto de 0 o 1 euro es un relleno, no un importe.
    for c in ("presupuesto", "valor_estimado"):
        x[f"{c}_log"] = np.log1p(x[c].astype(float).where(x[c].astype(float) > 1))
    x["mes"] = pd.to_datetime(x.publicado).dt.month
    x["dias_plazo"] = x.dias_plazo.astype(float).where(x.dias_plazo.astype(float).between(0, 365))
    x["comunidad"] = x.nuts.where(x.nuts.fillna("").str.startswith("ES")).str[:4]
    for c in CATEGORICAS:
        x[c] = x[c].astype("string").fillna("?")
    for c in LOGICAS:
        x[c] = x[c].astype("boolean").astype("float")
    for c in NUMERICAS:
        x[c] = x[c].astype(float)
    return x


@dataclass
class Modelo:
    arbol: lgb.Booster
    categorias: dict[str, list[str]]

    def _matriz(self, x: pd.DataFrame) -> pd.DataFrame:
        m = x[VARIABLES].copy()
        for c, vals in self.categorias.items():
            m[c] = pd.Categorical(m[c], categories=vals)
        return m

    def predecir(self, x: pd.DataFrame) -> np.ndarray:
        return self.arbol.predict(self._matriz(x))

    def motivos(self, x: pd.DataFrame) -> tuple[np.ndarray, list[str]]:
        """Aportación de cada variable (SHAP de árbol) en log-odds; la última columna es el sesgo."""
        return self.arbol.predict(self._matriz(x), pred_contrib=True), VARIABLES


def aprendibles(x: pd.DataFrame, inicio: pd.Timestamp) -> pd.DataFrame:
    """De qué se puede aprender al empezar un mes: desenlaces ya públicos de concursos que se vieron en plazo.

    Los que aparecen por primera vez ya resueltos son otra población: nadie pudo preparar una oferta al verlos.
    """
    conocido = pd.to_datetime(x.conocido, utc=True).dt.tz_localize(None)
    maduro = pd.to_datetime(x.publicado) < inicio - pd.Timedelta(days=MADURACION_DIAS)
    return x[x.poca.notna() & (x.origen_variables == "en_plazo") & (conocido < inicio) & maduro]


def entrenar(x: pd.DataFrame, rondas: int = RONDAS) -> Modelo:
    categorias = {c: sorted(x[c].unique()) for c in CATEGORICAS}
    m = Modelo(None, categorias)  # type: ignore[arg-type]
    datos = lgb.Dataset(m._matriz(x), x.poca.astype(int), weight=x.peso, free_raw_data=True)
    m.arbol = lgb.train(PARAMETROS, datos, num_boost_round=rondas)
    return m


def acierto_arriba(y: np.ndarray, p: np.ndarray, w: np.ndarray, corte: float = CORTE) -> float:
    """Proporción de poca competencia entre los mejor puntuados, hasta reunir `corte` del peso total."""
    orden = np.lexsort((np.arange(len(p)), -p))
    acum = np.cumsum(w[orden])
    s = orden[acum <= corte * acum[-1]]
    return float(np.average(y[s], weights=w[s])) if len(s) else float("nan")


def medir(y, p, w) -> dict[str, float]:
    return {
        "auc": float(roc_auc_score(y, p, sample_weight=w)),
        "precision_media": float(average_precision_score(y, p, sample_weight=w)),
        "brier": float(brier_score_loss(y, p, sample_weight=w)),
        "acierto_10": acierto_arriba(y, p, w),
        "acierto_20": acierto_arriba(y, p, w, 0.2),
    }


def intervalo(d: pd.DataFrame, repeticiones: int = 500) -> dict[str, list[float]]:
    """Intervalo del 95 % de la mejora sobre la línea base, remuestreando órganos completos.

    Los concursos de un mismo órgano se parecen: remuestrear lotes sueltos daría intervalos demasiado
    estrechos. El 10 % mejor puntuado se elige dentro de cada mes, como se usaría.
    """
    r = np.random.default_rng(SEMILLA)
    grupos = [g for _, g in d.reset_index(drop=True).groupby("organo_id").indices.items()]
    y, w = d.poca.to_numpy(int), d.peso.to_numpy(float)
    pm, pb, mes = d.p_modelo.to_numpy(), d.p_base.to_numpy(), pd.factorize(d.mes_publicacion)[0]
    difs = {"acierto_10": [], "auc": []}
    for _ in range(repeticiones):
        i = np.concatenate([grupos[k] for k in r.integers(0, len(grupos), len(grupos))])
        a = _acierto_mensual(y[i], pm[i], w[i], mes[i]) - _acierto_mensual(y[i], pb[i], w[i], mes[i])
        difs["acierto_10"].append(a)
        difs["auc"].append(
            roc_auc_score(y[i], pm[i], sample_weight=w[i]) - roc_auc_score(y[i], pb[i], sample_weight=w[i])
        )
    return {k: [float(q) for q in np.percentile(v, [2.5, 97.5])] for k, v in difs.items()}


def _acierto_mensual(y, p, w, mes) -> float:
    """El 10 % de cada mes, juntando todos los elegidos."""
    num = den = 0.0
    for m in np.unique(mes):
        s = np.flatnonzero(mes == m)
        orden = s[np.lexsort((np.arange(len(s)), -p[s]))]
        acum = np.cumsum(w[orden])
        e = orden[acum <= CORTE * acum[-1]]
        num += float((y[e] * w[e]).sum())
        den += float(w[e].sum())
    return num / den if den else float("nan")


COLUMNAS_SQL = "select * from fct_lote_variables"


def leer(bd: Path) -> pd.DataFrame:
    with duckdb.connect(str(bd), read_only=True) as c:
        return c.sql(COLUMNAS_SQL).df()


def evaluar(d: pd.DataFrame, meses_prueba: list[date], *, min_entrenamiento: int = 5000) -> tuple[dict, pd.DataFrame]:
    """Para cada mes: entrenar con los desenlaces conocidos antes de que empiece y puntuar lo publicado en él."""
    x = preparar(d)
    con_y = x[x.poca.notna()]
    mes = pd.to_datetime(con_y.mes_publicacion)
    todos_mes = pd.to_datetime(x.mes_publicacion)
    por_mes, predichos = [], []
    for m in meses_prueba:
        inicio = pd.Timestamp(m)
        ent = aprendibles(con_y, inicio)
        pru = con_y[(mes == inicio) & (con_y.origen_variables == "en_plazo")].copy()
        if len(ent) < min_entrenamiento or pru.poca.nunique() < 2:
            continue
        modelo = entrenar(ent)
        pru["p_modelo"], pru["p_base"] = modelo.predecir(pru), pru.base
        y, w = pru.poca.to_numpy(int), pru.peso.to_numpy(float)
        por_mes.append(
            {
                "mes": f"{inicio:%Y-%m}",
                "entrenamiento": len(ent),
                "lotes": len(pru),
                "expedientes": int(pru.expediente_id.nunique()),
                "publicados": int((todos_mes == inicio).sum()),
                "tasa": float(np.average(y, weights=w)),
                "modelo": medir(y, pru.p_modelo.to_numpy(), w),
                "base": medir(y, pru.p_base.to_numpy(), w),
            }
        )
        predichos.append(pru)
        print(f"{inicio:%Y-%m}", json.dumps({k: v for k, v in por_mes[-1].items() if k != "mes"}), flush=True)
    if not predichos:
        raise ValueError("no hay meses evaluables")
    t = pd.concat(predichos, ignore_index=True)
    y, w = t.poca.to_numpy(int), t.peso.to_numpy(float)
    ms = pd.factorize(t.mes_publicacion)[0]
    ic = intervalo(t)
    total = {
        "lotes": len(t),
        "expedientes": int(t.expediente_id.nunique()),
        "organos": int(t.organo_id.nunique()),
        "tasa": float(np.average(y, weights=w)),
    }
    for nombre, col in (("modelo", "p_modelo"), ("base", "p_base")):
        total[nombre] = medir(y, t[col].to_numpy(), w) | {
            "acierto_10": _acierto_mensual(y, t[col].to_numpy(), w, ms),
            "calibracion": calibracion(y, t[col].to_numpy(), w),
        }
    total["mejora_ic95"] = ic
    total["supera_linea_base"] = ic["acierto_10"][0] > 0 and ic["auc"][0] > 0
    return {"total": total, "meses": por_mes}, t


def calibracion(y, p, w, tramos: int = 10) -> list[dict[str, float]]:
    """¿Cuando dice 70 %, pasa el 70 %? Tramos con el mismo peso."""
    orden = np.argsort(p, kind="stable")
    corte = np.minimum((np.cumsum(w[orden]) / w.sum() * tramos).astype(int), tramos - 1)
    out = []
    for t in range(tramos):
        s = orden[corte == t]
        if len(s):
            previsto, real = (float(np.average(v[s], weights=w[s])) for v in (p, y))
            out.append({"previsto": previsto, "real": real, "lotes": len(s)})
    return out
