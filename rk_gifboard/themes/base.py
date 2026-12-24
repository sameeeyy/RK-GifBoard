from typing import Protocol

from PIL import Image, ImageChops, ImageDraw

from ..media.animation import Animation, Color, Frame, load_font
from ..media.convert import SCREEN_SIZE

WIDTH, HEIGHT = SCREEN_SIZE
FRAMES = 20  # compromis : 4 min 20 d'envoi
FRAME_MS = 250


class Theme(Protocol):
    id: str
    name: str
    colors: tuple[Color, Color]

    def render(self, colors: tuple[Color, Color], text: str) -> Animation: ...


class LoopTheme:
    """Dessine chaque image pour un instant t de 0 à 1 ; t = 1 retombe exactement sur t = 0."""

    name: str

    def render(self, colors: tuple[Color, Color], text: str) -> Animation:
        images = (dither(self.draw(i / FRAMES, colors, text)) for i in range(FRAMES))
        return Animation(tuple(Frame(image, FRAME_MS) for image in images), self.name)

    def draw(self, t: float, colors: tuple[Color, Color], text: str) -> Image.Image:
        raise NotImplementedError


def mix(a: Color, b: Color, amount: float) -> Color:
    # Écrit en toutes lettres : l'éclairage l'appelle des milliers de fois par seconde.
    (red, green, blue), (red2, green2, blue2) = a, b
    return (
        round(red + (red2 - red) * amount),
        round(green + (green2 - green) * amount),
        round(blue + (blue2 - blue) * amount),
    )


def dark(color: Color, amount: float) -> Color:
    red, green, blue = color
    return round(red * amount), round(green * amount), round(blue * amount)


def _pattern() -> Image.Image:
    # L'écran n'a que 32 niveaux de rouge et de bleu : une trame fixe évite les bandes dans les dégradés.
    order = (0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5)
    tile = Image.new("RGB", (4, 4))
    tile.putdata([(v // 2, v // 4, v // 2) for v in order])
    whole = Image.new("RGB", SCREEN_SIZE)
    for x in range(0, WIDTH, 4):
        for y in range(0, HEIGHT, 4):
            whole.paste(tile, (x, y))
    return whole


_PATTERN = _pattern()


def dither(image: Image.Image) -> Image.Image:
    return ImageChops.add(image, _PATTERN)


def text_mask(text: str, largest: int = 54) -> Image.Image:
    """Texte centré, réduit jusqu'à tenir dans la largeur."""
    mask = Image.new("L", SCREEN_SIZE)
    draw = ImageDraw.Draw(mask)
    size = largest
    while size > 8 and draw.textlength(text, load_font(size)) > WIDTH - 32:
        size -= 2
    draw.text((WIDTH / 2, HEIGHT / 2), text, font=load_font(size), fill=255, anchor="mm")
    return mask
