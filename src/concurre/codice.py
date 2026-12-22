"""Lector de la sindicación de la Plataforma de Contratación (Atom + CODICE).

Cada `entry` es una VERSIÓN de un expediente. De cada una salen tres tipos de fila: la versión, sus
lotes y sus resultados. Las entradas borradas (`at:deleted-entry`) se guardan aparte.
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

from lxml import etree

from .privacidad import clase_nif, identidad, limpiar_nif, limpiar_texto

MADRID = ZoneInfo("Europe/Madrid")
ESTADOS = {"PRE", "PUB", "EV", "ADJ", "RES", "ANUL"}
SIN_PUBLICIDAD = "3"  # negociado sin publicidad: el título suele nombrar a una persona


@dataclass
class Lectura:
    versiones: list[dict] = field(default_factory=list)
    lotes: list[dict] = field(default_factory=list)
    resultados: list[dict] = field(default_factory=list)
    borrados: list[dict] = field(default_factory=list)
    cuarentena: list[dict] = field(default_factory=list)

    def filas(self) -> dict[str, int]:
        return {k: len(v) for k, v in self.__dict__.items()}


class Incumple(ValueError):
    """La entrada no cumple el contrato de entrada."""


def _local(e) -> str:
    return e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""


def _t(e, ruta: str) -> str | None:
    if e is None:
        return None
    x = e.find("/".join("{*}" + p for p in ruta.split("/")))
    return x.text.strip() if x is not None and x.text and x.text.strip() else None


def _todos(e, ruta: str) -> list:
    return [] if e is None else e.findall("/".join("{*}" + p for p in ruta.split("/")))


def _importe(v: str | None, campo: str) -> float | None:
    if v is None:
        return None
    try:
        d = Decimal(v)
    except InvalidOperation as ex:
        raise Incumple(f"{campo}: importe ilegible") from ex
    if not d.is_finite():
        raise Incumple(f"{campo}: importe ilegible")
    return float(d)


def _entero(v: str | None, campo: str) -> int | None:
    if v is None:
        return None
    try:
        n = int(Decimal(v))
    except (InvalidOperation, ValueError, OverflowError) as ex:
        raise Incumple(f"{campo}: entero ilegible") from ex
    if n < 0:
        raise Incumple(f"{campo}: negativo")
    return n


def _fecha(v: str | None) -> date | None:
    """Las fechas ilegibles o fuera de rango quedan nulas: no invalidan la versión."""
    try:
        d = date.fromisoformat(v[:10]) if v else None
    except ValueError:
        return None
    return d if d and 1990 <= d.year <= 2100 else None


def _instante(v: str | None) -> datetime | None:
    try:
        d = datetime.fromisoformat(v) if v else None
    except ValueError:
        return None
    if d is None:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=MADRID)).astimezone(UTC)


def _limite(p) -> datetime | None:
    if p is None:
        return None
    f = _fecha(_t(p, "EndDate"))
    if f is None:
        return None
    hora = (_t(p, "EndTime") or "23:59:00")[:8]
    return _instante(f"{f.isoformat()}T{hora}") or _instante(f"{f.isoformat()}T23:59:00")


def _numero(uri: str | None) -> str | None:
    return uri.rstrip("/").rsplit("/", 1)[-1] if uri else None


def _logico(v: str | None) -> bool | None:
    return None if v is None else v.lower() == "true"


def _jerarquia(organo) -> list[str]:
    nombres, p = [], organo.find("{*}ParentLocatedParty") if organo is not None else None
    while p is not None:
        n = _t(p, "PartyName/Name")
        if n:
            nombres.append(n)
        p = p.find("{*}ParentLocatedParty")
    return nombres


def _cpvs(proyecto) -> list[str]:
    vistos: dict[str, None] = {}
    for c in _todos(proyecto, "RequiredCommodityClassification/ItemClassificationCode"):
        v = (c.text or "").strip()[:8]
        if v.isdigit():
            vistos[v.zfill(8)] = None
    return list(vistos)


def _avisos(s) -> tuple[date | None, date | None]:
    """Fecha del primer anuncio de licitación y del primero de adjudicación."""
    lic, adj = [], []
    for a in _todos(s, "ValidNoticeInfo"):
        tipo = _t(a, "NoticeTypeCode") or ""
        fechas = [
            _fecha((f.text or "").strip())
            for f in _todos(a, "AdditionalPublicationStatus/AdditionalPublicationDocumentReference/IssueDate")
        ]
        fechas = [f for f in fechas if f]
        if tipo == "DOC_CN":
            lic += fechas
        elif tipo == "DOC_CAN_ADJ":
            adj += fechas
    return min(lic, default=None), min(adj, default=None)


def _criterios(s) -> tuple[int, float | None]:
    """Número de criterios de adjudicación y peso total de los que mencionan el precio."""
    n, peso = 0, None
    for c in _todos(s, "TenderingTerms/AwardingTerms/AwardingCriteria"):
        n += 1
        texto = (_t(c, "Description") or "").lower()
        p = _t(c, "WeightNumeric")
        if p and any(x in texto for x in ("precio", "económic", "economic", "preu", "prezo", "oferta econ")):
            try:
                peso = (peso or 0.0) + float(p)
            except ValueError:
                continue
    return n, peso if peso is None or 0 <= peso <= 100 else None


def leer_entrada(e, fuente: str) -> tuple[dict, list[dict], list[dict]]:
    uri, act = _t(e, "id"), _instante(_t(e, "updated"))
    s = e.find("{*}ContractFolderStatus")
    if not uri:
        raise Incumple("falta el identificador")
    if act is None:
        raise Incumple("falta la fecha de actualización")
    if s is None:
        raise Incumple("falta ContractFolderStatus")
    estado = _t(s, "ContractFolderStatusCode")
    if estado not in ESTADOS:
        raise Incumple(f"estado no admitido: {estado}")
    organo, proy, proc = (
        s.find("{*}" + x) for x in ("LocatedContractingParty", "ProcurementProject", "TenderingProcess")
    )
    if proy is None:
        raise Incumple("falta ProcurementProject")
    ids = {
        (i.get("schemeName") or "").upper(): (i.text or "").strip()
        for i in _todos(organo, "Party/PartyIdentification/ID")
    }
    nombre_organo = _t(organo, "Party/PartyName/Name")
    if not nombre_organo:
        raise Incumple("falta el órgano de contratación")
    nif_organo = limpiar_nif(ids.get("NIF"))
    clave = {"fuente": fuente, "id": _numero(uri), "actualizado": act}
    cpvs, jer, lotes_xml = _cpvs(proy), _jerarquia(organo), _todos(s, "ProcurementProjectLot")
    procedimiento = _t(proc, "ProcedureCode")
    publicado, adjudicado = _avisos(s)
    n_criterios, peso_precio = _criterios(s)
    fondos = [(x.text or "").strip() for x in _todos(s, "TenderingTerms/FundingProgramCode")]
    garantias = {
        _t(g, "GuaranteeTypeCode"): _t(g, "AmountRate")
        for g in _todos(s, "TenderingTerms/RequiredFinancialGuarantee")
    }
    enlace = e.find("{*}link")
    dur = proy.find("{*}PlannedPeriod/{*}DurationMeasure")
    ted = [(_u.text or "").strip() for _u in _todos(s, "UUID") if _u.get("schemeName") == "TED"]
    version = {
        "estado": estado,
        "expediente": limpiar_texto(_t(s, "ContractFolderID")),
        "titulo": None if procedimiento == SIN_PUBLICIDAD else limpiar_texto(_t(proy, "Name")),
        "enlace": enlace.get("href") if enlace is not None else None,
        "organo_nombre": limpiar_texto(nombre_organo),
        "organo_nif": nif_organo if clase_nif(nif_organo) == "juridica" else None,
        "organo_plataforma": ids.get("ID_PLATAFORMA"),
        "organo_dir3": ids.get("DIR3"),
        "organo_tipo": _t(organo, "ContractingPartyTypeCode"),
        "organo_actividad": _t(organo, "ActivityCode"),
        "organo_jerarquia": " > ".join(reversed(jer)) or None,
        "tipo": _t(proy, "TypeCode"),
        "subtipo": _t(proy, "SubTypeCode"),
        "mixto": _logico(_t(proy, "MixContractIndicator")),
        "valor_estimado": _importe(_t(proy, "BudgetAmount/EstimatedOverallContractAmount"), "valor estimado"),
        "presupuesto": _importe(_t(proy, "BudgetAmount/TaxExclusiveAmount"), "presupuesto"),
        "presupuesto_con_iva": _importe(_t(proy, "BudgetAmount/TotalAmount"), "presupuesto con IVA"),
        "cpv": cpvs[0] if cpvs else None,
        "cpvs": cpvs,
        "nuts": _t(proy, "RealizedLocation/CountrySubentityCode"),
        "lugar": _t(proy, "RealizedLocation/CountrySubentity"),
        "duracion": _importe(dur.text.strip(), "duración") if dur is not None and dur.text else None,
        "duracion_unidad": dur.get("unitCode") if dur is not None else None,
        "prorroga": proy.find("{*}ContractExtension/{*}OptionValidityPeriod") is not None,
        "procedimiento": procedimiento,
        "urgencia": _t(proc, "UrgencyCode"),
        "sistema": _t(proc, "ContractingSystemCode"),
        "presentacion": _t(proc, "SubmissionMethodCode"),
        "sobre_umbral_ue": _logico(_t(proc, "OverThresholdIndicator")),
        "fin_presentacion": _limite(proc.find("{*}TenderSubmissionDeadlinePeriod"))
        if proc is not None
        else None,
        "fondos_ue": any(f and f != "NO-EU" for f in fondos) if fondos else None,
        "garantia_definitiva_pct": _importe(garantias.get("2"), "garantía"),
        "garantia_provisional": "1" in garantias,
        "exige_clasificacion": s.find(
            "{*}TenderingTerms/{*}TendererQualificationRequest/{*}RequiredBusinessClassificationScheme"
        )
        is not None,
        "n_criterios": n_criterios,
        "peso_precio": peso_precio,
        "publicado": publicado,
        "anuncio_adjudicacion": adjudicado,
        "uuid_ted": ted[0] if ted else None,
        "n_lotes": len(lotes_xml),
    }
    lotes = []
    for x in lotes_xml:
        p = x.find("{*}ProcurementProject")
        c = _cpvs(p)
        lotes.append(
            {
                "lote": _t(x, "ID") or "?",
                "nombre": None if procedimiento == SIN_PUBLICIDAD else limpiar_texto(_t(p, "Name")),
                "presupuesto": _importe(_t(p, "BudgetAmount/TaxExclusiveAmount"), "presupuesto del lote"),
                "cpv": c[0] if c else None,
                "nuts": _t(p, "RealizedLocation/CountrySubentityCode"),
            }
        )
    resultados = []
    for i, r in enumerate(_todos(s, "TenderResult")):
        ganadores = r.findall("{*}WinningParty") or [None]
        datos = [identidad(_t(g, "PartyIdentification/ID"), _t(g, "PartyName/Name")) for g in ganadores]
        total = r.find("{*}AwardedTenderedProject/{*}LegalMonetaryTotal")
        resultados.append(
            {
                "orden": i,
                "lote": _t(r, "AwardedTenderedProject/ProcurementProjectLotID"),
                "resultado": _t(r, "ResultCode"),
                "fecha_adjudicacion": _fecha(_t(r, "AwardDate")),
                "ofertas": _entero(_t(r, "ReceivedTenderQuantity"), "ofertas recibidas"),
                "ofertas_pyme": _entero(_t(r, "SMEsReceivedTenderQuantity"), "ofertas de pymes"),
                "adjudicatario_clase": datos[0][0] if ganadores[0] is not None else None,
                "adjudicatario_nif": datos[0][1],
                "adjudicatario_nombre": datos[0][2],
                "adjudicatario_pyme": _logico(_t(r, "SMEAwardedIndicator")),
                "importe": _importe(_t(total, "TaxExclusiveAmount"), "importe adjudicado"),
                "oferta_minima": _importe(_t(r, "LowerTenderAmount"), "oferta mínima"),
                "oferta_maxima": _importe(_t(r, "HigherTenderAmount"), "oferta máxima"),
                "fecha_contrato": _fecha(_t(r, "Contract/IssueDate")),
            }
        )
    canon = json.dumps([version, lotes, resultados], default=str, sort_keys=True, ensure_ascii=False)
    clave["huella"] = hashlib.sha256(canon.encode()).hexdigest()[:20]
    return clave | version, [clave | x for x in lotes], [clave | x for x in resultados]


def leer_atom(contenido: bytes, fuente: str, fichero: str, lectura: Lectura | None = None) -> Lectura:
    """Lee un fichero Atom. Sin entidades externas ni acceso a red."""
    out = lectura if lectura is not None else Lectura()
    contexto = etree.iterparse(
        BytesIO(contenido),
        events=("end",),
        tag=("{*}entry", "{*}deleted-entry"),
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        huge_tree=True,
    )
    for _, e in contexto:
        if _local(e) == "deleted-entry":
            cuando = _instante(e.get("when"))
            if e.get("ref") and cuando:
                out.borrados.append({"fuente": fuente, "id": _numero(e.get("ref")), "borrado": cuando})
        else:
            try:
                v, lotes, res = leer_entrada(e, fuente)
                out.versiones.append(v)
                out.lotes += lotes
                out.resultados += res
            except Incumple as ex:
                out.cuarentena.append(
                    {
                        "fuente": fuente,
                        "id": _numero(_t(e, "id")),
                        "actualizado": _instante(_t(e, "updated")),
                        "fichero": fichero,
                        "motivo": str(ex),
                    }
                )
        e.clear()
        while e.getprevious() is not None:
            del e.getparent()[0]
    return out


def leer_zip(ruta: Path, fuente: str) -> Iterator[tuple[str, Lectura]]:
    """Una lectura por fichero Atom, para no tener el mes entero en memoria."""
    with zipfile.ZipFile(ruta) as z:
        for nombre in sorted(z.namelist()):
            if nombre.endswith(".atom"):
                yield nombre, leer_atom(z.read(nombre), fuente, nombre)
