import pytest
from deltalake import DeltaTable

from concurre.carga import cargar_mes
from concurre.historico import CLAVES, comparar, comprobar_completo, consolidar_duckdb, consolidar_spark, extraer
from concurre.tablas import ESQUEMAS, Lago
from tests.test_carga import _partir, contenido


@pytest.fixture
def extraido(tmp_path, zip_mes, atom):
    """Dos meses que se solapan y otra fuente, como en el histórico real."""
    a, b = _partir(atom("perfiles"))
    extraer("perfiles", "2026-11", tmp_path / "x", local=zip_mes(contenido=a, nombre="a.zip"))
    extraer("perfiles", "2026-12", tmp_path / "x", local=zip_mes(contenido=b, nombre="b.zip"))
    extraer("agregadas", "2026-12", tmp_path / "x", local=zip_mes("agregadas", nombre="c.zip"))
    return tmp_path / "x"


def test_consolidar_da_lo_mismo_que_cargar_mes_a_mes(tmp_path, extraido, zip_mes):
    consolidar_duckdb(extraido, tmp_path / "duck")
    diario = Lago(tmp_path / "diario")
    cargar_mes(diario, "perfiles", "2026-12", tmp_path, local=zip_mes())
    cargar_mes(diario, "agregadas", "2026-12", tmp_path, local=zip_mes("agregadas", nombre="z.zip"))
    assert contenido(Lago(tmp_path / "duck")) == contenido(diario)


def test_sobre_el_historico_se_puede_seguir_cargando(tmp_path, extraido, zip_mes):
    consolidar_duckdb(extraido, tmp_path / "lago")
    r = cargar_mes(Lago(tmp_path / "lago"), "perfiles", "2026-12", tmp_path, local=zip_mes())
    assert r.nuevas == 0


def test_spark_y_duckdb_dejan_las_mismas_tablas(tmp_path, extraido, zip_mes):
    pytest.importorskip("pyspark")
    consolidar_spark(extraido, tmp_path / "spark")
    consolidar_duckdb(extraido, tmp_path / "duck")
    c = comparar(tmp_path / "spark", tmp_path / "duck")
    assert c["versiones"] == {"spark": 24, "duckdb": 24, "filas_distintas": 0}
    assert all(x["filas_distintas"] == 0 for x in c.values())
    # Y delta-rs puede seguir escribiendo sobre lo que ha dejado Spark.
    r = cargar_mes(Lago(tmp_path / "spark"), "perfiles", "2026-12", tmp_path, local=zip_mes(), forzar=True)
    assert r.nuevas == 0


def test_no_consolida_si_falta_un_mes(extraido):
    with pytest.raises(RuntimeError, match="agregadas 2026-11"):
        comprobar_completo(extraido, ["2026-11", "2026-12"])
    comprobar_completo(extraido, ["2026-12"])


def test_comparar_cuenta_lo_que_no_coincide(tmp_path, extraido):
    a, b = tmp_path / "a", tmp_path / "b"
    consolidar_duckdb(extraido, a)
    consolidar_duckdb(extraido, b)
    assert all(x["filas_distintas"] == 0 for x in comparar(a, b).values())
    t = DeltaTable(str(b / "versiones"))
    clave = t.to_pyarrow_table(columns=["id", "huella"]).slice(0, 2).to_pylist()
    t.delete(f"id = '{clave[0]['id']}' and huella = '{clave[0]['huella']}'")
    t.update({"titulo": "'otro'"}, predicate=f"id = '{clave[1]['id']}' and huella = '{clave[1]['huella']}'")
    # Una fila que solo está en `a` y otra cambiada, que cuenta en las dos.
    assert comparar(a, b)["versiones"]["filas_distintas"] == 3


def test_toda_tabla_tiene_clave():
    assert set(CLAVES) == set(ESQUEMAS)
