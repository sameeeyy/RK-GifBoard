"""Animations, réglages de l'éditeur et rendu final pour l'écran."""

from bisect import bisect_right
from dataclasses import dataclass, field
from itertools import accumulate
from typing import Literal

from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from .convert import SCREEN_SIZE

MAX_IMAGES = 60
MIN_DELAY_MS = 180
MAX_DELAY_MS = 0xFFFF

Crop = tuple[float, float, float, float]
Color = tuple[int, int, int]


@dataclass(frozen=True)
class Frame:
    image: Image.Image
    duration_ms: int


@dataclass(frozen=True)
class Origin:
    """GIF venu d'un service en ligne : on peut le retrouver, mais pas en garder une copie."""

    provider: str
    id: str


@dataclass(frozen=True)
class Animation:
    frames: tuple[Frame, ...]
    name: str
    origin: Origin | None = None

    @property
    def duration_ms(self) -> int:
        return sum(f.duration_ms for f in self.frames)


@dataclass(frozen=True)
class TextLayer:
    text: str
    color: Color = (255, 255, 255)
    size: int = 28
    position: Literal["top", "middle", "bottom"] = "bottom"


@dataclass(frozen=True)
class ColorAdjust:
    """1.0 laisse l'image inchangée."""

    brightness: float = 1.0
    contrast: float = 1.0
    saturation: float = 1.0


@dataclass(frozen=True)
class Edit:
    crop: Crop | None = None  # fractions de l'image source ; None : image entière
    start_ms: int = 0
    end_ms: int | None = None
    speed: float = 1.0
    text: TextLayer | None = None
    color: ColorAdjust = field(default_factory=ColorAdjust)
    max_frames: int = MAX_IMAGES


@dataclass(frozen=True)
class RenderedClip:
    images: tuple[Image.Image, ...]
    delay_ms: int
    dropped: int
    sources: tuple[int, ...]  # numéro d'origine de chaque image


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype("segoeuib.ttf", size)
    except OSError:
        return ImageFont.load_default(size)


def _whole(size: tuple[int, int]) -> tuple[float, float]:
    """Largeur et hauteur du cadre qui contient toute l'image, en fractions de celle-ci."""
    ratio = (SCREEN_SIZE[0] / SCREEN_SIZE[1]) / (size[0] / size[1])
    return max(1.0, ratio), max(1.0, 1 / ratio)


def fill_zoom(size: tuple[int, int]) -> float:
    """Plus petit zoom qui remplit tout l'écran."""
    return max(_whole(size))


def crop_for(size: tuple[int, int], zoom: float = 1.0, x: float = 0.5, y: float = 0.5) -> Crop:
    """Cadre aux proportions de l'écran, au plus près de (x, y). Zoom 1 : image entière, avec des bandes si besoin."""

    def side(length: float, center: float) -> tuple[float, float]:
        if length >= 1:
            return (1 - length) / 2, (1 + length) / 2
        low = min(max(center - length / 2, 0.0), 1.0 - length)
        return low, low + length

    width, height = (length / max(1.0, zoom) for length in _whole(size))
    (left, right), (top, bottom) = side(width, x), side(height, y)
    return left, top, right, bottom


def render(animation: Animation, edit: Edit) -> RenderedClip:
    indexes, delay, dropped = _choose_frames(animation, edit)
    # Une image source affichée plusieurs fois n'est préparée qu'une fois.
    ready = {i: _picture(animation.frames[i].image, edit) for i in set(indexes)}
    return RenderedClip(tuple(ready[i] for i in indexes), delay, dropped, tuple(indexes))


def still(animation: Animation, edit: Edit, index: int) -> Image.Image:
    """Une seule image source avec les réglages, même hors de la partie gardée."""
    return _picture(animation.frames[index].image, edit)


def _choose_frames(animation: Animation, edit: Edit) -> tuple[list[int], int, int]:
    durations = [f.duration_ms for f in animation.frames]
    total = sum(durations)
    start, end = edit.start_ms, total if edit.end_ms is None else min(edit.end_ms, total)
    if not 0 <= start < end:
        raise ValueError("la fin doit être après le début")
    if edit.speed <= 0:
        raise ValueError("vitesse nulle ou négative")
    if not 1 <= edit.max_frames <= MAX_IMAGES:
        raise ValueError(f"nombre d'images hors limites : {edit.max_frames}")

    ends = list(accumulate(durations))
    first, last = bisect_right(ends, start), bisect_right(ends, end - 1)
    available = last - first + 1
    length = (end - start) / edit.speed
    visible = {
        round((min(ends[i], end) - max(ends[i] - durations[i], start)) / edit.speed) for i in range(first, last + 1)
    }
    if available == 1:
        count = 1
    elif len(visible) == 1 and min(visible) >= MIN_DELAY_MS and available <= edit.max_frames:
        # Rythme régulier et assez lent : les images d'origine suffisent, sans doublons à envoyer.
        count = available
    else:
        count = max(1, min(edit.max_frames, int(length // MIN_DELAY_MS)))

    indexes = [bisect_right(ends, start + i * (end - start) / count) for i in range(count)]
    delay = min(max(round(length / count), MIN_DELAY_MS), MAX_DELAY_MS)
    return indexes, delay, available - len(set(indexes))


def _picture(source: Image.Image, edit: Edit) -> Image.Image:
    width, height = source.size
    left, top, right, bottom = edit.crop or crop_for(source.size)
    box = (left * width, top * height, right * width, bottom * height)
    inside = (max(box[0], 0), max(box[1], 0), min(box[2], width), min(box[3], height))
    if inside[0] >= inside[2] or inside[1] >= inside[3]:
        raise ValueError("cadre hors de l'image")
    ratio = (box[2] - box[0]) / (box[3] - box[1]) / (SCREEN_SIZE[0] / SCREEN_SIZE[1])
    if not 0.99 < ratio < 1.01:
        raise ValueError("le cadre n'a pas les proportions de l'écran")
    # Place de l'image sur l'écran ; le reste est noir.
    scale_x, scale_y = SCREEN_SIZE[0] / (box[2] - box[0]), SCREEN_SIZE[1] / (box[3] - box[1])
    place = (
        round((inside[0] - box[0]) * scale_x),
        round((inside[1] - box[1]) * scale_y),
        round((inside[2] - box[0]) * scale_x),
        round((inside[3] - box[1]) * scale_y),
    )
    size = max(1, place[2] - place[0]), max(1, place[3] - place[1])
    picture = source.convert("RGB").resize(size, Image.Resampling.LANCZOS, box=inside)
    image = Image.new("RGB", SCREEN_SIZE)
    image.paste(picture, place[:2])

    adjustments = (
        (ImageEnhance.Brightness, edit.color.brightness),
        (ImageEnhance.Contrast, edit.color.contrast),
        (ImageEnhance.Color, edit.color.saturation),
    )
    for enhancer, factor in adjustments:
        if factor != 1.0:
            image = enhancer(image).enhance(factor)
    if edit.text and edit.text.text:
        _draw_text(image, edit.text)
    return image


def _draw_text(image: Image.Image, layer: TextLayer) -> None:
    y, anchor = {"top": (8, "ma"), "middle": (86, "mm"), "bottom": (164, "md")}[layer.position]
    # Contour sombre : le texte reste lisible sur tous les fonds.
    ImageDraw.Draw(image).text(
        (160, y),
        layer.text,
        font=load_font(layer.size),
        fill=layer.color,
        anchor=anchor,
        stroke_width=2,
        stroke_fill="black",
    )
