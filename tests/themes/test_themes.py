from functools import cache
from itertools import pairwise

import pytest
from PIL import ImageChops, ImageStat

from rk_gifboard.themes import THEMES


@cache
def render(theme, colors, text):
    return theme.render(colors, text)


def difference(a, b):
    return sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 3


def test_there_are_four_distinct_themes():
    assert len({t.id for t in THEMES}) == len({t.name for t in THEMES}) == 4


@pytest.mark.parametrize("theme", THEMES, ids=lambda t: t.id)
@pytest.mark.parametrize("text", ["", "Bonjour"])
def test_loop_fits_the_screen_and_joins_smoothly(theme, text):
    animation = render(theme, theme.colors, text)
    images = [f.image for f in animation.frames]
    assert 2 <= len(images) <= 60
    assert all(i.size == (320, 172) and i.mode == "RGB" for i in images)
    assert all(f.duration_ms >= 180 for f in animation.frames)
    steps = [difference(a, b) for a, b in pairwise(images)]
    assert min(steps) > 0
    assert difference(images[-1], images[0]) <= 2 * sum(steps) / len(steps)


@pytest.mark.parametrize("theme", THEMES, ids=lambda t: t.id)
def test_colours_and_text_change_the_picture(theme):
    base = render(theme, theme.colors, "").frames[0].image
    assert difference(base, theme.render(((255, 0, 0), (0, 255, 0)), "").frames[0].image) > 1
    assert difference(base, render(theme, theme.colors, "Bonjour").frames[0].image) > 0.5
    assert difference(base, theme.render(theme.colors, "").frames[0].image) == 0


@pytest.mark.parametrize("theme", THEMES, ids=lambda t: t.id)
def test_very_long_text_does_not_fail(theme):
    theme.render(theme.colors, "W" * 60)
