"""De los ficheros a los modelos finales, con dbt y Dagster de verdad y las muestras reales."""

import json
import os
import subprocess
import sys

import duckdb
import pytest

pytest.importorskip("dagster_dbt")
from concurre.privacidad import restos_personales


@pytest.fixture(scope="module")
def ejecucion(tmp_path_factory):
    import zipfile
    from pathlib import Path

    raiz = tmp_path_factory.mktemp("pasada")
    fix = Path(__file__).parent / "fixtures"
    env = os.environ | {
        "CONCURRE_LAGO": str(raiz / "lago"),
        "CONCURRE_SALIDA": str(raiz / "salida"),
        "CONCURRE_DUCKDB": str(raiz / "salida" / "concurre.duckdb"),
    }
    locales = []
    for f in ("perfiles", "agregadas"):
        with zipfile.ZipFile(raiz / f"{f}.zip", "w") as z:
            z.write(fix / f"{f}_mini.atom", "a.atom")
        locales += ["--local", f"{f}|2026-12={raiz / f}.zip"]

    def concurre(*a):
        r = subprocess.run([sys.executable, "-m", "concurre", *a], env=env, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout[-6000:] + r.stderr[-6000:]
        return r

    concurre("cargar", "--mes", "2026-12", *locales, "--resumen", str(raiz / "resumen.json"))
    concurre("transformar")
    return raiz, concurre, locales


@pytest.fixture(scope="module")
def bd(ejecucion):
    with duckdb.connect(str(ejecucion[0] / "salida" / "concurre.duckdb"), read_only=True) as c:
        yield c


def test_el_resumen_cuadra_con_las_tablas(ejecucion, bd):
    resumen = json.loads((ejecucion[0] / "resumen.json").read_text(encoding="utf-8"))
    assert {r["fuente"]: r["nuevas"] for r in resumen} == {"perfiles": 14, "agregadas": 10}
    assert dict(bd.sql("select fuente, versiones from salud_fuente").fetchall()) == {"perfiles": 14, "agregadas": 10}


def test_hechos_y_dimensiones(bd):
    n = lambda t: bd.sql(f"select count(*) from {t}").fetchall()[0][0]  # noqa: E731
    assert n("dim_expediente") == 24
    assert n("fct_adjudicacion") > 0 and n("dim_empresa") > 0 and n("dim_organo") > 0


def test_ningun_dato_personal_en_los_modelos(bd):
    for (t,) in bd.sql("select table_name from duckdb_tables() where schema_name = 'main'").fetchall():
        texto = str(bd.sql(f"select * from {t}").fetchall())
        assert "Persona De Prueba" not in texto and "12345678Z" not in texto, t


def test_repetir_no_carga_nada_nuevo(ejecucion):
    raiz, concurre, locales = ejecucion
    concurre("cargar", "--mes", "2026-12", *locales, "--resumen", str(raiz / "otra.json"))
    assert all(r["omitido"] for r in json.loads((raiz / "otra.json").read_text(encoding="utf-8")))


def test_los_ficheros_de_la_web(ejecucion):
    pytest.importorskip("lightgbm")
    from concurre.demo import trozo

    raiz, concurre, _ = ejecucion
    concurre("demo", "--salida", str(raiz / "web"))
    salud = json.loads((raiz / "web" / "salud.json").read_text(encoding="utf-8"))
    assert salud["pruebas"]["total"] == salud["pruebas"]["pasan"] > 40
    assert {f["fuente"] for f in salud["fuentes"]} == {"perfiles", "agregadas"}
    destacadas = json.loads((raiz / "web" / "destacadas.json").read_text(encoding="utf-8"))
    for x in destacadas:
        h = json.loads((raiz / "web" / "historias" / f"{trozo(x['id'])}.json").read_text(encoding="utf-8"))[x["id"]]
        assert len(h["versiones"]) == x["versiones"] >= 4
    with duckdb.connect(str(raiz / "web" / "concurre.duckdb"), read_only=True) as c:
        texto = (
            c.sql("select string_agg(concat_ws(' ', expediente, organo, empresa), ' ') from lotes").fetchall()[0][0]
            or ""
        )
    assert "Persona De Prueba" not in texto and restos_personales(texto) == []
    codigos = json.loads((raiz / "web" / "codigos.json").read_text(encoding="utf-8"))
    assert codigos["sectores"]["45"].startswith("Trabajos de construcción")
