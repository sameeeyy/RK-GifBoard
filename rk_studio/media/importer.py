"""Ouverture des images, GIF et vidéos. Les fichiers sont considérés comme non fiables."""

from pathlib import Path

import av
from PIL import Image, ImageOps, ImageSequence, UnidentifiedImageError

from .animation import Animation, Frame

IMAGE_FORMATS = ("PNG", "JPEG", "GIF", "WEBP", "BMP")
IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"})
VIDEO_SUFFIXES = frozenset({".mp4", ".m4v", ".mov", ".webm", ".mkv", ".avi"})

MAX_PIXELS = 40_000_000
MAX_SOURCE_FRAMES = 1200
MAX_VIDEO_S = 60
VIDEO_STEP_MS = 180
STILL_DURATION_MS = 1000

# Taille gardée en mémoire : celle de l'écran, avec une marge pour zoomer.
_STILL_COVER = (1280, 688)
_MOTION_COVER = (480, 258)


class MediaError(Exception):
    """Le message est en français et peut être montré tel quel."""


def load_media(path: Path) -> Animation:
    suffix = path.suffix.lower()
    try:
        if suffix in IMAGE_SUFFIXES:
            frames = _load_image(path)
        elif suffix in VIDEO_SUFFIXES:
            frames = _load_video(path)
        else:
            raise MediaError("Ce type de fichier n'est pas pris en charge. Choisissez une image, un GIF ou une vidéo.")
    except FileNotFoundError as error:
        raise MediaError("Le fichier est introuvable.") from error
    except UnidentifiedImageError as error:
        raise MediaError("Ce fichier n'est pas une image lisible.") from error
    except Image.DecompressionBombError as error:
        raise _too_large() from error
    except MediaError:
        raise
    # Les décodeurs signalent un fichier abîmé par des erreurs très variées.
    except (OSError, EOFError, SyntaxError, ValueError, av.FFmpegError) as error:
        raise MediaError("Le fichier est abîmé ou illisible.") from error
    return Animation(frames, path.stem)


def _too_large() -> MediaError:
    return MediaError("Cette image est trop grande : 40 millions de pixels au maximum.")


def _reduce(image: Image.Image, cover: tuple[int, int]) -> Image.Image:
    scale = max(cover[0] / image.width, cover[1] / image.height)
    if scale < 1:
        image = image.resize((round(image.width * scale), round(image.height * scale)), Image.Resampling.LANCZOS)
    return image


def _flatten(image: Image.Image) -> Image.Image:
    if not image.has_transparency_data:
        return image.convert("RGB")
    rgba = image.convert("RGBA")
    background = Image.new("RGB", rgba.size)
    background.paste(rgba, mask=rgba)
    return background


def _load_image(path: Path) -> tuple[Frame, ...]:
    with Image.open(path, formats=IMAGE_FORMATS) as image:
        if image.width * image.height > MAX_PIXELS:
            raise _too_large()
        # Certaines photos JPEG contiennent plusieurs vues : seule la première compte.
        count = getattr(image, "n_frames", 1) if image.format in ("GIF", "WEBP", "PNG") else 1
        if count == 1:
            still = _reduce(_flatten(ImageOps.exif_transpose(image)), _STILL_COVER)
            return (Frame(still, STILL_DURATION_MS),)
        if count > MAX_SOURCE_FRAMES:
            raise MediaError(f"Cette animation a trop d'images : {MAX_SOURCE_FRAMES} au maximum.")
        frames = []
        for source in ImageSequence.Iterator(image):
            picture = _reduce(_flatten(source), _MOTION_COVER)
            duration = round(source.info.get("duration") or 0)
            frames.append(Frame(picture, duration if duration > 10 else 100))
        return tuple(frames)


def _load_video(path: Path) -> tuple[Frame, ...]:
    too_long = MediaError(f"Cette vidéo est trop longue : {MAX_VIDEO_S} secondes au maximum.")
    # Un fichier piégé ne doit pas pouvoir ouvrir une adresse réseau.
    with av.open(str(path), options={"protocol_whitelist": "file"}) as container:
        if not container.streams.video:
            raise MediaError("Ce fichier ne contient pas d'image.")
        if container.duration and container.duration / av.time_base > MAX_VIDEO_S:
            raise too_long
        stream = container.streams.video[0]
        stream.cctx.thread_type = "AUTO"
        images: list[Image.Image] = []
        starts: list[int] = []
        origin = None
        end = 0
        for decoded in container.decode(stream):
            if decoded.width * decoded.height > MAX_PIXELS:
                raise _too_large()
            time_ms = round((decoded.time or 0.0) * 1000)
            origin = time_ms if origin is None else origin
            time_ms -= origin
            if time_ms > MAX_VIDEO_S * 1000:
                raise too_long
            length = float(decoded.duration * decoded.time_base * 1000) if decoded.duration else 0
            end = max(end, time_ms + round(length))
            if starts and time_ms // VIDEO_STEP_MS == starts[-1] // VIDEO_STEP_MS:
                continue
            picture = _reduce(decoded.to_image(), _MOTION_COVER)
            if decoded.rotation:
                picture = picture.rotate(decoded.rotation, expand=True)
            images.append(picture)
            starts.append(time_ms)
    if not images:
        raise MediaError("Cette vidéo ne contient aucune image lisible.")
    ends = [*starts[1:], max(end, starts[-1] + 1)]
    return tuple(Frame(image, stop - start) for image, start, stop in zip(images, starts, ends))
