"""De un fichero mensual al lago: descargar, leer, filtrar, validar y guardar."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from .codice import Lectura, leer_zip
from .fuentes import FUENTES, comprobar_zip, descargar, huella_fichero
from .privacidad import restos_personales
from .tablas import Lago, a_tablas

# Por encima de esta proporción no es un registro suelto: ha cambiado el formato y hay que mirarlo.
MAX_CUARENTENA = 0.02
_TEXTOS = {
    "versiones": ("titulo", "organo_nombre", "organo_jerarquia", "lugar", "expediente"),
    "lotes": ("nombre",),
    "resultados": ("adjudicatario_nombre",),
}


class ContratoRoto(RuntimeError):
    pass


@dataclass
class Resumen:
    fuente: str
    mes: str
    omitido: bool = False
    sin_conexion: bool = False
    bytes: int = 0
    entradas: int = 0
    nuevas: int = 0
    lotes: int = 0
    resultados: int = 0
    borrados: int = 0
    cuarentena: int = 0
    segundos_descarga: float = 0.0
    segundos_proceso: float = 0.0
    ultimo_dato: datetime | None = None

    def dict(self) -> dict:
        return asdict(self)


def comprobar_privacidad(lectura: Lectura) -> None:
    """Segunda barrera: si el filtro dejó pasar algo, no se guarda nada."""
    for tabla, campos in _TEXTOS.items():
        for fila in getattr(lectura, tabla):
            for c in campos:
                if restos := restos_personales(fila.get(c)):
                    raise ContratoRoto(f"dato personal ({', '.join(restos)}) en {tabla}.{c}")
    for fila in lectura.resultados:
        if fila["adjudicatario_clase"] != "juridica" and (fila["adjudicatario_nif"] or fila["adjudicatario_nombre"]):
            raise ContratoRoto("identidad de una persona física en resultados")


def leer_fichero(zip_: Path, fuente: str) -> Lectura:
    total = Lectura()
    for _, parte in leer_zip(zip_, fuente):
        for campo, filas in parte.__dict__.items():
            getattr(total, campo).extend(filas)
    entradas = len(total.versiones) + len(total.cuarentena)
    if not entradas:
        raise ContratoRoto(f"{zip_.name}: no contiene ninguna entrada")
    if len(total.cuarentena) / entradas > MAX_CUARENTENA:
        raise ContratoRoto(
            f"{zip_.name}: {len(total.cuarentena)} de {entradas} entradas incumplen el contrato; "
            f"por ejemplo, {total.cuarentena[0]['motivo']}"
        )
    comprobar_privacidad(total)
    return total


def cargar_mes(
    lago: Lago, fuente: str, mes: str, carpeta: Path, *, local: Path | None = None, forzar: bool = False
) -> Resumen:
    f = FUENTES[fuente]
    r = Resumen(fuente, mes)
    if local is not None:
        comprobar_zip(local)
        ruta, huella = local, huella_fichero(local)
    else:
        d = descargar(f.url_mes(mes), carpeta / f"{fuente}_{mes}.zip")
        ruta, huella, r.segundos_descarga = d.ruta, d.huella, round(d.segundos, 1)
    r.bytes = ruta.stat().st_size
    if lago.ya_cargado(huella) and not forzar:
        r.omitido = True
        return r
    t0 = time.monotonic()
    lectura = leer_fichero(ruta, fuente)
    r.entradas = len(lectura.versiones) + len(lectura.cuarentena)
    r.lotes, r.resultados = len(lectura.lotes), len(lectura.resultados)
    r.borrados, r.cuarentena = len(lectura.borrados), len(lectura.cuarentena)
    r.ultimo_dato = max((v["actualizado"] for v in lectura.versiones), default=None)
    r.nuevas = lago.cargar(a_tablas(lectura, ruta.name))
    r.segundos_proceso = round(time.monotonic() - t0, 1)
    lago.anotar(
        {
            "fichero": ruta.name, "huella": huella, "fuente": fuente, "mes": mes, "bytes": r.bytes,
            "cargado": datetime.now(UTC), "entradas": r.entradas, "nuevas": r.nuevas,
            "borrados": r.borrados, "cuarentena": r.cuarentena, "ultimo_dato": r.ultimo_dato,
            "segundos_descarga": r.segundos_descarga, "segundos_proceso": r.segundos_proceso,
        }
    )  # fmt: skip
    return r
