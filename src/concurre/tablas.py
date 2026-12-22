"""Capa de bronce en Delta Lake.

Las cargas son idempotentes: una versión se identifica por (fuente, id, actualizado, huella) y solo se
inserta si no estaba. Repetir un fichero, o cargarlos en otro orden, deja el mismo contenido.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
from deltalake import DeltaTable, WriterProperties, write_deltalake

from .codice import Lectura

_ZSTD = WriterProperties(compression="ZSTD", compression_level=6)

_T, _D, _TS, _F, _I, _B = (
    pa.string(),
    pa.date32(),
    pa.timestamp("us", tz="UTC"),
    pa.float64(),
    pa.int64(),
    pa.bool_(),
)
_CLAVE = [("fuente", _T), ("id", _T), ("actualizado", _TS), ("huella", _T)]
_ORIGEN = [("fichero", _T), ("visto", _TS), ("mes", _T)]

ESQUEMAS: dict[str, pa.Schema] = {
    "versiones": pa.schema(
        [
            *_CLAVE,
            ("estado", _T), ("expediente", _T), ("titulo", _T), ("enlace", _T),
            ("organo_nombre", _T), ("organo_nif", _T), ("organo_plataforma", _T), ("organo_dir3", _T),
            ("organo_tipo", _T), ("organo_actividad", _T), ("organo_jerarquia", _T),
            ("tipo", _T), ("subtipo", _T), ("mixto", _B),
            ("valor_estimado", _F), ("presupuesto", _F), ("presupuesto_con_iva", _F),
            ("cpv", _T), ("cpvs", pa.list_(_T)), ("nuts", _T), ("lugar", _T),
            ("duracion", _F), ("duracion_unidad", _T), ("prorroga", _B),
            ("procedimiento", _T), ("urgencia", _T), ("sistema", _T), ("presentacion", _T),
            ("sobre_umbral_ue", _B), ("fin_presentacion", _TS), ("fondos_ue", _B),
            ("garantia_definitiva_pct", _F), ("garantia_provisional", _B), ("exige_clasificacion", _B),
            ("n_criterios", _I), ("peso_precio", _F), ("publicado", _D), ("anuncio_adjudicacion", _D),
            ("uuid_ted", _T), ("n_lotes", _I),
            *_ORIGEN,
        ]
    ),
    "lotes": pa.schema(
        [*_CLAVE, ("lote", _T), ("nombre", _T), ("presupuesto", _F), ("cpv", _T), ("nuts", _T), *_ORIGEN]
    ),
    "resultados": pa.schema(
        [
            *_CLAVE,
            ("orden", _I), ("lote", _T), ("resultado", _T), ("fecha_adjudicacion", _D),
            ("ofertas", _I), ("ofertas_pyme", _I),
            ("adjudicatario_clase", _T), ("adjudicatario_nif", _T), ("adjudicatario_nombre", _T),
            ("adjudicatario_pyme", _B), ("importe", _F), ("oferta_minima", _F), ("oferta_maxima", _F),
            ("fecha_contrato", _D),
            *_ORIGEN,
        ]
    ),
    "borrados": pa.schema([("fuente", _T), ("id", _T), ("borrado", _TS), *_ORIGEN]),
    "cuarentena": pa.schema(
        [("fuente", _T), ("id", _T), ("actualizado", _TS), ("motivo", _T), *_ORIGEN]
    ),
}  # fmt: skip

CARGAS = pa.schema(
    [
        ("fichero", _T), ("huella", _T), ("fuente", _T), ("mes", _T), ("bytes", _I), ("cargado", _TS),
        ("entradas", _I), ("nuevas", _I), ("borrados", _I), ("cuarentena", _I), ("ultimo_dato", _TS),
        ("segundos_descarga", _F), ("segundos_proceso", _F),
    ]
)  # fmt: skip

# El predicado usa `is not distinct from` porque en cuarentena la clave puede venir vacía.
_UNICO = {
    "versiones": ["fuente", "id", "actualizado", "huella"],
    "borrados": ["fuente", "id", "borrado"],
    "cuarentena": ["fuente", "id", "actualizado", "motivo"],
}


def _mes(d: datetime | None) -> str:
    return d.strftime("%Y-%m") if d else "sin-fecha"


def a_tablas(lectura: Lectura, fichero: str, visto: datetime | None = None) -> dict[str, pa.Table]:
    visto = visto or datetime.now(UTC)
    out = {}
    for nombre, esquema in ESQUEMAS.items():
        filas = []
        for f in getattr(lectura, nombre):
            instante = f.get("borrado") if nombre == "borrados" else f.get("actualizado")
            filas.append(f | {"fichero": fichero, "visto": visto, "mes": _mes(instante)})
        out[nombre] = pa.Table.from_pylist(filas, schema=esquema)
    return out


def _sin_repetir(t: pa.Table, clave: list[str]) -> pa.Table:
    vistos, quedan = set(), []
    for i, k in enumerate(zip(*(t[c].to_pylist() for c in clave), strict=True)):
        if k not in vistos:
            vistos.add(k)
            quedan.append(i)
    return t.take(pa.array(quedan, pa.int64()))


class Lago:
    """Tablas Delta en una carpeta local. El almacén remoto se sincroniza aparte (almacen.py)."""

    def __init__(self, raiz: Path):
        self.raiz = Path(raiz)

    def ruta(self, nombre: str) -> str:
        return str(self.raiz / nombre)

    def existe(self, nombre: str) -> bool:
        return DeltaTable.is_deltatable(self.ruta(nombre))

    def tabla(self, nombre: str) -> DeltaTable:
        return DeltaTable(self.ruta(nombre))

    def crear(self) -> None:
        for nombre, esquema in ESQUEMAS.items():
            if not self.existe(nombre):
                DeltaTable.create(self.ruta(nombre), schema=esquema, partition_by=["fuente", "mes"])
        if not self.existe("cargas"):
            DeltaTable.create(self.ruta("cargas"), schema=CARGAS)

    def ya_cargado(self, huella: str) -> bool:
        if not self.existe("cargas"):
            return False
        return (
            huella
            in self.tabla("cargas").to_pyarrow_table(columns=["huella"], engine="datafusion")["huella"].to_pylist()
        )

    def _insertar(self, nombre: str, t: pa.Table, clave: list[str]) -> int:
        """Inserta solo las filas cuya clave no existe. Devuelve cuántas eran nuevas."""
        if not t.num_rows:
            return 0
        meses = sorted(set(t["mes"].to_pylist()))
        lista = ", ".join(f"'{m}'" for m in meses)
        cruce = " AND ".join(f"(d.{c} IS NOT DISTINCT FROM o.{c})" for c in clave)
        r = (
            self.tabla(nombre)
            .merge(
                t,
                predicate=f"d.mes IN ({lista}) AND {cruce}",
                source_alias="o",
                target_alias="d",
                writer_properties=_ZSTD,
            )
            .when_not_matched_insert_all()
            .execute()
        )
        return r["num_target_rows_inserted"]

    def cargar(self, tablas: dict[str, pa.Table]) -> int:
        """Carga una lectura completa. Devuelve las versiones nuevas.

        Los hijos (lotes y resultados) van antes que las versiones: si el proceso se corta en medio,
        la repetición completa lo que falta porque la versión todavía no figura.
        """
        self.crear()
        v = _sin_repetir(tablas["versiones"], _UNICO["versiones"])
        for n, extra in (("lotes", ["lote", "nombre"]), ("resultados", ["orden"])):
            clave = [*_UNICO["versiones"], *extra]
            self._insertar(n, _sin_repetir(tablas[n], clave), clave)
        for n in ("borrados", "cuarentena"):
            self._insertar(n, _sin_repetir(tablas[n], _UNICO[n]), _UNICO[n])
        return self._insertar("versiones", v, _UNICO["versiones"])

    def anotar(self, carga: dict) -> None:
        write_deltalake(self.ruta("cargas"), pa.Table.from_pylist([carga], schema=CARGAS), mode="append")

    def compactar(self) -> None:
        """Junta ficheros pequeños y borra los que ya no usa la versión vigente."""
        for nombre in [*ESQUEMAS, "cargas", "ted", "predicciones"]:
            if self.existe(nombre):
                t = self.tabla(nombre)
                t.optimize.compact(writer_properties=_ZSTD)
                t.vacuum(retention_hours=0, enforce_retention_duration=False, dry_run=False)
                t.create_checkpoint()
