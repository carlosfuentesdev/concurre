"""Nada de personas físicas: aquí se decide qué identidad de un adjudicatario se puede guardar.

El XML de origen trae NIF y nombres de autónomos sin enmascarar. Solo se conserva la identidad
cuando el NIF es de una persona jurídica y su dígito de control es correcto; en la duda, no se guarda.
"""

from __future__ import annotations

import re

_JURIDICA = re.compile(r"^[ABCDEFGHJNPQRSUVW]\d{7}[0-9A-J]$")
_FISICA = re.compile(r"^(\d{8}[A-Z]|[KLMXYZ]\d{7}[A-Z])$")
_LETRAS = "JABCDEFGHI"
_SOLO_LETRA = set("NPQRSW")
_SOLO_CIFRA = set("ABEH")

CORREO = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
# Forma de un DNI o NIE, admitiendo separadores: «12.345.678-Z», «X1234567L».
_FORMA_DOCUMENTO = re.compile(r"(?<!\w)(?:\d{2}\.?\d{3}\.?\d{3}|[XYZ][\s-]?\d{7})[\s-]?[A-HJ-NP-TV-Z](?!\w)")
_LETRA_DNI = "TRWAGMYFPDXBNJZSQVHLCKE"
# Nueve cifras que empiezan por 6-9. «600.000.000» es un importe, no un teléfono.
TELEFONO = re.compile(
    r"(?<![\w.,/-])(?:\+34[\s.]?)?[6789]\d{2}(?![\s.]?000)[\s.]?\d{3}(?![\s.]?000)[\s.]?\d{3}(?![\w.,/-]\d|\d)"
)

# --- Nombres de personas en los títulos. Muchos contratos de obra citan a quien redactó el proyecto.
_M = "A-ZÁÉÍÓÚÀÈÌÒÙÏÜÇÑ"
_COMUN = (
    r"(?!(?:T[eéè]cnic|Industrial|Municipal|Superior|Agr[oóò]n|Forestal|Camin|Canal|Puerto|Ports|Obra|Direcci|Coordinaci"
    r"|Ingenier|Enginyer|Arquitect|Servici|Servei|Proyecto|Projecte|Civil|Colegi|Universi|Comuni|Inform[aá]tic|Pol[ií]gon|Benito|BENITO|Col|El|La|Los|Las|Els|Les)\w*\b)"
)
_PALABRA = rf"{_COMUN}[{_M}][\w·'’-]+"
_NOMBRE = rf"{_PALABRA}(?:\s+(?:(?:de|del|de la|de los|i|y)\s+)?(?:[{_M}]ª?\.\s*)?{_PALABRA}){{1,5}}"
_AUTORIA = re.compile(
    r"[\s,;:(«\"“”»']*\b(?:(?:redactad|signad|suscrit|subscrit|firmad|elaborad|confeccionad)[oa]s?"
    r"|(?:redactat|signat|elaborat|subscrit|suscrit)s?|(?:redactad|signad|elaborad|subscrit)es"
    r"|autor(?:a|es)?\s+(?:es|son|és)\b)"
    r"(?:(?<=es)|(?<=son)|(?<=és)|[^.;]{0,60}?\b(?:por|per(?!\s+a\b)|pel|pels|polo|pola)\b).*$",
    re.IGNORECASE | re.DOTALL,
)
_TRATAMIENTO = re.compile(
    rf"(?<!Ntra\.\s)(?<!Ntra\.)(?<!Nta\.\s)(?<!Nª\s)(?<!C\.\s)(?<!\w)(?:(?:D\.\s?ª|Dª\.?|D\.|Dña\.|Srs?\.|Sra\.|Sres\.)\s*|(?:Dña|Don|DON|Doña|DOÑA)\s+){_NOMBRE}"
)
_PROFESION = (
    r"(?i:arquitect[eoa]s?|enginyer[ae]?s?|ingenier[oa]s?|aparellador[ae]?s?|aparejador[ae]?s?"
    r"|tècnic[as]? municipal|técnic[oa] municipal)"
)
_CARGO = r"(?:T[eéè]cnic|Industrial|Municipal|Superior|Agr[oóò]n|Forestal|Camin|Canal|Puerto|Ports)\w*"
_OFICIO = re.compile(rf"(\b{_PROFESION}(?:[\s,(]+(?:[a-zà-ü][\w·'’]*|{_CARGO})){{0,6}}[\s,:]+){_NOMBRE}")


