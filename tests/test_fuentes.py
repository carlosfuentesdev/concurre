import io
import urllib.error
from datetime import date

import pytest

from concurre.fuentes import FUENTES, DescargaIncompleta, comprobar_zip, descargar, mes_anterior, meses


def test_urls():
    assert (
        FUENTES["perfiles"].url_mes("2026-01").endswith("licitacionesPerfilesContratanteCompleto3_202601.zip")
    )
    with pytest.raises(ValueError):
        FUENTES["perfiles"].url_mes("2026-13")


def test_meses():
    assert meses("2025-11", "2026-02") == ["2025-11", "2025-12", "2026-01", "2026-02"]
    assert mes_anterior(date(2026, 1, 3)) == "2025-12" and mes_anterior(date(2026, 12, 3)) == "2026-11"


class Servidor:
    """Devuelve una respuesta por intento."""

    def __init__(self, *respuestas):
        self.respuestas, self.peticiones = list(respuestas), 0

    def __call__(self, peticion, timeout):
        self.peticiones += 1
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        return io.BytesIO(r)


def test_reintenta_si_corta_o_si_llega_a_medias(zip_mes, tmp_path):
    bueno = zip_mes().read_bytes()
    s = Servidor(TimeoutError("sin conexión"), bueno[:-50], bueno)
    d = descargar("https://x/f.zip", tmp_path / "d" / "f.zip", abrir=s, dormir=lambda _: None)
    assert s.peticiones == 3 and d.bytes == len(bueno) and d.ruta.read_bytes() == bueno


def test_si_se_agotan_los_intentos_no_deja_fichero(tmp_path):
    s = Servidor(*[TimeoutError()] * 2)
    with pytest.raises(DescargaIncompleta):
        descargar("https://x/f.zip", tmp_path / "f.zip", intentos=2, abrir=s, dormir=lambda _: None)
    assert list(tmp_path.iterdir()) == []


def test_un_404_no_se_reintenta(tmp_path):
    s = Servidor(urllib.error.HTTPError("https://x", 404, "no", {}, None))
    with pytest.raises(urllib.error.HTTPError):
        descargar("https://x/f.zip", tmp_path / "f.zip", abrir=s, dormir=lambda _: None)
    assert s.peticiones == 1


def test_un_zip_con_un_byte_cambiado_no_vale(zip_mes):
    z = zip_mes()
    b = bytearray(z.read_bytes())
    b[len(b) // 2] ^= 0xFF
    z.write_bytes(b)
    with pytest.raises(DescargaIncompleta):
        comprobar_zip(z)
