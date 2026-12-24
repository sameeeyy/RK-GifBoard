"""Compteur des envois réussis et empreinte du dernier, gardés entre deux lancements."""

import json
import os
from pathlib import Path


class UploadHistory:
    def __init__(self, path: Path):
        self._path = path
        self.count = 0
        self._last = None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(data, dict) and isinstance(data.get("count"), int) and data["count"] >= 0:
            self.count, self._last = data["count"], data.get("last")

    @property
    def last_id(self) -> str:
        """Nom de fichier tiré de l'empreinte du dernier envoi ; vide s'il n'y en a pas."""
        return self._last[:32] if isinstance(self._last, str) and self._last.isalnum() else ""

    def is_last(self, digest: str) -> bool:
        return digest == self._last

    def record(self, digest: str) -> None:
        self.count += 1
        self._last = digest
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"count": self.count, "last": digest}), encoding="utf-8")
        os.replace(temporary, self._path)
