"""Éléments communs aux fournisseurs de GIF."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, Protocol

import httpx

PAGE_SIZE = 24
MAX_GIF_BYTES = 25 * 1024 * 1024
TIMEOUT = httpx.Timeout(15)

# httpx note chaque adresse appelée, et la clé fait partie de l'adresse.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)

Kind = Literal["bad_key", "rate_limited", "offline", "invalid_response", "too_big", "not_found"]

_MESSAGES: dict[Kind, str] = {
    "bad_key": "Le service refuse cette clé. Vérifiez-la dans les réglages.",
    "rate_limited": "Trop de recherches pour cette clé. Réessayez dans une heure au plus.",
    "offline": "Connexion impossible. Vérifiez votre accès à Internet.",
    "invalid_response": "Le service a donné une réponse inattendue. Réessayez plus tard ou choisissez un autre GIF.",
    "not_found": "Ce GIF n'est plus disponible sur le service.",
    "too_big": "Ce GIF est trop lourd : 25 Mo au maximum.",
}


class ProviderError(Exception):
    """Le message est en français et ne contient jamais la clé ni l'adresse appelée."""

    def __init__(self, kind: Kind):
        super().__init__(_MESSAGES[kind])
        self.kind: Kind = kind


class ContentFilter(StrEnum):
    FAMILY = "family"
    TEEN = "teen"
    OFF = "off"


@dataclass(frozen=True)
class GifResult:
    id: str
    title: str
    preview_url: str
    gif_url: str
    page_url: str | None
    width: int
    height: int


@dataclass(frozen=True)
class GifPage:
    items: tuple[GifResult, ...]
    next_cursor: str | None


class GifProvider(Protocol):
    code: str
    name: str
    attribution: str
    placeholder: str
    key_page: str

    def search(self, query: str, cursor: str | None) -> GifPage: ...
    def trending(self, cursor: str | None) -> GifPage: ...
    def by_id(self, id: str) -> GifResult: ...


class HttpProvider:
    """Appel HTTP et traduction des erreurs. La clé ne sort jamais dans une exception."""

    _bad_key_codes = (401, 403)

    def __init__(self, key: str, content: ContentFilter = ContentFilter.FAMILY, client: httpx.Client | None = None):
        self._key = key.strip()
        self._content = content
        self._client = client or httpx.Client(timeout=TIMEOUT)

    def _get(self, url: str, params: dict[str, str | int], missing: int | None = None) -> dict:
        kind: Kind | None = None
        body = None
        try:
            response = self._client.get(url, params=params)
            if response.status_code == missing:
                kind = "not_found"
            elif response.status_code in self._bad_key_codes:
                kind = "bad_key"
            elif response.status_code == 429:
                kind = "rate_limited"
            elif response.status_code != 200:
                kind = "invalid_response"
            else:
                body = response.json()
        except httpx.HTTPError:
            kind = "offline"
        except (ValueError, httpx.InvalidURL):
            kind = "invalid_response"
        # Levée hors du « except » : l'erreur d'origine contient l'adresse, donc la clé.
        if kind:
            raise ProviderError(kind)
        if not isinstance(body, dict):
            raise ProviderError("invalid_response")
        return body

    def _parse[T](self, parse: Callable[[dict], T], body: dict) -> T:
        try:
            return parse(body)
        except (KeyError, TypeError, ValueError, AttributeError):
            pass
        raise ProviderError("invalid_response")


def first_secure(renditions: list[dict | None]) -> dict | None:
    """Premier format utilisable : adresse HTTPS obligatoire."""
    for rendition in renditions:
        if rendition and str(rendition.get("url") or "").startswith("https://"):
            return rendition
    return None


def number(value: object) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0
