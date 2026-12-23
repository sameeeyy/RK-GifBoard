"""Recherche de GIF en ligne, sans dépendance à l'interface."""

from .base import MAX_GIF_BYTES, ContentFilter, GifPage, GifProvider, GifResult, ProviderError
from .download import download_gif
from .giphy import Giphy
from .klipy import Klipy

PROVIDERS: dict[str, type[Giphy] | type[Klipy]] = {"giphy": Giphy, "klipy": Klipy}

__all__ = [
    "MAX_GIF_BYTES",
    "PROVIDERS",
    "ContentFilter",
    "GifPage",
    "GifProvider",
    "GifResult",
    "Giphy",
    "Klipy",
    "ProviderError",
    "download_gif",
]
