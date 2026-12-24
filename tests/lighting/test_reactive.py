import time
from math import hypot
from statistics import fmean
from threading import Thread

import pytest

from rk_gifboard.lighting.effects.base import POINTS, chance
from rk_gifboard.lighting.layout import KEYS
from rk_gifboard.lighting.reactive import LIFE, MAX_HITS, Hit, Ripples, draw_waves
from rk_gifboard.lighting.settings import PAINTED, REACTIVE, Layer, LightSettings, Phase, render
from tests.lighting.test_effects import BLACK, BLUE, RATE, RED, WHITE, luminance, red_only, too_fast

GREEN = (0, 255, 0)
DARK = [BLACK] * len(KEYS)
G = next(i for i, key in enumerate(KEYS) if key.led == 33)  # au milieu des lettres
ESC = 0
FAR = max(range(len(KEYS)), key=lambda i: POINTS[i][0])
FRAME = 0.04 * 2  # une image du clavier à la vitesse maximale
PAINTING = tuple((n, 200, 0) for n in range(len(KEYS)))


def distance(a, b):
    return hypot(POINTS[a][0] - POINTS[b][0], POINTS[a][1] - POINTS[b][1])


def reactive(**changes):
    return LightSettings(**{"effect": REACTIVE, "colors": (WHITE,), "brightness": 100} | changes)


def wave(phase, key=G, size=50, ground=DARK, colors=(WHITE,)):
    return draw_waves(ground, [Hit(key, 0.0, 0)], phase, colors, size)


def ripples_at(phase=0.0):
    clock = [phase]
    time_line = Phase(lambda: clock[0])
    time_line.set_speed(100)
    return Ripples(time_line), clock


# --- L'onde ---


@pytest.mark.parametrize("size", [1, 50, 100])
def test_struck_key_lights_at_once(size):
    image = wave(0.0, size=size)
    assert image[G] == WHITE
    assert min(wave(FRAME, size=size)[G]) > 128  # la première image peut suivre la frappe de 40 ms


@pytest.mark.parametrize("size", [1, 50, 100])
def test_wave_travels_outwards_and_ends(size):
    images = [wave(LIFE * i / 200, key=ESC, size=size) for i in range(201)]
    peaks = {}
    for key in range(len(KEYS)):
        levels = [image[key][0] for image in images]
        if max(levels) > 10:
            peaks[key] = levels.index(max(levels))
    near_first = sorted(peaks, key=lambda key: distance(ESC, key))
    times = [peaks[key] for key in near_first]
    assert near_first[0] == ESC and times[0] == 0
    assert len(times) > 2 and times[-1] > 5
    # Au même éloignement ou presque, les sommets tombent ensemble : on ne compare que des touches bien séparées.
    for near in near_first:
        for far in near_first:
            if distance(ESC, far) > distance(ESC, near) + 0.1:
                assert peaks[near] < peaks[far]
    assert images[-1] == DARK
    assert max(map(max, images[-2])) < 10  # fin sans coupure
    assert wave(LIFE + 1, key=ESC, size=size) == DARK


def test_light_is_strongest_at_the_front():
    image = wave(0.4 * LIFE, key=ESC, size=100)
    row = sorted((key for key in range(len(KEYS)) if KEYS[key].cy < 0.02), key=lambda key: KEYS[key].cx)
    levels = [image[key][0] for key in row]
    front = levels.index(max(levels))
    assert 0 < front < len(row) - 1
    assert levels[: front + 1] == sorted(levels[: front + 1]) and levels[-1] == 0


def test_size_sets_the_reach():
    def reach(size, key):
        images = [wave(LIFE * i / 50, key, size) for i in range(50)]
        return max(distance(key, far) for far in range(len(KEYS)) if max(image[far][0] for image in images) > 40)

    reaches = [reach(size, ESC) for size in (1, 25, 50, 75, 100)]
    assert reaches == sorted(set(reaches))
    assert 0.17 < reach(1, G) < 0.3  # les voisines, pas les suivantes
    assert reaches[-1] > 2.8  # sur 3,5


