import time

import pytest

from rk_gifboard.lighting.effects import EFFECTS
from rk_gifboard.lighting.layout import KEYS
from rk_gifboard.lighting.settings import LightSettings, Phase, render

BLACK, WHITE = (0, 0, 0), (255, 255, 255)
RAINBOW = ((255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255))

# Voisines dans le sens du mouvement : chiffres 1 à 0, puis colonne gauche du pavé numérique
ROW = (7, 13, 19, 25, 31, 37, 43, 49, 55, 61)
COLUMN = (91, 92, 93, 94)
PATHS = {"right": ROW, "left": ROW[::-1], "down": COLUMN, "up": COLUMN[::-1]}
INDEX = {key.led: i for i, key in enumerate(KEYS)}


@pytest.fixture(params=EFFECTS)
def effect(request):
    return EFFECTS[request.param]


def settings_for(effect, **changes):
    return LightSettings(**{"effect": effect.id, "colors": effect.colors, "brightness": 100} | changes)


def mean(colors):
    return sum(map(sum, colors)) / (len(colors) * 3 * 255)


def rises(levels, step=0.2):
    """Nombre de montées d'au moins `step`, chacune séparée de la suivante par une descente aussi grande."""
    count, rising, extreme = 0, False, levels[0]
    for level in levels:
        if rising:
            extreme = max(extreme, level)
            if level <= extreme - step:
                rising, extreme = False, level
        else:
            extreme = min(extreme, level)
            if level >= extreme + step:
                count, rising, extreme = count + 1, True, level
    return count


def test_catalogue():
    assert list(EFFECTS) == ["aurora", "waves", "rain", "fire", "plasma", "breathing"]
    assert [e.name for e in EFFECTS.values()] == ["Aurore", "Vagues", "Pluie", "Feu", "Plasma", "Respiration"]
    assert all(e.id == key and 2 <= len(e.colors) <= 4 for key, e in EFFECTS.items())
    assert {e.id for e in EFFECTS.values() if e.uses_direction} == {"aurora", "waves", "rain"}


def test_same_phase_gives_same_colors(effect):
    settings = settings_for(effect)
    first = render(settings, 12.34)
    render(settings, 99.0)  # un autre instant entre les deux ne laisse aucune trace
    assert render(settings, 12.34) == first


@pytest.mark.parametrize("colors", [RAINBOW[:1], RAINBOW])
@pytest.mark.parametrize("phase", [0, 0.5, 1e5])
def test_colors_are_valid(effect, colors, phase):
    image = render(settings_for(effect, colors=colors), phase)
    assert len(image) == len(KEYS) == 99
    for color in image:
        assert type(color) is tuple and len(color) == 3
        assert all(type(value) is int and 0 <= value <= 255 for value in color)


@pytest.mark.parametrize("count", [1, 4])
def test_effect_moves(effect, count):
    settings = settings_for(effect, colors=RAINBOW[:count])
    assert render(settings, 0) != render(settings, 1.0)


def test_brightness(effect):
    phases = [i / 4 for i in range(40)]
    assert all(set(render(settings_for(effect, brightness=0), p)) == {BLACK} for p in phases)
    peak = max(max(map(max, render(settings_for(effect, colors=(WHITE,), brightness=40), p))) for p in phases)
    assert 80 < peak <= 102


def test_direction_matters_only_when_announced(effect):
    left, right = (render(settings_for(effect, direction=d), 1.3) for d in ("left", "right"))
    assert (left != right) == effect.uses_direction


@pytest.mark.parametrize("direction", PATHS)
@pytest.mark.parametrize("name", ["aurora", "waves", "rain"])
def test_light_travels_in_the_chosen_direction(name, direction):
    settings = settings_for(EFFECTS[name], colors=(WHITE,), direction=direction)
    path = [INDEX[led] for led in PATHS[direction]]
    forward = backward = 0
    for i in range(200):
        before, after = render(settings, i / 5), render(settings, i / 5 + 0.1)
        for near, far in zip(path, path[1:], strict=False):
            forward += abs(after[far][0] - before[near][0])
            backward += abs(after[near][0] - before[far][0])
    assert forward < backward


def test_fire_burns_from_the_bottom():
    images = [render(settings_for(EFFECTS["fire"]), i / 5) for i in range(50)]
    bottom, top = (
        sum(mean([image[i] for i, key in enumerate(KEYS) if inside(key.cy)]) for image in images)
        for inside in (lambda y: y > 0.9, lambda y: y < 0.1)
    )
    assert bottom > 3 * top


@pytest.mark.parametrize("colors", [(WHITE, BLACK), (BLACK, WHITE)])
@pytest.mark.parametrize("direction", PATHS)
def test_no_fast_flashing(effect, colors, direction):
    clock = [0.0]
    phase = Phase(lambda: clock[0])
    phase.set_speed(100)
    settings = settings_for(effect, colors=colors, speed=100, direction=direction)
    levels = []
    for i in range(250):
        clock[0] = i / 25
        levels.append(mean(render(settings, phase.now())))
    assert rises(levels) <= 30


def test_flashes_are_counted():
    assert rises([0, 1] * 5) == 5
    assert rises([0, 0.1, 0.05, 0.15] * 5) == 0
    assert rises([0, 0.3, 0.6, 0.9]) == 1


def test_speed_change_is_continuous():
    clock = [100.0]
    phase = Phase(lambda: clock[0])
    phase.set_speed(1)
    start = phase.now()
    clock[0] += 4
    assert phase.now() - start == pytest.approx(1)  # 0,25 fois la vitesse normale
    before = phase.now()
    phase.set_speed(100)
    assert phase.now() == before
    clock[0] += 4
    assert phase.now() - before == pytest.approx(8)  # 2 fois


def test_render_is_cheap(effect):
    settings = settings_for(effect)
    start = time.perf_counter()
    for i in range(250):
        render(settings, i / 25)
    assert time.perf_counter() - start < 1


@pytest.mark.parametrize(
    "bad",
    [
        {"effect": "disparu"},
        {"colors": ()},
        {"colors": (WHITE,) * 5},
        {"speed": 0},
        {"speed": 101},
        {"brightness": -1},
        {"brightness": 101},
        {"direction": "diagonal"},
    ],
)
def test_settings_refuse_bad_values(bad):
    with pytest.raises(ValueError):
        LightSettings(**{"effect": "aurora", "colors": (WHITE,)} | bad)


def test_settings_accept_the_limits():
    for count, speed, brightness in ((1, 1, 0), (4, 100, 100)):
        LightSettings("aurora", (WHITE,) * count, speed, "up", brightness)
    assert LightSettings("aurora", (WHITE,)) == LightSettings("aurora", (WHITE,), 50, "right", 80)
