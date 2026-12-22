from datetime import UTC, date, datetime

import pandas as pd
import pytest

pytest.importorskip("lightgbm")
from concurre.modelo import VARIABLES, preparar
from concurre.prediccion import GRUPOS, modelo_del_mes, predecir_abiertos, resultado_a_ciegas
from concurre.tablas import Lago
from tests.test_modelo import datos


@pytest.fixture
def mundo(tmp_path):
    d = datos(n=3000)
    abiertos = d.mes_publicacion == "2025-08-01"
    d.loc[abiertos, "poca"] = float("nan")
    a = pd.DataFrame({"lote_id": d[abiertos].lote_id, "fin_presentacion": pd.Timestamp("2025-09-01", tz="UTC")})
    return Lago(tmp_path / "lago"), d, a


def test_una_prediccion_no_se_cambia_nunca(mundo):
    lago, d, a = mundo
    t, version, nuevas = predecir_abiertos(lago, d, a, hoy=date(2025, 8, 5))
    assert nuevas == len(a) == len(t) and version == "2025-08"
    antes = lago.tabla("predicciones").to_pyarrow_table(engine="datafusion").to_pandas()
    d["presupuesto"] *= 50
    _, _, nuevas = predecir_abiertos(lago, d, a, hoy=date(2025, 9, 5))
    despues = lago.tabla("predicciones").to_pyarrow_table(engine="datafusion").to_pandas()
    assert nuevas == 0 and antes.sort_values("lote_id").equals(despues.sort_values("lote_id"))


def test_el_modelo_del_mes_se_reutiliza(mundo):
    lago, d, _ = mundo
    x = preparar(d)
    a, _ = modelo_del_mes(lago, x, date(2025, 8, 1))
    b, _ = modelo_del_mes(lago, x.iloc[:0], date(2025, 8, 1))
    assert (a.predecir(x[:50]) == b.predecir(x[:50])).all()


def test_los_motivos_suman_la_prediccion(mundo):
    import numpy as np

    lago, d, _ = mundo
    x = preparar(d)[:20]
    m, _v = modelo_del_mes(lago, preparar(d), date(2025, 8, 1))
    aport, _ = m.motivos(x)
    assert np.allclose(1 / (1 + np.exp(-aport.sum(axis=1))), m.predecir(x))
    assert sorted(v for g in GRUPOS.values() for v in g) == sorted(VARIABLES)


def test_solo_cuentan_las_predicciones_anteriores_al_desenlace(mundo):
    lago, d, a = mundo
    predecir_abiertos(lago, d, a, hoy=date(2025, 8, 5))
    ahora = datetime.now(UTC)
    d.loc[d.poca.isna(), "conocido"] = pd.Timestamp(ahora) + pd.Timedelta(days=30)
    d.loc[d.poca.isna(), "poca"] = 1.0
    d.loc[d.lote_id == a.lote_id.iloc[0], "poca"] = 0.0
    r = resultado_a_ciegas(lago, d, minimo=10)
    assert r["resueltas"] == r["predicciones"] == len(a) and "modelo" in r
    d["conocido"] = pd.Timestamp("2025-08-01", tz="UTC")
    assert resultado_a_ciegas(lago, d, minimo=10)["resueltas"] == 0