def test_colours_take_turns():
    colors = (RED, GREEN, BLUE)
    for number in range(7):
        assert draw_waves(DARK, [Hit(G, 0.0, number)], 0.0, colors, 1)[G] == colors[number % 3]
    ripples, _ = ripples_at()
    for key in (3, 3, 5):
        ripples.hit(key)
    first, second, third = (hit.number for hit in ripples.current())
    assert (second - first, third - second) == (1, 1)


def test_overlapping_waves_take_the_strongest_and_never_add_up():
    one, other = Hit(G, 0.0, 0), Hit(G + 1, 0.0, 1)
    both = draw_waves(DARK, [one, other], 0.2, (RED, BLUE), 1)
    alone = [draw_waves(DARK, [hit], 0.2, (RED, BLUE), 1) for hit in (one, other)]
    assert all(color in choices for color, *choices in zip(both, *alone, strict=True))
    assert both[G] == alone[0][G] and both[G + 1] == alone[1][G + 1]


def test_an_old_wave_fades_before_it_is_dropped():
    """La 17e frappe chasse la première : son onde doit déjà être presque éteinte."""
    crowd = [Hit(FAR, 0.0, n) for n in range(MAX_HITS - 1)]
    image = draw_waves(DARK, [Hit(ESC, 0.0, 0), *crowd], 0.0, (WHITE,), 1)
    assert max(image[ESC]) < 40


# --- Le fond ---


@pytest.mark.parametrize(
    "ground, keys",
    [(None, ()), (Layer(PAINTED, (WHITE,), "right"), PAINTING), (Layer("aurora", (RED, BLUE), "left"), ())],
    ids=["noir", "touches", "aurore"],
)
def test_ground_shows_through(ground, keys):
    settings = reactive(ground=ground, keys=keys, size=1, brightness=60)
    if ground is None:
        expected = DARK
    else:
        expected = render(LightSettings(ground.effect, ground.colors, 50, ground.direction, 60, keys), 7.0)
    assert render(settings, 7.0) == render(settings, 7.0, [Hit(G, 7.0 - LIFE, 0)]) == expected
    image = render(settings, 7.0, [Hit(G, 7.0, 0)])
    assert image[G] == (153, 153, 153)
    assert all(image[key] == expected[key] for key in range(len(KEYS)) if distance(key, G) > 0.5)


def test_ambiences_ignore_hits():
    settings = LightSettings("aurora", (RED, BLUE))
    assert render(settings, 1.0, [Hit(G, 1.0, 0)]) == render(settings, 1.0)


# --- La mémoire des frappes ---


def test_hits_are_forgotten():
    ripples, clock = ripples_at()
    ripples.hit(G)
    ripples.hit(ESC)
    assert [hit.index for hit in ripples.current()] == [G, ESC]
    clock[0] += LIFE / 2 + 0.001  # vitesse maximale : deux fois plus vite
    assert ripples.current() == ()
    assert not any(ripples.__dict__["_hits"])


def test_an_old_hit_is_forgotten_even_when_nobody_draws():
    ripples, clock = ripples_at()
    ripples.hit(G)
    clock[0] += LIFE
    ripples.hit(ESC)
    assert [hit.index for hit in ripples._hits] == [ESC]


def test_clear():
    ripples, _ = ripples_at()
    ripples.hit(G)
    ripples.clear()
    assert ripples.current() == ()


def test_at_most_16_hits():
    ripples, _ = ripples_at()
    for key in range(40):
        ripples.hit(key)
    assert [hit.index for hit in ripples.current()] == list(range(24, 40))


def test_a_hit_never_shows_in_a_text():
    ripples, _ = ripples_at(4321.5)
    ripples.hit(77)
    assert not any(secret in repr(ripples.current()) + repr(ripples) for secret in ("index", "born", "number", "4321"))


