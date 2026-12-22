"""Contraste externo: los anuncios de adjudicación españoles del diario oficial europeo (TED).

La Plataforma incluye en parte de los expedientes el identificador de procedimiento de TED, así que el
cruce es exacto, sin comparar nombres. Solo existe desde los formularios eForms (finales de 2023).
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from datetime import date

import pyarrow as pa
from deltalake import DeltaTable, write_deltalake

from .fuentes import AGENTE, validar_mes
from .tablas import _ZSTD, Lago

API = "https://api.ted.europa.eu/v3/notices/search"
PRIMER_MES = "2024-01"
CAMPOS = [
    "publication-number", "publication-date", "procedure-identifier",
    "BT-13713-LotResult", "BT-759-LotResult", "BT-760-LotResult",
]  # fmt: skip
ESQUEMA = pa.schema(
    [
        ("publicacion", pa.string()), ("fecha", pa.date32()), ("uuid_ted", pa.string()),
        ("lote", pa.string()), ("ofertas", pa.int64()), ("mes", pa.string()),
    ]
)  # fmt: skip


def _pedir(cuerpo: dict, intentos: int = 5) -> dict:
    datos = json.dumps(cuerpo).encode()
    for i in range(intentos):
        try:
            p = urllib.request.Request(API, datos, {"Content-Type": "application/json", "User-Agent": AGENTE})
            with urllib.request.urlopen(p, timeout=90) as r:
                return json.load(r)
        except urllib.error.HTTPError as ex:
            if ex.code not in (429, 500, 502, 503, 504) or i == intentos - 1:
                raise
        except (OSError, TimeoutError):
            if i == intentos - 1:
                raise
        time.sleep(10 * (i + 1))
    raise AssertionError


def _lista(v) -> list[str]:
    return [] if v is None else v if isinstance(v, list) else [v]


def filas(aviso: dict, mes: str) -> list[dict]:
    """Una fila por lote. Si no se sabe a qué lote va cada recuento, el aviso no se usa."""
    lotes = _lista(aviso.get("BT-13713-LotResult"))
    valores, codigos = _lista(aviso.get("BT-759-LotResult")), _lista(aviso.get("BT-760-LotResult"))
    if not lotes or len(valores) != len(codigos):
        return []
    ofertas = [int(v) for v, c in zip(valores, codigos, strict=True) if c == "tenders"]
    if len(ofertas) != len(lotes):
        return []
    return [
        {
            "publicacion": aviso["publication-number"],
            "fecha": date.fromisoformat(aviso["publication-date"][:10]),
            "uuid_ted": aviso["procedure-identifier"].lower(),
            "lote": numero_lote(lote),
            "ofertas": n,
            "mes": mes,
        }
        for lote, n in zip(lotes, ofertas, strict=True)
    ]


def numero_lote(lote: str) -> str:
    """«LOT-0003» es el lote 3; «LOT-0000» es un contrato sin lotes."""
    m = re.fullmatch(r"LOT-0*(\d+)", lote)
    return lote if m is None else "unico" if m[1] == "0" else m[1]


def bajar_mes(mes: str, pedir=_pedir) -> tuple[list[dict], int]:
    a, m = map(int, validar_mes(mes).split("-"))
    fin = f"{a + (m == 12)}{m % 12 + 1:02d}01"
    consulta = (
        f"buyer-country=ESP AND notice-type=can-standard AND publication-date>={a}{m:02d}01 AND publication-date<{fin}"
    )
    out, avisos, pagina = [], 0, 1
    while True:
        r = pedir({"query": consulta, "fields": CAMPOS, "limit": 250, "page": pagina})
        for x in r["notices"]:
            avisos += 1
            if x.get("procedure-identifier"):
                out += filas(x, mes)
        if len(r["notices"]) < 250:
            return out, avisos
        pagina += 1


def cargar(lago: Lago, meses: list[str], bajar=bajar_mes) -> dict[str, dict[str, int]]:
    """Cada mes se sustituye entero: TED corrige y retira anuncios."""
    ruta, resumen = lago.ruta("ted"), {}
    for mes in meses:
        fs, avisos = bajar(mes)
        t = pa.Table.from_pylist(fs, schema=ESQUEMA)
        if not lago.existe("ted"):
            DeltaTable.create(ruta, schema=ESQUEMA, partition_by=["mes"])
        if t.num_rows:
            write_deltalake(ruta, t, mode="overwrite", predicate=f"mes = '{validar_mes(mes)}'", writer_properties=_ZSTD)
        resumen[mes] = {"avisos": avisos, "lotes": len(fs)}
        print("TED", mes, resumen[mes], flush=True)
    return resumen
