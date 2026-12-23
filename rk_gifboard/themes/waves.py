from math import pi, sin

from PIL import Image, ImageDraw

from .base import HEIGHT, SCREEN_SIZE, WIDTH, LoopTheme, dark, mix, text_mask

_LAYERS = 5


class Waves(LoopTheme):
    id = "waves"
    name = "Vagues"
    colors = ((255, 150, 110), (60, 60, 170))

    def draw(self, t, colors, text):
        top, bottom = colors
        scale = 2  # dessiné en double pour des bords lisses
        image = Image.new("RGB", (WIDTH * scale, HEIGHT * scale), mix(top, (255, 255, 255), 0.25))
        draw = ImageDraw.Draw(image)
        for layer in range(_LAYERS):
            depth = (layer + 1) / _LAYERS
            base = 34 + 27 * layer
            # Un nombre entier de tours par boucle : la dernière image rejoint la première.
            direction = 1 if layer % 2 else -1
            points = [
                (
                    x * scale,
                    scale
                    * (
                        base
                        + 9 * sin(2 * pi * (x / (150 + 35 * layer) + direction * t) + layer * 1.7)
                        + 4 * sin(2 * pi * (x / 90 - direction * t) + layer)
                    ),
                )
                for x in range(0, WIDTH + 4, 4)
            ]
            color = dark(mix(top, bottom, depth), 1 - 0.35 * depth)
            draw.polygon([*points, (WIDTH * scale, HEIGHT * scale), (0, HEIGHT * scale)], fill=color)
        image = image.resize(SCREEN_SIZE, Image.Resampling.LANCZOS)
        if text:
            image.paste((255, 255, 255), mask=text_mask(text))
        return image
