import pytest

from concurre.privacidad import clase_nif, identidad, limpiar_texto, restos_personales


@pytest.mark.parametrize(
    ("nif", "clase"),
    [
        ("A46063814", "juridica"),
        ("b-91935098", "juridica"),
        ("ESA46063814", "juridica"),
        ("P0304700H", "juridica"),
        ("A46063815", "sin_identificar"),  # dígito de control incorrecto
        ("12345678Z", "fisica"),
        ("X1234567L", "fisica"),
        ("***4567**", "fisica"),
        ("DE123456789", "sin_identificar"),
        ("", "sin_identificar"),
        (None, "sin_identificar"),
    ],
)
def test_clase_de_nif(nif, clase):
    assert clase_nif(nif) == clase


def test_solo_se_guarda_la_identidad_de_personas_juridicas():
    assert identidad("A46063814", "TRANSTEL,S.A.") == ("juridica", "A46063814", "TRANSTEL,S.A.")
    assert identidad("12345678Z", "Persona De Prueba") == ("fisica", None, None)
    assert identidad("DE123456789", "Hans Beispiel") == ("sin_identificar", None, None)


@pytest.mark.parametrize(
    ("texto", "limpio"),
    [
        ("Curso de D. X, 12345678Z", "Curso de D. X, [documento]"),
        ("Curso, DNI 12.345.678-Z.", "Curso, DNI [documento]."),
        ("Escribir a ana.prueba@ejemplo.es", "Escribir a [correo]"),
        ("Avisos en 612 345 678", "Avisos en [teléfono]"),
        ("Avisos en el +34 912345678", "Avisos en el [teléfono]"),
        ("  Obra \n de   calle ", "Obra de calle"),
    ],
)
def test_se_tapan_los_datos_personales_en_textos(texto, limpio):
    assert limpiar_texto(texto) == limpio
    assert restos_personales(limpio) == []


@pytest.mark.parametrize(
    "texto",
    [
        "2026/ETSAE0065/00003211E",  # expediente con forma de DNI
        "12345678A",  # letra de control incorrecta
        "Expediente 700123456/2026",
        "Presupuesto de 612345678,20 euros",
        "Lote 600.000.000",
    ],
)
def test_los_numeros_de_expediente_e_importes_no_se_tapan(texto):
    assert limpiar_texto(texto) == texto
