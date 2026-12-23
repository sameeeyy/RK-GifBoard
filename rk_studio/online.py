"""Ouverture d'un GIF trouvé en ligne."""

import tempfile
from collections.abc import Callable
from pathlib import Path

from .media.animation import Animation, Origin
from .media.importer import load_media
from .providers import GifResult, download_gif

MAX_GIF_BYTES = 25 * 1024 * 1024


def open_online(result: GifResult, provider: str, fetch: Callable[[str, int], bytes]) -> Animation:
    # Dossier temporaire effacé aussitôt : les services interdisent de garder une copie.
    with tempfile.TemporaryDirectory(prefix="rk-studio-") as folder:
        path = download_gif(result.gif_url, Path(folder) / "gif.gif", MAX_GIF_BYTES, fetch=fetch)
        return Animation(load_media(path).frames, result.title, Origin(provider, result.id))
