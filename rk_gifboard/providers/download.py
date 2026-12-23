"""Téléchargement d'un GIF. Le contenu reçu est considéré comme non fiable."""

import time
from collections.abc import Callable
from pathlib import Path

import httpx

from .base import MAX_GIF_BYTES, TIMEOUT, Kind, ProviderError

_SIGNATURES = (b"GIF87a", b"GIF89a")
_MAX_REDIRECTS = 5
_MAX_SECONDS = 60


def fetch(url: str, max_bytes: int, client: httpx.Client | None = None) -> bytes:
    """Contenu d'une adresse HTTPS, redirections comprises, avec une taille et une durée limitées."""
    kind: Kind = "invalid_response"
    deadline = time.monotonic() + _MAX_SECONDS
    try:
        with client or httpx.Client(timeout=TIMEOUT) as http:
            address = httpx.URL(url)
            for _ in range(_MAX_REDIRECTS + 1):
                if address.scheme != "https":
                    break
                with http.stream("GET", address, follow_redirects=False) as response:
                    if response.has_redirect_location:
                        address = address.join(response.headers["location"])
                        continue
                    if response.status_code != 200:
                        break
                    data = bytearray()
                    for chunk in response.iter_bytes():
                        data += chunk
                        if len(data) > max_bytes:
                            raise ProviderError("too_big")
                        if time.monotonic() > deadline:
                            raise ProviderError("offline")
                    return bytes(data)
    except httpx.HTTPError:
        kind = "offline"
    except httpx.InvalidURL:
        pass
    raise ProviderError(kind)


def download_gif(
    url: str,
    dest: Path,
    max_bytes: int = MAX_GIF_BYTES,
    client: httpx.Client | None = None,
    fetch: Callable[..., bytes] = fetch,
) -> Path:
    data = fetch(url, max_bytes, client) if client else fetch(url, max_bytes)
    if not data.startswith(_SIGNATURES):
        raise ProviderError("invalid_response")
    # Rien n'est écrit avant que tout soit reçu et vérifié : pas de fichier partiel.
    dest.write_bytes(data)
    return dest
