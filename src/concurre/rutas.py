"""Dónde trabaja cada ejecución."""

import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def carpeta_lago() -> Path:
    return Path(os.environ.get("CONCURRE_LAGO", RAIZ / "lago")).resolve()


def carpeta_salida() -> Path:
    return Path(os.environ.get("CONCURRE_SALIDA", RAIZ / "salida")).resolve()
