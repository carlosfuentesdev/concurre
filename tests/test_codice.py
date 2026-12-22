from datetime import UTC, date, datetime

import pytest
from lxml import etree

from concurre.codice import Lectura, leer_atom, leer_zip


def test_lee_las_dos_fuentes(atom):
    p, a = leer_atom(atom("perfiles"), "perfiles", "p"), leer_atom(atom("agregadas"), "agregadas", "a")
    assert p.filas() == {"versiones": 14, "lotes": 18, "resultados": 17, "borrados": 1, "cuarentena": 0}
    assert a.filas() == {"versiones": 10, "lotes": 10, "resultados": 8, "borrados": 2, "cuarentena": 0}
    assert {v["estado"] for v in p.versiones} == {"PRE", "PUB", "EV", "ADJ", "RES"}


def _entrada(estado="PUB", cuerpo="", actualizado="2026-12-01T10:00:00+01:00", ident="https://x/licit/42"):
    return f"""<feed xmlns="http://www.w3.org/2005/Atom" xmlns:c="urn:c">
      <entry><id>{ident}</id><link href="https://x/42"/><updated>{actualizado}</updated>
      <c:ContractFolderStatus><c:ContractFolderID>E-1</c:ContractFolderID>
      <c:ContractFolderStatusCode>{estado}</c:ContractFolderStatusCode>
      <c:LocatedContractingParty><c:Party><c:PartyName><c:Name>Ayuntamiento</c:Name></c:PartyName></c:Party>
      </c:LocatedContractingParty>{cuerpo or "<c:ProcurementProject><c:Name>Obra</c:Name></c:ProcurementProject>"}
      </c:ContractFolderStatus></entry></feed>""".encode()


def test_los_instantes_se_guardan_en_utc():
    v = leer_atom(_entrada(), "perfiles", "f").versiones[0]
    assert v["actualizado"] == datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    assert v["id"] == "42"


def test_el_plazo_sin_zona_es_hora_de_madrid():
    cuerpo = """<c:ProcurementProject><c:Name>Obra</c:Name></c:ProcurementProject><c:TenderingProcess>
      <c:TenderSubmissionDeadlinePeriod><c:EndDate>2026-07-01</c:EndDate><c:EndTime>14:00:00</c:EndTime>
      </c:TenderSubmissionDeadlinePeriod></c:TenderingProcess>"""
    v = leer_atom(_entrada(cuerpo=cuerpo), "perfiles", "f").versiones[0]
    assert v["fin_presentacion"] == datetime(2026, 7, 1, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("xml", "motivo"),
    [
        (_entrada(estado="NUEVO"), "estado no admitido: NUEVO"),
        (_entrada(actualizado="ayer"), "falta la fecha de actualización"),
        (_entrada(ident=""), "falta el identificador"),
        (_entrada(cuerpo="<c:Otro/>"), "falta ProcurementProject"),
        (
            _entrada(
                cuerpo="<c:ProcurementProject><c:BudgetAmount><c:TaxExclusiveAmount>mil</c:TaxExclusiveAmount>"
                "</c:BudgetAmount></c:ProcurementProject>"
            ),
            "presupuesto: importe ilegible",
        ),
        (
            _entrada(
                cuerpo="<c:ProcurementProject/><c:TenderResult><c:ReceivedTenderQuantity>-1"
                "</c:ReceivedTenderQuantity></c:TenderResult>"
            ),
            "ofertas recibidas: negativo",
        ),
    ],
)
def test_lo_que_incumple_el_contrato_va_a_cuarentena_con_su_motivo(xml, motivo):
    x = leer_atom(xml, "perfiles", "f")
    assert x.versiones == [] and [q["motivo"] for q in x.cuarentena] == [motivo]


def test_la_huella_cambia_con_el_contenido_y_no_con_la_fecha():
    a = leer_atom(_entrada(), "perfiles", "f").versiones[0]
    b = leer_atom(_entrada(actualizado="2026-12-02T10:00:00+01:00"), "perfiles", "f").versiones[0]
    c = leer_atom(_entrada(estado="EV"), "perfiles", "f").versiones[0]
    assert a["huella"] == b["huella"] != c["huella"]


def test_ninguna_identidad_de_persona_fisica(atom):
    x = leer_atom(atom("perfiles"), "perfiles", "p")
    fisicas = [r for r in x.resultados if r["adjudicatario_clase"] == "fisica"]
    assert fisicas and all(
        r["adjudicatario_nif"] is None and r["adjudicatario_nombre"] is None for r in fisicas
    )
    assert "Persona De Prueba" not in str(x) and "12345678Z" not in str(x)


def test_sin_titulo_en_los_negociados_sin_publicidad(atom):
    vs = leer_atom(atom("perfiles"), "p", "p").versiones + leer_atom(atom("agregadas"), "a", "a").versiones
    negociados = [v for v in vs if v["procedimiento"] == "3"]
    assert negociados and all(v["titulo"] is None for v in negociados)


def test_garantia_definitiva_y_fechas_de_anuncio(atom):
    vs = leer_atom(atom("perfiles"), "p", "p").versiones
    assert 5.0 in {v["garantia_definitiva_pct"] for v in vs}
    assert all(isinstance(v["publicado"], date) for v in vs if v["publicado"])


def test_un_atom_cortado_no_se_acepta(atom):
    with pytest.raises(etree.XMLSyntaxError):
        leer_atom(atom("perfiles")[:-400], "perfiles", "p")


def test_no_se_resuelven_entidades_externas(tmp_path):
    secreto = tmp_path / "secreto.txt"
    secreto.write_text("NO-DEBE-SALIR")
    xml = _entrada().replace(b">Obra<", b">&x;<")
    xml = f'<!DOCTYPE feed [<!ENTITY x SYSTEM "{secreto.as_uri()}">]>'.encode() + xml
    assert "NO-DEBE-SALIR" not in str(leer_atom(xml, "perfiles", "f"))


def test_leer_zip(zip_mes):
    [(nombre, lectura)] = list(leer_zip(zip_mes(), "perfiles"))
    assert nombre == "licitaciones.atom" and isinstance(lectura, Lectura) and len(lectura.versiones) == 14
