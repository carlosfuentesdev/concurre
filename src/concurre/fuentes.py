"""Catálogo de fuentes y descarga.

El servidor de Hacienda ignora `Range` (no se puede reanudar), corta conexiones de vez en cuando y va a
unos 150-200 KB/s por conexión. Por eso: reintentos desde cero, comprobación del zip entero antes de
aceptarlo y huella SHA-256 para no procesar dos veces lo mismo.
"""

from __future__ import annotations

import hashlib
import re
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path

BASE = "https://contrataciondelsectorpublico.gob.es/sindicacion"
AGENTE = "concurre (proyecto personal con datos abiertos)"


@dataclass(frozen=True)
class Fuente:
    clave: str
    nombre: str
    carpeta: str
    prefijo: str

    def url_mes(self, mes: str) -> str:
        return f"{BASE}/{self.carpeta}/{self.prefijo}_{validar_mes(mes).replace('-', '')}.zip"

    def url_anio(self, anio: int) -> str:
        return f"{BASE}/{self.carpeta}/{self.prefijo}_{anio}.zip"

    def url_feed(self) -> str:
        return f"{BASE}/{self.carpeta}/{self.prefijo}.atom"


FUENTES = {
    f.clave: f
    for f in (
        Fuente(
            "perfiles",
            "Perfiles del contratante alojados en la Plataforma",
            "sindicacion_643",
            "licitacionesPerfilesContratanteCompleto3",
        ),
        Fuente(
            "agregadas",
            "Plataformas autonómicas agregadas",
            "sindicacion_1044",
            "PlataformasAgregadasSinMenores",
        ),
    )
}


def validar_mes(mes: str) -> str:
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", mes):
        raise ValueError(f"mes no válido: {mes!r} (se espera AAAA-MM)")
    return mes


def meses(desde: str, hasta: str) -> list[str]:
    a, m = map(int, validar_mes(desde).split("-"))
    out = []
    while (actual := f"{a}-{m:02d}") <= validar_mes(hasta):
        out.append(actual)
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    return out


def mes_anterior(d: date) -> str:
    return f"{d.year - 1}-12" if d.month == 1 else f"{d.year}-{d.month - 1:02d}"


@dataclass(frozen=True)
class Descarga:
    ruta: Path
    bytes: int
    segundos: float
    huella: str


class DescargaIncompleta(OSError):
    pass


def huella_fichero(ruta: Path) -> str:
    with ruta.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def comprobar_zip(ruta: Path) -> None:
    """Un zip cortado no tiene directorio central; uno dañado falla en los CRC."""
    try:
        with zipfile.ZipFile(ruta) as z:
            malo = z.testzip()
            nombres = z.namelist()
    except zipfile.BadZipFile as ex:
        raise DescargaIncompleta(f"{ruta.name}: zip cortado o dañado") from ex
    if malo:
        raise DescargaIncompleta(f"{ruta.name}: CRC incorrecto en {malo}")
    if not any(n.endswith(".atom") for n in nombres):
        raise DescargaIncompleta(f"{ruta.name}: no contiene ficheros Atom")


def descargar(
    url: str,
    destino: Path,
    *,
    intentos: int = 5,
    espera: float = 20,
    max_segundos: float = 3600,
    abrir=urllib.request.urlopen,
    dormir=time.sleep,
) -> Descarga:
    """Descarga y valida. Solo existe `destino` si el fichero está completo."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(destino.suffix + ".parcial")
    ultimo: Exception | None = None
    for intento in range(1, intentos + 1):
        t0 = time.monotonic()
        try:
            peticion = urllib.request.Request(url, headers={"User-Agent": AGENTE})
            with abrir(peticion, timeout=60) as r, parcial.open("wb") as f:
                while bloque := r.read(1 << 18):
                    f.write(bloque)
                    if time.monotonic() - t0 > max_segundos:
                        raise DescargaIncompleta(f"{url}: más de {max_segundos:.0f} s")
            if destino.suffix == ".zip":
                comprobar_zip(parcial)
            parcial.replace(destino)
            return Descarga(destino, destino.stat().st_size, time.monotonic() - t0, huella_fichero(destino))
        except urllib.error.HTTPError as ex:
            if ex.code in (400, 401, 403, 404, 410):
                raise  # repetir no lo arregla
            ultimo = ex
        except (OSError, TimeoutError) as ex:
            ultimo = ex
        print(f"intento {intento}/{intentos} fallido: {ultimo}", flush=True)
        if intento < intentos:
            dormir(espera * intento)
    parcial.unlink(missing_ok=True)
    raise DescargaIncompleta(f"{url}: {intentos} intentos fallidos") from ultimo
