"""python -m concurre <orden>. Lo mismo que ejecuta GitHub Actions."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, date, datetime
from pathlib import Path

from . import almacen
from .fuentes import FUENTES, mes_anterior, meses, validar_mes
from .rutas import RAIZ, carpeta_lago, carpeta_salida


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
    c.add_argument("--tolerar", action="store_true", help="si no se puede descargar, avisa y sigue")
    c.add_argument("--resumen", type=Path)
    s.add_parser("transformar", help="modelos y pruebas de dbt")
    for n in ("traer", "publicar"):
        x = s.add_parser(n, help=f"{n} las tablas del almacén")
        x.add_argument("almacen")
        x.add_argument("--mensaje", default="Carga")
        x.add_argument("--solo", help="trae una única carpeta, por ejemplo «web»")
    s.add_parser("compactar")
    x = s.add_parser("demo", help="ficheros de datos de la web")
    x.add_argument("--salida", type=Path, help="por defecto, la carpeta «web» del almacén")
    x = s.add_parser("evaluar", help="evaluación por meses sucesivos")
    x.add_argument("--desde", type=validar_mes, default="2023-07")
    x.add_argument("--si-falta", action="store_true", help="solo si no se ha evaluado ya este mes")
    x = s.add_parser("anotar", help="deja constancia de la ejecución")
    x.add_argument("--clase", choices=("programada", "manual"), required=True)
    x = s.add_parser("ted", help="anuncios de adjudicación del diario europeo, para contrastar")
    x.add_argument("--desde")
    x.add_argument("--hasta", default=f"{datetime.now(UTC):%Y-%m}")
    x = s.add_parser("extraer", help="un mes del histórico a Parquet")
    x.add_argument("fuente", choices=sorted(FUENTES))
    x.add_argument("mes", type=validar_mes)
    x.add_argument("salida", type=Path)
    x = s.add_parser("consolidar", help="el histórico extraído, a tablas Delta con PySpark")
    x.add_argument("entrada", type=Path)
    x.add_argument("desde", type=validar_mes)
    x.add_argument("hasta", type=validar_mes)
    x.add_argument("--motor", choices=("spark", "duckdb"), default="spark")
    x.add_argument("--salida", type=Path, help="carpeta de las tablas; por defecto, la del lago")
    x = s.add_parser("comparar", help="comprueba que dos consolidaciones tienen las mismas filas")
    x.add_argument("a", type=Path)
    x.add_argument("b", type=Path)
    a = p.parse_args(argv)

    if a.orden == "extraer":
        from .historico import extraer

        print(json.dumps(extraer(a.fuente, a.mes, a.salida), default=str, ensure_ascii=False))
        return

    # Sin las librerías del proceso: lo usa también la publicación de la web.
    if a.orden == "traer":
        print("traído" if almacen.abrir(a.almacen).traer(carpeta_lago(), a.solo) else "almacén vacío")
        return
    if a.orden == "publicar":
        almacen.abrir(a.almacen).publicar(carpeta_lago(), a.mensaje)
        return

    from .tablas import Lago

    lago = Lago(carpeta_lago())
    if a.orden == "cargar":
        from . import orquesta

        rs = orquesta.cargar(
            _pares(a), locales=dict(x.split("=", 1) for x in a.local), forzar=a.forzar, tolerar=a.tolerar
        )
        texto = json.dumps([r.dict() for r in rs], default=str, ensure_ascii=False, indent=1)
        print(texto)
        if a.resumen:
            a.resumen.parent.mkdir(parents=True, exist_ok=True)
            a.resumen.write_text(texto, encoding="utf-8")
    elif a.orden == "transformar":
        from . import orquesta

        orquesta.transformar()
    elif a.orden == "ted":
        from . import ted

        hoy = datetime.now(UTC).date()
        ted.cargar(lago, meses(a.desde or mes_anterior(hoy), a.hasta))
    elif a.orden == "demo":
        from . import bitacora, demo, prediccion

        bd = carpeta_salida() / "concurre.duckdb"
        tam = demo.exportar(
            bd,
            a.salida or lago.raiz / "web",
            dbt_target=RAIZ / "dbt" / "target",
            prediccion=prediccion.del_dia(lago, bd),
            ejecuciones=bitacora.leer(lago.raiz),
        )
        print(json.dumps(tam))
    elif a.orden == "evaluar":
        from . import modelo, prediccion

        hoy, carpeta = datetime.now(UTC).date(), lago.raiz / "evaluacion"
        previa = prediccion.leer_evaluacion(carpeta)
        if a.si_falta and previa and previa["fecha"][:7] == f"{hoy:%Y-%m}":
            print("ya evaluado este mes")
            return
        ms = prediccion.meses_evaluables(date.fromisoformat(f"{a.desde}-01"), hoy)
        informe, _ = modelo.evaluar(modelo.leer(carpeta_salida() / "concurre.duckdb"), ms)
        prediccion.guardar_evaluacion({"fecha": hoy.isoformat()} | informe, carpeta)
        print(json.dumps(informe["total"], ensure_ascii=False, indent=1))
    elif a.orden == "anotar":
        from . import bitacora

        print(json.dumps(bitacora.anotar(lago.raiz, a.clase, carpeta_salida() / "resumen.json"), ensure_ascii=False))
    elif a.orden == "compactar":
        lago.compactar()
    elif a.orden == "consolidar":
        from .historico import consolidar

        r = consolidar(a.entrada, a.salida or lago.raiz, meses(a.desde, a.hasta), a.motor)
        _guardar(f"historico-{a.motor}.json", r)
    elif a.orden == "comparar":
        from .historico import comparar

        r = comparar(a.a, a.b)
        _guardar("historico-comparacion.json", r)
        if any(x["filas_distintas"] for x in r.values()):
            raise SystemExit("las dos consolidaciones no coinciden")


def _guardar(nombre: str, r: dict) -> None:
    texto = json.dumps(r, ensure_ascii=False, indent=1)
    print(texto)
    salida = carpeta_salida()
    salida.mkdir(parents=True, exist_ok=True)
    (salida / nombre).write_text(texto, encoding="utf-8")


if __name__ == "__main__":
    main()
