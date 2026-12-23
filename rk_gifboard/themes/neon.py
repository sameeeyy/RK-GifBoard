from math import cos, pi

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .base import HEIGHT, SCREEN_SIZE, WIDTH, LoopTheme, dark, mix, text_mask


class Neon(LoopTheme):
    id = "neon"
    name = "Néon"
    colors = ((255, 60, 170), (50, 200, 255))

    def draw(self, t, colors, text):
        first, second = colors
        glow = 0.5 + 0.5 * cos(2 * pi * t)
        image = Image.new("RGB", SCREEN_SIZE, dark(second, 0.06))
        frame = Image.new("L", SCREEN_SIZE)
        ImageDraw.Draw(frame).rounded_rectangle((16, 16, WIDTH - 17, HEIGHT - 17), 26, outline=255, width=4)
        if text:
            sign = text_mask(text)
        else:
            sign = Image.new("L", SCREEN_SIZE)
            draw = ImageDraw.Draw(sign)
            for i in range(3):
                x = WIDTH / 2 + (i - 1) * 62
                draw.ellipse((x - 24, HEIGHT / 2 - 24, x + 24, HEIGHT / 2 + 24), outline=255, width=4)
        # Le cadre et l'enseigne brillent à tour de rôle.
        image = _light(image, frame, second, 0.35 + 0.65 * (1 - glow))
        return _light(image, sign, first, 0.35 + 0.65 * glow)


def _light(image: Image.Image, shape: Image.Image, color, power: float) -> Image.Image:
    for radius, strength in ((14, 1.3), (5, 0.9)):
        halo = shape.filter(ImageFilter.GaussianBlur(radius)).point(
            lambda v, strength=strength: min(255, round(v * strength))
        )
        layer = Image.composite(Image.new("RGB", SCREEN_SIZE, dark(color, power)), Image.new("RGB", SCREEN_SIZE), halo)
        image = ImageChops.screen(image, layer)
    core = dark(mix(color, (255, 255, 255), 0.55 * power), 0.4 + 0.6 * power)
    image.paste(core, mask=shape)
    return image