def test_speed_change_does_not_move_a_wave():
    clock = [0.0]
    phase = Phase(lambda: clock[0])
    ripples = Ripples(phase)
    settings = reactive()
    ripples.hit(G)
    clock[0] += 0.5
    before = render(settings, phase.now(), ripples.current())
    phase.set_speed(100)
    assert render(settings, phase.now(), ripples.current()) == before != DARK


def test_hit_and_render_from_two_threads():
    ripples = Ripples(Phase())
    settings, errors, done = reactive(size=100), [], []

    def draw():
        try:
            while not done:
                hits = ripples.current()
                assert len(hits) <= MAX_HITS
                render(settings, ripples._phase.now(), hits)
        except Exception as error:
            errors.append(error)

    threads = [Thread(target=draw) for _ in range(2)]
    for thread in threads:
        thread.start()
    for n in range(20_000):
        ripples.hit(n % len(KEYS))
        if n % 1000 == 0:
            ripples.clear()
    done.append(True)
    for thread in threads:
        thread.join(10)
    assert errors == []


# --- Confort et coût ---


def typed(settings, strikes, seconds=10):
    """Images à la vitesse maximale, RATE par seconde ; `strikes` donne (instant, touche)."""
    ripples, clock = ripples_at()
    waiting = sorted(strikes)
    images = []
    for i in range(seconds * RATE):
        while waiting and waiting[0][0] <= i / RATE:
            clock[0], key = waiting.pop(0)
            ripples.hit(key)
        clock[0] = i / RATE
        images.append(render(settings, ripples._phase.now(), ripples.current()))
    return images


def flashes(images, measure=luminance):
    return too_fast([fmean(map(measure, image)) for image in images], 0.2)


@pytest.mark.parametrize("size", [1, 50, 100])
def test_fast_typing_never_flashes_the_keyboard(size):
    strikes = [(n / 15, int(chance(size, n) * 98.9)) for n in range(150)]
    assert not flashes(typed(reactive(size=size), strikes))


HALVES = tuple(WHITE if key.cx < 0.5 else BLACK for key in KEYS)


@pytest.mark.parametrize(
    "colors, keys",
    [((WHITE,), ()), ((BLACK,), (WHITE,) * 99), ((WHITE, BLACK), (GREEN,) * 99), ((WHITE, BLACK), HALVES)],
    ids=["blanc-sur-noir", "noir-sur-blanc", "noir-et-blanc-sur-vert", "noir-et-blanc-sur-moities"],
)
@pytest.mark.parametrize("rate", [4, 6])
def test_chords_in_rhythm_never_flash_the_keyboard(colors, keys, rate):
    """Le pire cas : plusieurs touches frappées ensemble, à un rythme qui laisse l'onde s'éteindre entre deux."""
    ground = Layer(PAINTED, (WHITE,), "right") if keys else None
    settings = reactive(size=100, colors=colors, ground=ground, keys=keys)
    chord = [next(i for i, key in enumerate(KEYS) if key.led == led) for led in (13, 26, 39, 52, 60, 87)]
    strikes = [(beat / rate, key) for beat in range(4 * rate) for key in chord[beat % 2 :: 2]]
    assert not flashes(typed(settings, strikes, seconds=4))


def test_red_and_blue_waves_never_flash_the_keyboard():
    strikes = [(n / 6, G) for n in range(24)]
    assert not flashes(typed(reactive(size=100, colors=(RED, BLUE)), strikes, seconds=4), red_only)


def test_a_full_board_is_cheap():
    settings = reactive(size=100, ground=Layer("aurora", (RED, BLUE), "right"))
    hits = [Hit(6 * n, n / 100, n) for n in range(MAX_HITS)]
    start = time.perf_counter()
    for i in range(100):
        render(settings, 0.2 + i / 200, hits)
    assert time.perf_counter() - start < 0.8  # large : visé 2 ms par image, et les tests tournent en parallèle
