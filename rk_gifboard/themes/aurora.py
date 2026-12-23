from math import cos, pi, sin

from PIL import Image, ImageDraw, ImageFilter

from .base import SCREEN_SIZE, LoopTheme, dark, mix, text_mask


class Aurora(LoopTheme):
    id = "aurora"
    name = "Aurore"
    colors = ((38, 220, 170), (120, 70, 230))

    def draw(self, t, colors, text):
        first, second = colors
        turn = 2 * pi * t
        # Dessiné en petit puis agrandi : le flou devient très doux et rapide à calculer.
        small = Image.new("RGB", (80, 43), dark(second, 0.18))
        draw = ImageDraw.Draw(small)
        blobs = (
            (dark(second, 0.85), 18 + 9 * cos(turn), 30 + 6 * sin(turn), 26, 15),
            (dark(first, 0.9), 46 + 13 * sin(turn), 14 + 7 * cos(turn), 24, 9),
            (mix(first, second, 0.5), 66 + 8 * cos(turn + 2), 32 + 7 * sin(turn + 2), 18, 13),
        )
        for color, x, y, rx, ry in blobs:
            draw.ellipse((x - rx, y - ry, x + rx, y + ry), fill=color)
        image = small.filter(ImageFilter.GaussianBlur(8)).resize(SCREEN_SIZE, Image.Resampling.BICUBIC)
        if text:
            image.paste((255, 255, 255), mask=text_mask(text))
        return image
