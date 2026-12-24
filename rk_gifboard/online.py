"""Ouverture d'un GIF trouvé en ligne."""

import tempfile
from collections.abc import Callable
from pathlib import Path

from .media.animation import Animation, Origin
from .media.importer import load_media
from .providers import MAX_GIF_BYTES, GifProvider, GifResult, download_gif


def open_online(result: GifResult, provider: str, fetch: Callable[[str, int], bytes]) -> Animation:
    # Dossier temporaire effacé aussitôt : les services interdisent de garder une copie.
    with tempfile.TemporaryDirectory(prefix="rk-gifboard-") as folder:
        path = download_gif(result.gif_url, Path(folder) / "gif.gif", MAX_GIF_BYTES, fetch=fetch)
        return Animation(load_media(path).frames, result.title, Origin(provider, result.id))


def fetch_again(kept: Animation, provider: GifProvider, fetch: Callable[[str, int], bytes]) -> Animation:
    """Recharge les images d'un GIF dont on n'a gardé que l'origine, sous le nom qu'il avait."""
    online = open_online(provider.by_id(kept.origin.id), kept.origin.provider, fetch)
    return Animation(online.frames, kept.name, kept.origin)
