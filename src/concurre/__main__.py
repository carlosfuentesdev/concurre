"""python -m concurre <orden>. Lo mismo que ejecuta GitHub Actions."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from . import almacen
from .fuentes import FUENTES, mes_anterior, meses, validar_mes


def _pares(a) -> list[tuple[str, str]]:
    ms = [validar_mes(m) for m in a.mes] if a.mes else meses(a.desde, a.hasta) if a.desde else []
    if not ms:
        hoy = datetime.now(UTC).date()
        # Los primeros días del mes, el mes anterior todavía recibe correcciones.
        ms = [mes_anterior(hoy)] * (hoy.day <= 5) + [f"{hoy:%Y-%m}"]
    return [(f, m) for m in ms for f in (a.fuente or sorted(FUENTES))]


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="concurre")
    s = p.add_subparsers(dest="orden", required=True)
    c = s.add_parser("cargar", help="descarga y guarda meses en el bronce")
    c.add_argument("--mes", action="append")
    c.add_argument("--desde")
    c.add_argument("--hasta", default=f"{datetime.now(UTC):%Y-%m}")
    c.add_argument("--fuente", action="append", choices=sorted(FUENTES))
    c.add_argument("--local", action="append", default=[], metavar="FUENTE|MES=RUTA")
    c.add_argument("--forzar", action="store_true")
    c.add_argument("--resumen", type=Path)
    s.add_parser("transformar", help="modelos y pruebas de dbt")
    for n in ("traer", "publicar"):
        x = s.add_parser(n, help=f"{n} las tablas del almacén")
        x.add_argument("almacen")
        x.add_argument("--mensaje", default="Carga")
    s.add_parser("compactar")
    a = p.parse_args(argv)

    from . import orquesta
    from .tablas import Lago

    lago = Lago(orquesta.carpeta_lago())
    if a.orden == "cargar":
        rs = orquesta.cargar(_pares(a), locales=dict(x.split("=", 1) for x in a.local), forzar=a.forzar)
        texto = json.dumps([r.dict() for r in rs], default=str, ensure_ascii=False, indent=1)
        print(texto)
        if a.resumen:
            a.resumen.parent.mkdir(parents=True, exist_ok=True)
            a.resumen.write_text(texto, encoding="utf-8")
    elif a.orden == "transformar":
        orquesta.transformar()
    elif a.orden == "traer":
        print("traído" if almacen.abrir(a.almacen).traer(lago.raiz) else "almacén vacío")
    elif a.orden == "publicar":
        almacen.abrir(a.almacen).publicar(lago.raiz, a.mensaje)
    elif a.orden == "compactar":
        lago.compactar()


if __name__ == "__main__":
    main()
