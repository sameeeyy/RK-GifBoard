from math import cos, pi, sin
from random import Random

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .base import HEIGHT, SCREEN_SIZE, WIDTH, LoopTheme, dark, mix, text_mask

_COUNT = 46


class Particles(LoopTheme):
    id = "particles"
    name = "Particules"
    colors = ((255, 196, 92), (70, 60, 150))

    def draw(self, t, colors, text):
        light, night = colors
        # Dégradé vertical, plus clair en bas.
        sky = Image.linear_gradient("L").resize(SCREEN_SIZE)
        image = Image.composite(
            Image.new("RGB", SCREEN_SIZE, dark(night, 0.75)), Image.new("RGB", SCREEN_SIZE, dark(night, 0.12)), sky
        )
        dots = Image.new("RGB", SCREEN_SIZE)
        draw = ImageDraw.Draw(dots)
        random = Random(98)  # noqa: S311 - toujours le même tirage : les images successives se suivent
        for _ in range(_COUNT):
            x, y = random.uniform(0, WIDTH), random.uniform(0, HEIGHT)
            radius, phase = random.uniform(1.2, 4.2), random.uniform(0, 1)
            sway, rise = random.uniform(4, 14), random.uniform(6, 18)
            turn = 2 * pi * (t + phase)
            x += sway * sin(turn)
            y += rise * cos(turn)
            power = 0.25 + 0.75 * (0.5 + 0.5 * sin(turn + phase * 5))
            color = dark(mix(light, (255, 255, 255), 0.25), power)
            draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)
        image = ImageChops.screen(image, dots.filter(ImageFilter.GaussianBlur(5)))
        image = ImageChops.screen(image, dots.filter(ImageFilter.GaussianBlur(0.7)))
        if text:
            image.paste((255, 255, 255), mask=text_mask(text))
        return image
