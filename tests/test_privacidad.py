import pytest

from concurre.privacidad import clase_nif, identidad, limpiar_texto, limpiar_titulo, restos_personales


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
    # Las comunidades de bienes y sociedades civiles suelen llamarse como sus socios.
    assert identidad("E71476626", "Persona Uno Y Persona Dos") == ("juridica", None, None)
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


@pytest.mark.parametrize(
    ("titulo", "limpio"),
    [
        (
            "Obras del camp de futbol, redactat per l’arquitecte Nom Cognom Prova. Inclou gespa",
            "Obras del camp de futbol",
        ),
        ("Mejora de la calle Mayor, según proyecto redactado por D.ª Nombre Inventado Prueba", None),
        ("Obras de la plaza, REDACTADO POR D. NOMBRE INVENTADO PRUEBA", "Obras de la plaza"),
        ("Obras en base al Proyecto del Arquitecto Nombre Inventado Prueba.", None),
        ("Reforma del local, memoria firmada en mayo de 2026 por Nombre Inventado", None),
        ("Reforma del local de D. Nombre Inventado Prueba en Soria", "Reforma del local de [nombre] en Soria"),
    ],
)
def test_los_titulos_no_nombran_a_quien_redacto_el_proyecto(titulo, limpio):
    t = limpiar_titulo(titulo)
    assert "Inventado" not in t and "INVENTADO" not in t and "Cognom" not in t
    assert limpio is None or t == limpio


@pytest.mark.parametrize(
    "titulo",
    [
        "Suministro de material para el Hospital Don Benito-Villanueva de la Serena",
        "Seguridad de la E.P.E. DONOSTIA KULTURA",
        "Suministro de productos elaborados para la Base Aérea",
        "Servicio técnico de la Escuela de Ingenieros Informáticos de la Universidad Politécnica",
        "Residencia de Mayores Ntra. Sra. Del Carmen en Ciudad Real",
        "Actuaciones realizadas por las Concejalías del Ayuntamiento",
        "Servei d'arquitectura elaborat per a l'Ajuntament",
    ],
)
def test_los_titulos_normales_no_cambian(titulo):
    assert limpiar_titulo(titulo) == titulo
