"""Animations gardées sur le disque. Une animation = un fichier zip."""

import contextlib
import io
import json
import logging
import os
import time
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from PIL import Image

from ..media.animation import Animation, ColorAdjust, Edit, Frame, Origin, TextLayer, render
from ..media.importer import MAX_SOURCE_FRAMES

log = logging.getLogger(__name__)

_SUFFIX = ".rkstudio"
_VERSION = 1
# Erreurs possibles en lisant un fichier abîmé.
_DAMAGED = (OSError, zipfile.BadZipFile, KeyError, ValueError, TypeError, SyntaxError, NotImplementedError)


class LibraryError(Exception):
    """Le message est en français et peut être montré tel quel."""


@dataclass(frozen=True)
class Entry:
    id: str
    name: str
    saved_at: float
    origin: Origin | None
    thumbnail: Image.Image | None


def _to_recycle_bin(path: Path) -> None:
    from PySide6.QtCore import QFile

    if not QFile.moveToTrash(str(path)):
        raise OSError("corbeille indisponible")


class LibraryStore:
    def __init__(self, root: Path, trash: Callable[[Path], None] = _to_recycle_bin):
        self._root = root
        self._trash = trash
        self.skipped = 0

    def save(self, name: str, animation: Animation, edit: Edit, entry_id: str | None = None) -> str:
        """Avec `entry_id`, remplace l'animation déjà gardée sous ce numéro."""
        entry_id = entry_id or uuid.uuid4().hex
        project = {
            "version": _VERSION,
            "name": name,
            "saved_at": time.time(),
            "origin": asdict(animation.origin) if animation.origin else None,
            "edit": asdict(edit),
            "durations": [] if animation.origin else [f.duration_ms for f in animation.frames],
        }
        temporary = self._root / f"{entry_id}.tmp"
        try:
            self._root.mkdir(parents=True, exist_ok=True)
            # Les images sont déjà compressées : le zip ne sert qu'à les regrouper.
            with zipfile.ZipFile(temporary, "w") as archive:
                archive.writestr("project.json", json.dumps(project))
                if not animation.origin:
                    thumbnail = render(animation, edit).images[0].resize((240, 129))
                    archive.writestr("thumbnail.jpg", _jpeg(thumbnail))
                    for i, frame in enumerate(animation.frames):
                        archive.writestr(f"{i:04}.jpg", _jpeg(frame.image))
            # Le nom définitif n'apparaît qu'une fois le fichier complet.
            os.replace(temporary, self._path(entry_id))
        except OSError as error:
            temporary.unlink(missing_ok=True)
            raise LibraryError("Enregistrement impossible. Vérifiez l'espace libre sur le disque.") from error
        return entry_id

    def has(self, entry_id: str) -> bool:
        return self._path(entry_id).is_file()

    def size(self, entry_id: str) -> int:
        """Octets sur le disque ; 0 si elle manque."""
        try:
            return self._path(entry_id).stat().st_size
        except OSError:
            return 0

    def forget_others(self, entry_id: str) -> None:
        """Efface tout le reste, sans passer par la corbeille. Ce qui résiste attendra la fois suivante."""
        for path in self._root.glob("*"):
            if path != self._path(entry_id):
                with contextlib.suppress(OSError):
                    path.unlink()

    def list(self) -> list[Entry]:
        entries = []
        self.skipped = 0
        for path in self._root.glob(f"*{_SUFFIX}"):
            try:
                with zipfile.ZipFile(path) as archive:
                    project = _project(archive)
                    origin = _origin(project)
                    thumbnail = None if origin else _image(archive, "thumbnail.jpg")
                entries.append(Entry(path.stem, str(project["name"]), float(project["saved_at"]), origin, thumbnail))
            except _DAMAGED as error:
                self.skipped += 1
                log.warning("Animation illisible ignorée : %s (%s)", path.name, error)
        return sorted(entries, key=lambda e: e.saved_at, reverse=True)

    def load(self, entry_id: str) -> tuple[Animation, Edit]:
        """Pour un GIF en ligne, l'animation n'a pas d'images : seulement son origine."""
        try:
            with zipfile.ZipFile(self._path(entry_id)) as archive:
                project = _project(archive)
                durations = project["durations"]
                if len(durations) > MAX_SOURCE_FRAMES or any(type(d) is not int or d <= 0 for d in durations):
                    raise ValueError("durées invalides")
                frames = tuple(Frame(_image(archive, f"{i:04}.jpg"), d) for i, d in enumerate(durations))
                origin = _origin(project)
                if not frames and not origin:
                    raise ValueError("aucune image")
                return Animation(frames, str(project["name"]), origin), _edit(project["edit"])
        except _DAMAGED as error:
            raise LibraryError("Cette animation est abîmée et ne peut pas être ouverte.") from error

    def delete(self, entry_id: str) -> None:
        try:
            self._trash(self._path(entry_id))
        except OSError as error:
            raise LibraryError("Impossible de mettre cette animation à la corbeille.") from error

    def _path(self, entry_id: str) -> Path:
        return self._root / f"{entry_id}{_SUFFIX}"


def _jpeg(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.convert("RGB").save(out, "JPEG", quality=94, subsampling=0)
    return out.getvalue()


def _image(archive: zipfile.ZipFile, name: str) -> Image.Image:
    with Image.open(io.BytesIO(archive.read(name)), formats=("JPEG",)) as image:
        return image.convert("RGB")


def _project(archive: zipfile.ZipFile) -> dict:
    project = json.loads(archive.read("project.json"))
    if project["version"] != _VERSION:
        raise ValueError("version inconnue")
    return project


def _origin(project: dict) -> Origin | None:
    return Origin(**project["origin"]) if project["origin"] else None


def _edit(data: dict) -> Edit:
    text = data["text"]
    return Edit(
        **data
        | {
            "crop": tuple(data["crop"]) if data["crop"] else None,
            "text": TextLayer(**text | {"color": tuple(text["color"])}) if text else None,
            "color": ColorAdjust(**data["color"]),
        }
    )
