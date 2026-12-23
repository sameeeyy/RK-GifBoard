"""Réglages. Les clés vont dans le Gestionnaire d'identification de Windows, jamais dans le fichier."""

import json
import logging
import os
from pathlib import Path
from typing import Protocol

import keyring
from keyring.errors import KeyringError

from .providers import PROVIDERS, ContentFilter, GifProvider

log = logging.getLogger(__name__)

_SERVICE = "RK GifBoard"
_OLD_SERVICE = "RK Studio"  # ancien nom du programme : ses clés restent valables


class Backend(Protocol):
    def get_password(self, service: str, name: str) -> str | None: ...
    def set_password(self, service: str, name: str, value: str) -> None: ...
    def delete_password(self, service: str, name: str) -> None: ...


class KeyStore:
    def __init__(self, backend: Backend = keyring):
        self._backend = backend

    def get(self, provider: str) -> str | None:
        try:
            key = self._backend.get_password(_SERVICE, provider)
            return self._backend.get_password(_OLD_SERVICE, provider) if key is None else key
        except KeyringError:
            log.warning("Gestionnaire d'identification indisponible")
            return None

    def set(self, provider: str, key: str) -> None:
        self._backend.set_password(_SERVICE, provider, key)

    def forget(self, provider: str) -> None:
        if self.get(provider) is None:
            return
        for service in (_SERVICE, _OLD_SERVICE):
            if self._backend.get_password(service, provider) is not None:
                self._backend.delete_password(service, provider)


class Settings:
    def __init__(self, path: Path, keys: KeyStore):
        self._path = path
        self.keys = keys
        self.provider = "giphy"
        self.content = ContentFilter.FAMILY
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            provider, content = data["provider"], ContentFilter(data["content"])
        except (OSError, ValueError, KeyError, TypeError):
            return
        if provider in PROVIDERS:
            self.provider, self.content = provider, content

    def save(self, provider: str, content: ContentFilter, key: str = "") -> None:
        """Une clé vide laisse la clé déjà enregistrée."""
        self.provider, self.content = provider, content
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"provider": provider, "content": content}), encoding="utf-8")
        os.replace(temporary, self._path)
        if key.strip():
            self.keys.set(provider, key.strip())

    def make_provider(self, code: str | None = None) -> GifProvider | None:
        code = code or self.provider
        key = self.keys.get(code) if code in PROVIDERS else None
        return PROVIDERS[code](key, self.content) if key else None
