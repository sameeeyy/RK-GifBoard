"""Image de test : fond sombre, titre, carrés rouge, vert et bleu légendés."""

from PIL import Image, ImageDraw, ImageFont

from .media.convert import SCREEN_SIZE

_SQUARES = [("Rouge", (255, 0, 0)), ("Vert", (0, 255, 0)), ("Bleu", (0, 0, 255))]


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype("segoeui.ttf", size)
    except OSError:
        return ImageFont.load_default(size)


def test_card(index: int = 0, count: int = 1) -> Image.Image:
    """Avec plusieurs images, un numéro et un curseur permettent de vérifier l'ordre et la vitesse."""
    image = Image.new("RGB", SCREEN_SIZE, (16, 18, 28))
    draw = ImageDraw.Draw(image)
    draw.text((160, 24), "RK GifBoard", font=_font(30), fill="white", anchor="mm")
    for i, (label, color) in enumerate(_SQUARES):
        left = 35 + i * 90
        draw.rectangle((left, 56, left + 69, 125), fill=color)
        draw.text((left + 35, 139), label, font=_font(15), fill="white", anchor="mm")
    if count > 1:
        draw.text((312, 10), f"{index + 1}/{count}", font=_font(14), fill="white", anchor="rm")
        x = round(index * 300 / (count - 1))
        draw.rectangle((x, 160, x + 19, 167), fill="white")
    return image


test_card.__test__ = False  # ce n'est pas un test pytest
