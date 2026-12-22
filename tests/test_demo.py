import json
from datetime import UTC, date, datetime

import pandas as pd
import pytest

pytest.importorskip("lightgbm")
from concurre import bitacora, demo
from concurre.prediccion import meses_evaluables


def _lote(eid, lote, p, **k):
    return {
        "expediente_id": eid, "lote": lote, "p_modelo": p, "p_base": 0.4, "expediente": "E/1", "titulo": "T " * 200,
        "organo": "Órgano", "enlace": "https://x", "cpv2": "45", "nuts": "ES300", "procedimiento": "1",
        "presupuesto_expediente": 1000.0, "presupuesto": 500.0, "nombre_lote": None,
        "fin_presentacion": pd.Timestamp("2026-12-30 14:00", tz="UTC"), "n_organo": 12.0, "poca_organo": 6.0,
        "n_cpv4": float("nan"), "poca_cpv4": float("nan"), "cuota_principal": None, "empresas": None, "dias_plazo": 15,
        "motivos": {"organo": 0.9, "sector": -0.2, "plazo": -1.4, "importe": 0.1, "epoca": 3.0},
    } | k  # fmt: skip


def test_un_concurso_reune_sus_lotes_y_explica_lo_que_mas_pesa():
    t = pd.DataFrame(
        [
            _lote("a", "1", 0.2),
            _lote("a", "2", 0.6),
            _lote("b", "unico", 0.9, presupuesto_expediente=1, organo=float("nan"), nuts=None),
        ]
    )
    b, a = demo.abiertos(t, "p_modelo")
    assert (a["p"], a["n_lotes"], [x[0] for x in a["lotes"]]) == (0.4, 2, ["2", "1"])
    assert [m[0] for m in a["motivos"]] == ["plazo", "organo", "sector"]  # sin la época, que afecta a todos
    assert (
        b["organo"] is None
        and b["nuts"] is None
        and b["lotes"] == []
        and b["importe"] is None
        and len(b["titulo"]) <= 221
    )
    json.dumps([a, b], allow_nan=False)


def test_con_la_linea_base_no_se_inventan_motivos():
    e = demo.abiertos(pd.DataFrame([_lote("a", "1", 0.2)]), "p_base")[0]
    assert e["p"] == 0.4 and e["motivos"] == []


def test_solo_se_evaluan_meses_ya_madurados():
    ms = meses_evaluables(date(2026, 4, 1), date(2026, 12, 22))
    assert ms == [date(2026, 4, 1), date(2026, 5, 1)]


def test_la_bitacora_suma_y_no_crece_sin_fin(tmp_path):
    r = tmp_path / "resumen.json"
    r.write_text(json.dumps([{"nuevas": 3, "cuarentena": 0}, {"nuevas": 4, "cuarentena": 1}]))
    f = bitacora.anotar(tmp_path, "programada", r, datetime(2026, 12, 22, tzinfo=UTC))
    assert (f["nuevas"], f["cuarentena"]) == (7, 1)
    for _ in range(bitacora.MAXIMO + 5):
        bitacora.anotar(tmp_path, "manual", tmp_path / "no-hay.json")
    assert len(bitacora.leer(tmp_path)) == bitacora.MAXIMO
