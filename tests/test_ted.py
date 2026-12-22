from datetime import date

from concurre.tablas import Lago
from concurre.ted import bajar_mes, cargar, filas, numero_lote

AVISO = {
    "publication-number": "831916-2026",
    "publication-date": "2026-12-01+01:00",
    "procedure-identifier": "1CAE6AC5-9ad6",
    "BT-13713-LotResult": ["LOT-0001", "LOT-0002"],
    "BT-759-LotResult": ["4", "5", "0", "1"],
    "BT-760-LotResult": ["t-sme", "tenders", "t-sme", "tenders"],
}


def test_una_fila_por_lote_con_su_recuento():
    a, b = filas(AVISO, "2026-12")
    assert (a["lote"], a["ofertas"], b["lote"], b["ofertas"]) == ("1", 5, "2", 1)
    assert a["fecha"] == date(2026, 12, 1) and a["uuid_ted"] == "1cae6ac5-9ad6"


def test_si_no_se_sabe_de_que_lote_es_cada_recuento_no_se_usa():
    assert filas(AVISO | {"BT-13713-LotResult": ["LOT-0001"]}, "2026-12") == []
    assert filas(AVISO | {"BT-759-LotResult": ["4"]}, "2026-12") == []


def test_numero_de_lote():
    assert [numero_lote(x) for x in ("LOT-0000", "LOT-0012", "GLO-0001")] == ["unico", "12", "GLO-0001"]


def test_pagina_hasta_el_final():
    pedidos = []

    def pedir(cuerpo):
        pedidos.append(cuerpo)
        return {"notices": [AVISO] * (250 if cuerpo["page"] == 1 else 3)}

    fs, avisos = bajar_mes("2026-12", pedir)
    assert avisos == 253 and len(fs) == 506 and len(pedidos) == 2
    assert "publication-date>=20261201 AND publication-date<20270101" in pedidos[0]["query"]


def test_repetir_un_mes_lo_sustituye(tmp_path):
    lago = Lago(tmp_path)
    cargar(lago, ["2026-11", "2026-12"], bajar=lambda m: (filas(AVISO, m), 1))
    cargar(lago, ["2026-12"], bajar=lambda m: (filas(AVISO, m)[:1], 1))
    t = lago.tabla("ted").to_pyarrow_table(engine="datafusion")
    assert sorted(t["mes"].to_pylist()) == ["2026-11", "2026-11", "2026-12"]
