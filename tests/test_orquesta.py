"""Qué fallos de descarga puede dejar pasar la pasada diaria."""

from datetime import UTC, datetime
from urllib.error import HTTPError

import pytest

pytest.importorskip("dagster_dbt")
from concurre import orquesta
from concurre.carga import ContratoRoto
from concurre.fuentes import DescargaIncompleta

HOY = f"{datetime.now(UTC):%Y-%m}"


def cargar(monkeypatch, ex, mes=HOY, tolerar=True):
    def cargar_mes(*a, **k):
        raise ex

    monkeypatch.setattr(orquesta, "cargar_mes", cargar_mes)
    return orquesta.cargar_o_avisar(None, "agregadas", mes, None, False, tolerar=tolerar)


def http(codigo):
    return HTTPError("u", codigo, "no", None, None)


def test_si_hacienda_no_contesta_se_avisa_y_se_sigue(monkeypatch, capsys):
    r = cargar(monkeypatch, DescargaIncompleta("5 intentos fallidos"))
    assert r.sin_conexion and r.omitido and r.nuevas == 0
    assert "::warning::agregadas" in capsys.readouterr().out


def test_el_fichero_del_mes_puede_faltar_el_dia_uno(monkeypatch):
    assert cargar(monkeypatch, http(404)).sin_conexion


@pytest.mark.parametrize(
    ("ex", "mes", "tolerar"),
    [
        (DescargaIncompleta("corte"), HOY, False),  # la carga a mano sí falla
        (http(404), "2022-01", True),
        (http(403), HOY, True),
        (ContratoRoto("ha cambiado el formato"), HOY, True),
    ],
)
def test_lo_que_no_se_arregla_solo_falla(monkeypatch, ex, mes, tolerar):
    with pytest.raises(type(ex)):
        cargar(monkeypatch, ex, mes, tolerar)
