from datetime import date

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("lightgbm")
from concurre.modelo import acierto_arriba, aprendibles, evaluar, intervalo, preparar


def datos(n=6000, señal=1.5, semilla=0) -> pd.DataFrame:
    """Lotes inventados en los que un presupuesto alto atrae más ofertas."""
    r = np.random.default_rng(semilla)
    mes = pd.to_datetime(r.choice(pd.date_range("2024-07-01", periods=14, freq="MS"), n))
    z = r.normal(size=n)
    poca = (r.random(n) < 1 / (1 + np.exp(señal * z))).astype(float)
    d = pd.DataFrame(
        {
            "lote_id": [f"l{i}" for i in range(n)],
            "expediente_id": [f"e{i}" for i in range(n)],
            "organo_id": r.integers(0, 80, n).astype(str),
            "origen_variables": "en_plazo",
            "mes_publicacion": mes,
            "publicado": mes,
            "conocido": (mes + pd.Timedelta(days=40)).tz_localize("UTC"),
            "presupuesto": np.exp(10 + z),
            "valor_estimado": np.exp(10 + z),
            "poca": poca,
            "peso": 1.0,
            "ofertas_acotadas": 2.0,
            "nuts": "ES300",
            "dias_plazo": 20,
        }
    )
    for c in ("n_lotes", "n_criterios", "peso_precio", "duracion_meses", "cuota_principal", "empresas"):
        d[c] = 1.0
    for k in ("todo", "cpv2", "cpv4", "organo", "organo_cpv2"):
        d[f"n_{k}"], d[f"poca_{k}"], d[f"ofertas_{k}"] = 10.0, 5.0, 20.0
    for c in ("fuente", "tipo", "procedimiento", "urgencia", "sistema", "presentacion", "cpv2"):
        d[c] = "1"
    for c in ("sobre_umbral_ue", "fondos_ue", "prorroga", "exige_clasificacion"):
        d[c] = pd.array([False] * n, dtype="boolean")
    return d


def test_con_senal_supera_a_la_linea_base_y_sin_ella_no():
    pruebas = [date(2025, 7, 1), date(2025, 8, 1)]
    con, _ = evaluar(datos(señal=1.5), pruebas, min_entrenamiento=500)
    sin, _ = evaluar(datos(señal=0.0), pruebas, min_entrenamiento=500)
    assert con["total"]["supera_linea_base"] is True and con["total"]["modelo"]["auc"] > 0.7
    assert sin["total"]["supera_linea_base"] is False


def test_solo_se_aprende_de_lo_maduro_conocido_y_visto_en_plazo():
    d = datos()
    d.loc[d.index % 5 == 0, "origen_variables"] = "ya_resuelto"
    d.loc[d.index % 5 == 1, "conocido"] = pd.Timestamp("2025-07-02", tz="UTC")
    d.loc[d.index % 5 == 2, "poca"] = np.nan
    a = aprendibles(d, pd.Timestamp("2025-07-01"))
    # Del 1 de julio, 180 días atrás son el 2 de enero: enero entra, febrero no.
    assert set(a.index % 5) == {3, 4} and a.mes_publicacion.max() == pd.Timestamp("2025-01-01")
    inf, _ = evaluar(d, [date(2025, 7, 1)], min_entrenamiento=500)
    assert inf["meses"][0]["entrenamiento"] == len(a)


def test_solo_se_evalua_con_las_variables_de_la_publicacion():
    d = datos()
    d.loc[d.index % 2 == 0, "origen_variables"] = "ya_resuelto"
    _, t = evaluar(d, [date(2025, 7, 1)], min_entrenamiento=500)
    assert set(t.origen_variables) == {"en_plazo"}


def test_la_linea_base_tira_hacia_el_sector_cuando_hay_pocos_datos():
    d = datos(n=2)
    d["n_cpv4"], d["poca_cpv4"] = 1000.0, 800.0
    d["n_organo"], d["poca_organo"] = [0.0, 1000.0], [0.0, 100.0]
    x = preparar(d)
    assert x.base[0] == pytest.approx(0.8, abs=0.02) and x.base[1] == pytest.approx(0.1, abs=0.02)


def test_un_lote_sin_historial_tiene_linea_base():
    d = datos(n=1)
    for c in [c for c in d if c.startswith(("n_", "poca_", "ofertas_")) and c != "n_lotes"]:
        d[c] = np.nan
    assert preparar(d).base.notna().all()


def test_acierto_arriba_respeta_los_pesos():
    y, p = np.array([1, 1, 0, 0]), np.array([0.9, 0.8, 0.2, 0.1])
    assert acierto_arriba(y, p, np.ones(4), 0.5) == 1.0
    assert acierto_arriba(y, p, np.array([1.0, 1, 1, 7]), 0.3) == pytest.approx(2 / 3)


def test_el_intervalo_contiene_el_cero_si_los_dos_puntuan_igual():
    d = datos(n=2000)
    d["p_modelo"] = d["p_base"] = np.random.default_rng(1).random(len(d))
    assert intervalo(d, 50) == {"acierto_10": [0.0, 0.0], "auc": [0.0, 0.0]}