def limpiar_titulo(texto: str | None) -> str | None:
    """Título sin la coletilla de quién firma el proyecto ni nombres tras un tratamiento o una profesión."""
    t = limpiar_texto(texto)
    if t is None:
        return None
    corto = _AUTORIA.sub("", t)
    t = corto if len(corto) >= 15 else t
    return _OFICIO.sub(r"\1[nombre]", _TRATAMIENTO.sub("[nombre]", t)).strip() or None


def _es_documento(texto: str) -> bool:
    """La letra de control distingue un DNI de un número de expediente con la misma forma."""
    v = re.sub(r"[^0-9A-Z]", "", texto)
    if v.startswith("000"):  # contadores rellenos con ceros, no documentos
        return False
    return _LETRA_DNI[int(v[:-1].translate(str.maketrans("XYZ", "012"))) % 23] == v[-1]


def _tapar_documento(m: re.Match) -> str:
    return "[documento]" if _es_documento(m[0]) else m[0]


def limpiar_nif(valor: str | None) -> str | None:
    if not valor:
        return None
    v = re.sub(r"[^0-9A-Za-z*]", "", valor).upper()
    if v.startswith("ES") and len(v) == 11:
        v = v[2:]
    return v or None


def _control_correcto(nif: str) -> bool:
    cifras = [int(c) for c in nif[1:8]]
    pares = sum(cifras[1::2])
    impares = sum(sum(divmod(2 * c, 10)) for c in cifras[0::2])
    d = (10 - (pares + impares) % 10) % 10
    if nif[0] in _SOLO_LETRA:
        return nif[8] == _LETRAS[d]
    if nif[0] in _SOLO_CIFRA:
        return nif[8] == str(d)
    return nif[8] in (str(d), _LETRAS[d])


def clase_nif(valor: str | None) -> str:
    """juridica | fisica | sin_identificar"""
    v = limpiar_nif(valor)
    if v is None:
        return "sin_identificar"
    if _JURIDICA.match(v) and _control_correcto(v):
        return "juridica"
    if _FISICA.match(v) or "*" in v:
        return "fisica"
    return "sin_identificar"


def identidad(nif: str | None, nombre: str | None) -> tuple[str, str | None, str | None]:
    """(clase, nif, nombre) que se puede guardar."""
    clase = clase_nif(nif)
    # Sociedades civiles (J) y comunidades de bienes (E) suelen llamarse como sus socios.
    if clase == "juridica" and limpiar_nif(nif)[0] not in "EJ":
        return clase, limpiar_nif(nif), limpiar_texto(nombre)
    return clase, None, None


def limpiar_texto(texto: str | None) -> str | None:
    """Espacios normalizados y sin correos, documentos de identidad ni teléfonos."""
    if not texto:
        return None
    t = CORREO.sub("[correo]", texto)
    t = _FORMA_DOCUMENTO.sub(_tapar_documento, t)
    t = TELEFONO.sub("[teléfono]", t)
    return re.sub(r"\s+", " ", t).strip() or None


def restos_personales(texto: str | None) -> list[str]:
    """Qué patrones personales quedan en un texto. La puerta de publicación exige que ninguno."""
    if not texto:
        return []
    hay = {
        "correo": CORREO.search(texto),
        "documento": any(_es_documento(m[0]) for m in _FORMA_DOCUMENTO.finditer(texto)),
        "telefono": TELEFONO.search(texto),
    }
    return [k for k, v in hay.items() if v]
