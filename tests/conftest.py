import zipfile
from pathlib import Path

import pytest

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def atom():
    return lambda fuente: (FIX / f"{fuente}_mini.atom").read_bytes()


@pytest.fixture
def zip_mes(tmp_path, atom):
    def crear(fuente="perfiles", contenido: bytes | None = None, nombre="p.zip") -> Path:
        z = tmp_path / nombre
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
            f.writestr("licitaciones.atom", contenido or atom(fuente))
        return z

    return crear
