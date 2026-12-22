import pytest

from concurre.carga import ContratoRoto, cargar_mes, comprobar_privacidad, leer_fichero
from concurre.codice import Lectura
from concurre.tablas import ESQUEMAS, Lago


def contenido(lago: Lago) -> dict[str, list]:
    """Lo que importa de cada tabla: todo menos de qué fichero vino y cuándo se vio."""
    out = {}
    for t in ESQUEMAS:
        filas = lago.tabla(t).to_pyarrow_table(engine="datafusion").drop_columns(["fichero", "visto"]).to_pylist()
        out[t] = sorted(filas, key=str)
    return out


def _partir(atom: bytes) -> tuple[bytes, bytes]:
    """El mismo mes en dos entregas que se solapan."""
    ini, fin = atom.index(b"<entry>"), atom.rindex(b"</entry>") + 8
    trozos = [b"<entry>" + x for x in atom[ini:fin].split(b"<entry>")[1:]]
    corte = len(trozos) // 2
    return (
        atom[:ini] + b"".join(trozos[: corte + 3]) + atom[fin:],
        atom[:ini] + b"".join(trozos[corte:]) + atom[fin:],
    )


def test_repetir_la_carga_deja_las_tablas_identicas(tmp_path, zip_mes):
    lago, z = Lago(tmp_path / "lago"), zip_mes()
    r = cargar_mes(lago, "perfiles", "2026-12", tmp_path, local=z)
    assert (r.entradas, r.nuevas, r.lotes, r.resultados) == (14, 14, 18, 17)
    antes, version = contenido(lago), lago.tabla("versiones").version()
    assert cargar_mes(lago, "perfiles", "2026-12", tmp_path, local=z).omitido
    assert lago.tabla("versiones").version() == version
    r = cargar_mes(lago, "perfiles", "2026-12", tmp_path, local=z, forzar=True)
    assert r.nuevas == 0 and contenido(lago) == antes


def test_el_orden_de_las_entregas_no_cambia_el_resultado(tmp_path, zip_mes, atom):
    a, b = _partir(atom("perfiles"))
    za, zb = zip_mes(contenido=a, nombre="a.zip"), zip_mes(contenido=b, nombre="b.zip")
    uno, dos = Lago(tmp_path / "uno"), Lago(tmp_path / "dos")
    for z in (za, zb):
        cargar_mes(uno, "perfiles", "2026-12", tmp_path, local=z)
    for z in (zb, za):
        cargar_mes(dos, "perfiles", "2026-12", tmp_path, local=z)
    assert contenido(uno) == contenido(dos)
    assert len(contenido(uno)["versiones"]) == 14


def test_una_carga_cortada_se_completa_al_repetir(tmp_path, zip_mes, monkeypatch):
    lago, z = Lago(tmp_path / "lago"), zip_mes()
    original = Lago._insertar

    def corta(self, nombre, t, clave):
        if nombre == "versiones":
            raise OSError("disco lleno")
        return original(self, nombre, t, clave)

    monkeypatch.setattr(Lago, "_insertar", corta)
    with pytest.raises(OSError):
        cargar_mes(lago, "perfiles", "2026-12", tmp_path, local=z)
    monkeypatch.setattr(Lago, "_insertar", original)
    r = cargar_mes(lago, "perfiles", "2026-12", tmp_path, local=z)
    limpio = Lago(tmp_path / "limpio")
    cargar_mes(limpio, "perfiles", "2026-12", tmp_path, local=z)
    assert r.nuevas == 14 and contenido(lago) == contenido(limpio)


def test_compactar_no_cambia_los_datos(tmp_path, zip_mes, atom):
    lago = Lago(tmp_path / "lago")
    for i, x in enumerate(_partir(atom("perfiles"))):
        cargar_mes(lago, "perfiles", "2026-12", tmp_path, local=zip_mes(contenido=x, nombre=f"{i}.zip"))
    antes = contenido(lago)
    lago.compactar()
    assert contenido(lago) == antes


def test_si_cambia_el_formato_se_para_en_vez_de_vaciar(zip_mes, atom):
    z = zip_mes(contenido=atom("perfiles").replace(b">RES<", b">NUEVO<"))
    with pytest.raises(ContratoRoto, match="estado no admitido"):
        leer_fichero(z, "perfiles")


def test_la_segunda_barrera_de_privacidad_para_la_carga():
    limpio = {"adjudicatario_clase": "fisica", "adjudicatario_nif": None, "adjudicatario_nombre": None}
    comprobar_privacidad(Lectura(resultados=[limpio]))
    with pytest.raises(ContratoRoto, match="persona física"):
        comprobar_privacidad(Lectura(resultados=[limpio | {"adjudicatario_nombre": "Alguien"}]))
    with pytest.raises(ContratoRoto, match="correo"):
        comprobar_privacidad(Lectura(lotes=[{"nombre": "Avisar a a@b.es"}]))
