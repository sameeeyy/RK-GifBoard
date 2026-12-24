import pytest

from rk_gifboard.lighting.layout import KEYS
from rk_gifboard.lighting.settings import PAINTED, LightSettings, render

WHITE = (255, 255, 255)
PAINTING = tuple((n, 200, 0) for n in range(len(KEYS)))


def painted(keys=PAINTING, **changes):
    return LightSettings(PAINTED, (WHITE,), keys=keys, **changes)


def test_painting_is_rendered_key_by_key_and_dimmed():
    settings = painted(brightness=50)
    assert render(settings, 0) == render(settings, 12.3) == [(round(n / 2), 100, 0) for n in range(99)]
    assert render(painted(brightness=100), 0) == list(PAINTING)
    assert settings.still
    assert not LightSettings("aurora", (WHITE,)).still


def test_painting_from_lists_is_kept_as_tuples():
    assert painted([list(color) for color in PAINTING]) == painted()


@pytest.mark.parametrize(
    "keys",
    [(), PAINTING[:98], (*PAINTING, WHITE), (*PAINTING[:98], (0, 0, 256)), (*PAINTING[:98], None), None, 99],
    ids=["vide", "98", "100", "hors-limites", "trou", "null", "nombre"],
)
def test_painting_must_have_99_valid_colours(keys):
    with pytest.raises(ValueError):
        painted(keys)


def test_an_ambience_takes_no_painting():
    with pytest.raises(ValueError):
        LightSettings("aurora", (WHITE,), keys=PAINTING)
