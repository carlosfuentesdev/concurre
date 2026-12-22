"""Constancia de cada ejecución: cuándo, qué trajo y si fue programada o a mano."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path

MAXIMO = 400


def _fichero(raiz: Path) -> Path:
    return raiz / "ejecuciones" / "ejecuciones.jsonl"


def leer(raiz: Path) -> list[dict]:
    f = _fichero(raiz)
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x] if f.exists() else []


def anotar(raiz: Path, clase: str, resumen: Path, ahora: datetime | None = None) -> dict:
    cargas = json.loads(resumen.read_text(encoding="utf-8")) if resumen.exists() else []
    fila = {
        "momento": (ahora or datetime.now(UTC)).isoformat(timespec="seconds"),
        "clase": clase,
        "nuevas": sum(c["nuevas"] for c in cargas),
        "cuarentena": sum(c["cuarentena"] for c in cargas),
        "ejecucion": os.environ.get("GITHUB_RUN_ID"),
    }
    f = _fichero(raiz)
    f.parent.mkdir(parents=True, exist_ok=True)
    filas = [*leer(raiz), fila][-MAXIMO:]
    f.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in filas), encoding="utf-8", newline="\n")
    return fila
