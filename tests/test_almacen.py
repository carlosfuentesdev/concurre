import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from concurre.almacen import AlmacenCarpeta, AlmacenHuggingFace, AlmacenReleases, abrir, huella_carpeta
from concurre.carga import cargar_mes
from concurre.tablas import Lago


class GitHubFalso:
    """Lo justo de `gh release` para probar el almacén sin red."""

    def __init__(self, carpeta: Path):
        self.activos, self.cuerpo, self.subidas, self.falla = carpeta, None, [], None
        carpeta.mkdir()

    def __call__(self, *a, comprobar=True):
        ok = lambda s="": SimpleNamespace(returncode=0, stdout=s, stderr="")  # noqa: E731
        orden = a[1]
        if self.falla == orden:
            raise RuntimeError("corte de red")
        if orden == "view":
            if self.cuerpo is None:
                return SimpleNamespace(returncode=1, stdout="", stderr="release not found")
            activos = [{"name": p.name} for p in self.activos.iterdir()]
            return ok(json.dumps({"body": self.cuerpo, "assets": activos}))
        if orden == "create":
            self.cuerpo = "En preparación"
        elif orden == "upload":
            self.subidas.append(Path(a[3]).name)
            shutil.copy(a[3], self.activos)
        elif orden == "download":
            shutil.copy(self.activos / a[4], a[6])
        elif orden == "edit":
            self.cuerpo = Path(a[4]).read_text(encoding="utf-8")
        elif orden == "delete-asset":
            (self.activos / a[3]).unlink()
        return ok()


class HuggingFaceFalso:
    def __init__(self, raiz: Path):
        self.raiz = raiz

    def list_repo_files(self, repo, repo_type):
        return [p.relative_to(self.raiz).as_posix() for p in self.raiz.rglob("*") if p.is_file()]

    def snapshot_download(self, repo, repo_type, allow_patterns, local_dir):
        base = allow_patterns[0].removesuffix("**")
        shutil.copytree(self.raiz / base, Path(local_dir) / base, dirs_exist_ok=True)

    def upload_folder(self, repo_id, repo_type, folder_path, path_in_repo, commit_message, delete_patterns):
        shutil.rmtree(self.raiz / path_in_repo, ignore_errors=True)
        shutil.copytree(folder_path, self.raiz / path_in_repo)


@pytest.fixture(params=["carpeta", "releases", "hf"])
def almacen(request, tmp_path):
    if request.param == "carpeta":
        return AlmacenCarpeta(tmp_path / "remoto")
    if request.param == "releases":
        return AlmacenReleases("a/b", ejecutar=GitHubFalso(tmp_path / "remoto"))
    (tmp_path / "remoto").mkdir()
    return AlmacenHuggingFace("a/b", api=HuggingFaceFalso(tmp_path / "remoto"))


def test_ida_y_vuelta_de_las_tablas_delta(almacen, tmp_path, zip_mes):
    """Las tablas siguen siendo Delta válidas y admiten más cargas después de copiarse."""
    assert almacen.traer(tmp_path / "nada") is False
    lago = Lago(tmp_path / "lago")
    cargar_mes(lago, "perfiles", "2026-12", tmp_path, local=zip_mes())
    almacen.publicar(lago.raiz, "primera")
    copia = Lago(tmp_path / "copia")
    assert almacen.traer(copia.raiz)
    assert huella_carpeta(copia.raiz) == huella_carpeta(lago.raiz)
    cargar_mes(copia, "agregadas", "2026-12", tmp_path, local=zip_mes("agregadas", nombre="a.zip"))
    almacen.publicar(copia.raiz, "segunda")
    otra = Lago(tmp_path / "otra")
    almacen.traer(otra.raiz)
    assert otra.tabla("versiones").to_pyarrow_table(engine="datafusion").num_rows == 24


def _carpeta(d: Path, **tablas) -> Path:
    for t, texto in tablas.items():
        (d / t).mkdir(parents=True, exist_ok=True)
        (d / t / "x").write_text(texto)
    return d


def test_se_puede_traer_una_sola_carpeta(almacen, tmp_path):
    almacen.publicar(_carpeta(tmp_path / "o", web="1", versiones="2"), "m")
    assert almacen.traer(tmp_path / "d", "web")
    assert [p.name for p in (tmp_path / "d").iterdir()] == ["web"]
    assert almacen.traer(tmp_path / "d", "nada") is False


def test_releases_solo_sube_lo_que_cambia_y_limpia_lo_viejo(tmp_path):
    gh = GitHubFalso(tmp_path / "gh")
    a = AlmacenReleases("a/b", ejecutar=gh)
    a.publicar(_carpeta(tmp_path / "o", uno="1", dos="2"), "m")
    a.publicar(_carpeta(tmp_path / "o", dos="3"), "m")
    assert [s.split("-")[0] for s in gh.subidas] == ["dos", "uno", "dos"]
    assert len(list(gh.activos.iterdir())) == 2


@pytest.mark.parametrize("paso", ["upload", "edit"])
def test_si_la_publicacion_se_corta_sigue_la_version_anterior(tmp_path, paso):
    gh = GitHubFalso(tmp_path / "gh")
    a = AlmacenReleases("a/b", ejecutar=gh)
    a.publicar(_carpeta(tmp_path / "o", uno="1"), "m")
    gh.falla = paso
    with pytest.raises(RuntimeError):
        a.publicar(_carpeta(tmp_path / "o", uno="2"), "m")
    gh.falla = None
    a.traer(tmp_path / "d")
    assert (tmp_path / "d" / "uno" / "x").read_text() == "1"


def test_una_copia_alterada_se_detecta(tmp_path):
    gh = GitHubFalso(tmp_path / "gh")
    a = AlmacenReleases("a/b", ejecutar=gh)
    a.publicar(_carpeta(tmp_path / "o", uno="1"), "m")
    gh.cuerpo = gh.cuerpo.replace('"huella": "', '"huella": "0')
    with pytest.raises(RuntimeError, match="no coincide"):
        a.traer(tmp_path / "d")


def test_un_fallo_de_permisos_no_se_confunde_con_un_almacen_vacio():
    gh = lambda *a, comprobar=True: SimpleNamespace(returncode=1, stdout="", stderr="HTTP 403")  # noqa: E731
    with pytest.raises(RuntimeError, match="no se puede leer"):
        AlmacenReleases("a/b", ejecutar=gh).traer(Path("x"))


@pytest.mark.parametrize("uri", ["", "releases:solo", "s3:cubo", "carpeta:"])
def test_uri_desconocida(uri):
    with pytest.raises(ValueError):
        abrir(uri)
