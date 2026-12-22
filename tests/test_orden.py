"""Las órdenes de la carga histórica, tal como las llama GitHub Actions."""

import json
import sys

import pytest

from concurre.__main__ import main


@pytest.fixture
def sin_dagster(monkeypatch):
    # El trabajo que consolida solo instala lo suyo.
    for m in [m for m in sys.modules if m.split(".")[0] in ("dagster", "dagster_dbt") or m == "concurre.orquesta"]:
        monkeypatch.delitem(sys.modules, m)
    monkeypatch.delattr("concurre.orquesta", raising=False)
    monkeypatch.setitem(sys.modules, "dagster", None)


def test_consolidar_y_comparar(sin_dagster, tmp_path, monkeypatch, zip_mes):
    from concurre.historico import extraer

    monkeypatch.setenv("CONCURRE_LAGO", str(tmp_path / "lago"))
    monkeypatch.setenv("CONCURRE_SALIDA", str(tmp_path / "salida"))
    for f in ("perfiles", "agregadas"):
        extraer(f, "2026-12", tmp_path / "x", local=zip_mes(f, nombre=f"{f}.zip"))
    orden = ["consolidar", str(tmp_path / "x"), "2026-12", "2026-12", "--motor", "duckdb"]
    main(orden)
    main([*orden, "--salida", str(tmp_path / "otra")])
    main(["comparar", str(tmp_path / "lago"), str(tmp_path / "otra")])
    r = json.loads((tmp_path / "salida" / "historico-comparacion.json").read_text(encoding="utf-8"))
    assert r["versiones"]["filas_distintas"] == 0 and r["versiones"]["spark"] > 0
