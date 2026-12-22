"""Dónde viven las tablas entre ejecuciones.

El proceso siempre trabaja sobre una carpeta local; el almacén la trae al empezar y la publica al acabar.
Publicar es atómico en los tres destinos: quien lee ve la versión anterior o la nueva, nunca una mezcla.

  carpeta:<ruta>            otra carpeta (pruebas)
  releases:<dueño/repo>     ficheros de un release de GitHub, con el manifiesto en su descripción
  hf:<usuario/dataset>      un único commit en un dataset de Hugging Face
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import uuid
from pathlib import Path
from typing import Protocol


class Almacen(Protocol):
    def traer(self, destino: Path, solo: str | None = None) -> bool:
        """Copia en `destino` la última versión publicada, entera o una sola carpeta. False si no hay ninguna."""

    def publicar(self, origen: Path, mensaje: str) -> None: ...


def abrir(uri: str) -> Almacen:
    clase, _, resto = uri.partition(":")
    if clase == "carpeta" and resto:
        return AlmacenCarpeta(Path(resto))
    if clase == "releases" and resto.count("/") == 1:
        return AlmacenReleases(resto)
    if clase == "hf" and resto.count("/") == 1:
        return AlmacenHuggingFace(resto)
    raise ValueError(f"almacén no reconocido: {uri!r}")


def _vaciar(d: Path) -> None:
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)


class AlmacenCarpeta:
    """Cada publicación es una carpeta nueva; un fichero apunta a la vigente y se cambia con un renombrado."""

    def __init__(self, raiz: Path):
        self.raiz = raiz

    def _vigente(self) -> Path | None:
        p = self.raiz / "VIGENTE"
        return self.raiz / p.read_text().strip() if p.exists() else None

    def traer(self, destino: Path, solo: str | None = None) -> bool:
        v = self._vigente()
        if v is None or (solo and not (v / solo).is_dir()):
            return False
        _vaciar(destino)
        shutil.copytree(v / (solo or "."), destino / (solo or "."), dirs_exist_ok=True)
        return True

    def publicar(self, origen: Path, mensaje: str) -> None:
        anterior, nueva = self._vigente(), f"v-{uuid.uuid4().hex[:12]}"
        shutil.copytree(origen, self.raiz / nueva)
        puntero = self.raiz / "VIGENTE.nuevo"
        puntero.write_text(nueva)
        puntero.replace(self.raiz / "VIGENTE")
        if anterior:
            shutil.rmtree(anterior, ignore_errors=True)


def huella_carpeta(d: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(p for p in d.rglob("*") if p.is_file()):
        h.update(f.relative_to(d).as_posix().encode() + b"\0")
        with f.open("rb") as x:
            h.update(hashlib.file_digest(x, "sha256").digest())
    return h.hexdigest()[:16]


class AlmacenReleases:
    """Un tar por tabla, con su huella en el nombre. La versión vigente la fija el manifiesto, que vive en
    la descripción del release: GitHub la cambia en una sola operación. Lo que sobra se borra después."""

    INICIO, FIN = "<!--manifiesto", "manifiesto-->"

    def __init__(self, repo: str, etiqueta: str = "datos", ejecutar=None):
        self.repo, self.etiqueta = repo, etiqueta
        self._gh = ejecutar or self._gh_real

    def _gh_real(self, *args: str, comprobar: bool = True) -> subprocess.CompletedProcess:
        r = subprocess.run(["gh", *args, "--repo", self.repo], capture_output=True, text=True, encoding="utf-8")
        if comprobar and r.returncode:
            raise RuntimeError(f"gh {args[0]} {args[1]}: {r.stderr.strip()[:400]}")
        return r

    def _manifiesto(self) -> dict | None:
        r = self._gh("release", "view", self.etiqueta, "--json", "body", comprobar=False)
        if r.returncode:
            if "not found" in r.stderr.lower():
                return None
            raise RuntimeError(f"no se puede leer el release: {r.stderr.strip()[:400]}")
        cuerpo = json.loads(r.stdout)["body"]
        if self.INICIO not in cuerpo:
            return None
        return json.loads(cuerpo.split(self.INICIO, 1)[1].split(self.FIN, 1)[0])

    def traer(self, destino: Path, solo: str | None = None) -> bool:
        m = self._manifiesto()
        if m is None or (solo and solo not in m["tablas"]):
            return False
        _vaciar(destino)
        with tempfile.TemporaryDirectory() as tmp:
            for tabla, datos in m["tablas"].items():
                if solo and tabla != solo:
                    continue
                self._gh("release", "download", self.etiqueta, "--pattern", datos["fichero"], "--dir", tmp)
                with tarfile.open(Path(tmp) / datos["fichero"]) as t:
                    t.extractall(destino / tabla, filter="data")
                if huella_carpeta(destino / tabla) != datos["huella"]:
                    raise RuntimeError(f"{tabla}: la copia no coincide con el manifiesto")
        return True

    def publicar(self, origen: Path, mensaje: str) -> None:
        anterior = self._manifiesto()
        previas = (anterior or {}).get("tablas", {})
        if self._gh("release", "view", self.etiqueta, comprobar=False).returncode:
            self._gh("release", "create", self.etiqueta, "--title", "Tablas del proyecto", "--notes",
                     "En preparación", "--prerelease")  # fmt: skip
        tablas = {}
        with tempfile.TemporaryDirectory() as tmp:
            for d in sorted(p for p in origen.iterdir() if p.is_dir()):
                h = huella_carpeta(d)
                fichero = f"{d.name}-{h}.tar"
                tablas[d.name] = {"fichero": fichero, "huella": h}
                if previas.get(d.name, {}).get("huella") == h:
                    continue
                with tarfile.open(Path(tmp) / fichero, "w") as t:
                    t.add(d, arcname=".")
                self._gh("release", "upload", self.etiqueta, str(Path(tmp) / fichero), "--clobber")
                (Path(tmp) / fichero).unlink()
            manifiesto = json.dumps({"mensaje": mensaje, "tablas": tablas}, ensure_ascii=False, indent=1)
            notas = Path(tmp) / "notas.md"
            notas.write_text(
                "Tablas Delta que usa el proceso diario. No es una versión del código.\n\n"
                f"{mensaje}\n\nOrigen de los datos: Ministerio de Hacienda.\n\n"
                f"{self.INICIO}\n{manifiesto}\n{self.FIN}\n",
                encoding="utf-8",
            )
            self._gh("release", "edit", self.etiqueta, "--notes-file", str(notas))
        vigentes = {t["fichero"] for t in tablas.values()}
        activos = json.loads(self._gh("release", "view", self.etiqueta, "--json", "assets").stdout)["assets"]
        for a in activos:
            if a["name"].endswith(".tar") and a["name"] not in vigentes:
                self._gh("release", "delete-asset", self.etiqueta, a["name"], "--yes", comprobar=False)


class AlmacenHuggingFace:
    def __init__(self, repo: str, api=None):
        if api is None:
            from huggingface_hub import HfApi

            api = HfApi(token=os.environ.get("HF_TOKEN"))
        self.repo, self.api = repo, api

    def traer(self, destino: Path, solo: str | None = None) -> bool:
        prefijo = f"lago/{solo}/" if solo else "lago/"
        ficheros = self.api.list_repo_files(self.repo, repo_type="dataset")
        if not any(f.startswith(prefijo) for f in ficheros):
            return False
        with tempfile.TemporaryDirectory() as tmp:
            self.api.snapshot_download(self.repo, repo_type="dataset", allow_patterns=[f"{prefijo}**"], local_dir=tmp)
            _vaciar(destino)
            shutil.copytree(Path(tmp) / "lago", destino, dirs_exist_ok=True)
        return True

    def publicar(self, origen: Path, mensaje: str) -> None:
        self.api.upload_folder(
            repo_id=self.repo,
            repo_type="dataset",
            folder_path=str(origen),
            path_in_repo="lago",
            commit_message=mensaje,
            delete_patterns=["**"],
        )
