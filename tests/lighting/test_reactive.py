import time
from itertools import pairwise
from math import ceil, hypot
from statistics import fmean
from threading import Thread

import pytest

from rk_gifboard.lighting.effects.base import POINTS, chance
from rk_gifboard.lighting.layout import KEYS
from rk_gifboard.lighting.reactive import LIFE, MAX_HITS, Hit, Ripples, draw_waves
from rk_gifboard.lighting.settings import PAINTED, REACTIVE, Layer, LightSettings, Phase, render
from tests.lighting.test_effects import (
    BLACK,
    BLUE,
    RATE,
    RED,
    WHITE,
    luminance,
    red_only,
    too_fast,
    worst_share,
)

GREEN = (0, 255, 0)
DARK = [BLACK] * len(KEYS)
G = next(i for i, key in enumerate(KEYS) if key.led == 33)  # au milieu des lettres
ESC = 0
FAR = max(range(len(KEYS)), key=lambda i: POINTS[i][0])
WORST = 34  # celle dont l'onde fait clignoter le plus de touches, sur les 99 essayées
FRAME = 0.04 * 2  # une image du clavier à la vitesse maximale
PAINTING = tuple((n, 200, 0) for n in range(len(KEYS)))


def distance(a, b):
    return hypot(POINTS[a][0] - POINTS[b][0], POINTS[a][1] - POINTS[b][1])


def reactive(**changes):
    return LightSettings(**{"effect": REACTIVE, "colors": (WHITE,), "brightness": 100} | changes)


def wave(phase, key=G, size=50, ground=DARK, colors=(WHITE,)):
    return draw_waves(ground, [Hit(key, 0.0, 0)], phase, colors, size)


def ripples_at(phase=0.0, speed=100):
    clock = [phase]
    time_line = Phase(lambda: clock[0])
    time_line.set_speed(speed)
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
    levels = [image[key][0] for key in row[1:]]  # sans la touche frappée, qui garde son éclat
    front = levels.index(max(levels))
    assert 0 < front < len(levels) - 1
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


def light(color):
    return sum(value * value for value in color)


def test_overlapping_waves_mix_their_colours_and_never_add_up():
    one, other = Hit(G, 0.0, 0), Hit(G + 1, 0.0, 1)
    both = draw_waves(DARK, [one, other], 0.2, (RED, BLUE), 1)
    alone = [draw_waves(DARK, [hit], 0.2, (RED, BLUE), 1) for hit in (one, other)]
    for mixed, *parts in zip(both, *alone, strict=True):
        assert light(mixed) <= max(map(light, parts)) * 1.03 + 30  # l'arrondi, rien de plus
    met = [key for key in range(len(KEYS)) if min(max(alone[0][key]), max(alone[1][key])) > 40]
    assert met and all(both[key][0] > 0 and both[key][2] > 0 for key in met)
    assert both[G][0] > both[G][2] and both[G + 1][2] > both[G + 1][0]  # chacune domine sur sa touche


def test_two_equal_waves_give_an_even_mix():
    image = draw_waves(DARK, [Hit(G, 0.0, 0), Hit(G, 0.0, 1)], 0.1, (RED, BLUE), 50)
    assert all(abs(red - blue) <= 12 for red, _, blue in image)
    assert image[G][0] > 100


def test_the_mix_never_jumps_between_two_images():
    """Deux ondes qui se croisent : une touche glisse d'une couleur à l'autre au lieu de basculer."""
    hits = [Hit(G, 0.0, 0), Hit(G + 4, 0.0, 1)]
    images = [draw_waves(DARK, hits, i / 200, (RED, BLUE), 50) for i in range(4, 200)]
    steps = [
        max(abs(a - b) for a, b in zip(before[key], after[key], strict=True))
        for before, after in pairwise(images)
        for key in range(len(KEYS))
    ]
    assert max(steps) < 40


def test_an_old_wave_fades_before_it_is_dropped():
    """La 17e frappe chasse la première : son onde doit déjà être presque éteinte."""
    crowd = [Hit(FAR, 0.0, n) for n in range(MAX_HITS - 1)]
    image = draw_waves(DARK, [Hit(ESC, 0.0, 0), *crowd], 0.0, (WHITE,), 1)
    assert max(image[ESC]) < 40


@pytest.mark.parametrize("size, first, later", [(1, 5, 25), (50, 5, 48), (100, 5, 60)])
def test_only_the_struck_key_lights_suddenly(size, first, later):
    """Images à 25/s, vitesse normale, celle d'avant la frappe comprise."""
    images = [DARK] + [wave(i * 0.04 * 0.707, size=size) for i in range(60)]
    jumps = [
        max(abs(after[key][0] - before[key][0]) for key in range(len(KEYS)) if key != G)
        for before, after in pairwise(images)
    ]
    assert jumps[0] <= first and max(jumps) <= later


# --- Le fond ---


@pytest.mark.parametrize(
    "ground, keys",
    [(None, ()), (Layer(PAINTED, (WHITE,), "right"), PAINTING), (Layer("aurora", (RED, BLUE), "left"), ())],
    ids=["noir", "touches", "aurore"],
)
def test_ground_shows_through(ground, keys):
    settings = reactive(ground=ground, keys=keys, size=1, brightness=60, ground_brightness=60)
    if ground is None:
        expected = DARK
    else:
        expected = render(LightSettings(ground.effect, ground.colors, 50, ground.direction, 60, keys), 7.0)
    assert render(settings, 7.0) == render(settings, 7.0, [Hit(G, 7.0 - LIFE, 0)]) == expected
    image = render(settings, 7.0, [Hit(G, 7.0, 0)])
    assert image[G] == (153, 153, 153)
    assert all(image[key] == expected[key] for key in range(len(KEYS)) if distance(key, G) > 0.5)


@pytest.mark.parametrize("waves, below", [(100, 20), (30, 90), (60, 60), (0, 50), (50, 0), (0, 0)])
def test_waves_and_ground_have_their_own_brightness(waves, below):
    ground = Layer(PAINTED, (WHITE,), "right")
    settings = reactive(ground=ground, keys=(GREEN,) * 99, size=1, brightness=waves, ground_brightness=below)
    image = render(settings, 7.0, [Hit(G, 7.0, 0)])
    level = round(255 * below / 100)
    assert render(settings, 7.0) == [(0, level, 0)] * 99
    assert image[ESC] == (0, level, 0)
    struck = (round(2.55 * waves),) * 3 if waves else (0, level, 0)  # à 0, pas d'onde, donc rien n'assombrit le fond
    assert max(abs(a - b) for a, b in zip(image[G], struck, strict=True)) <= 1


def test_bright_waves_on_a_dim_ground_never_pulse():
    settings = reactive(size=100, speed=100, ground=Layer("aurora", (GREEN, WHITE), "right"), ground_brightness=20)
    for strikes in (one_key(4), one_key(5), random_keys(15)):
        assert not flashes(typed(settings, strikes, seconds=4), step=0.1)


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


@pytest.mark.parametrize("index", [-1, len(KEYS), 10**6])
def test_a_position_outside_the_keyboard_is_ignored(index, caplog):
    ripples, _ = ripples_at()
    ripples.hit(index)
    assert ripples.current() == ()
    assert caplog.text == ""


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
    """RATE images par seconde ; `strikes` donne (instant, touche)."""
    ripples, clock = ripples_at(speed=settings.speed)
    waiting = sorted(strikes)
    images = []
    for i in range(seconds * RATE):
        while waiting and waiting[0][0] <= i / RATE:
            clock[0], key = waiting.pop(0)
            ripples.hit(key)
        clock[0] = i / RATE
        images.append(render(settings, ripples._phase.now(), ripples.current()))
    return images


def flashes(images, measure=luminance, step=0.2):
    return too_fast([fmean(map(measure, image)) for image in images], step)


def one_key(rate, seconds=4):
    return [(n / rate, G) for n in range(int(seconds * rate))]


def random_keys(rate, seconds=4):
    return [(n / rate, int(chance(1, n) * 98.9)) for n in range(int(seconds * rate))]


PALETTES = {"blanc": (WHITE,), "vert": (GREEN,), "rouge-bleu": (RED, BLUE)}


@pytest.mark.parametrize("colors", PALETTES.values(), ids=PALETTES)
@pytest.mark.parametrize("speed", [50, 85, 100])
@pytest.mark.parametrize("size", [1, 50, 75, 100])
def test_typing_never_makes_the_keyboard_pulse(size, speed, colors):
    """Compté dès 0,1, la moitié d'un clignotement : une pulsation régulière gêne avant d'en être un."""
    settings = reactive(size=size, speed=speed, colors=colors)
    for strikes in (*map(one_key, (3.5, 4, 4.5, 5, 8)), *map(random_keys, (8, 15))):
        images = typed(settings, strikes, seconds=4)
        assert not flashes(images, step=0.1)
        assert not flashes(images, red_only, step=0.1)


@pytest.mark.parametrize("colors", PALETTES.values(), ids=PALETTES)
@pytest.mark.parametrize("size", [1, 25, 50, 75, 100])
def test_few_keys_flicker_at_normal_speed(size, colors):
    """Jusqu'à 4 frappes par seconde ; au-delà, c'est la frappe elle-même qui donne le rythme."""
    settings = reactive(size=size, speed=50, colors=colors)
    for strikes in ([(n / 4, key) for n in range(16)] for key in (ESC, G, FAR, WORST)):
        assert worst_share(typed(settings, strikes, seconds=4), luminance) <= 0.25
    assert worst_share(typed(settings, random_keys(4), seconds=4), luminance) <= 0.25


@pytest.mark.parametrize("size", [1, 50, 100])
@pytest.mark.parametrize("rate", [4, 8])
def test_each_strike_lights_its_key_as_much(size, rate):
    settings = reactive(size=size, speed=100)
    strikes = random_keys(rate)
    images = typed(settings, strikes, seconds=4)
    firsts = [images[ceil(moment * RATE) + 1][key][0] for moment, key in strikes]  # 20 à 40 ms après la frappe
    assert min(firsts) > 215 and max(firsts) - min(firsts) < 25


@pytest.mark.parametrize("size, edge", [(50, 0.35), (100, 0.6)])  # le bord s'élargit avec l'onde
def test_a_hit_reads_as_a_ring(size, edge):
    """À mi-parcours, la touche frappée mise à part, l'anneau est plus clair que l'intérieur et que l'extérieur."""
    image = wave(0.5 * LIFE, size=size)
    levels = {key: image[key][0] for key in range(len(KEYS)) if key != G}
    front = distance(G, max(levels, key=levels.get))
    inside = [level for key, level in levels.items() if distance(G, key) < front / 2]
    outside = [level for key, level in levels.items() if distance(G, key) > front + edge]
    assert max(levels.values()) > 50
    assert max(levels.values()) > 1.8 * fmean(inside) and max(outside, default=0) < 10


HALVES = tuple(WHITE if key.cx < 0.5 else BLACK for key in KEYS)


@pytest.mark.parametrize(
    "colors, keys",
    [((WHITE,), ()), ((BLACK,), (WHITE,) * 99), ((WHITE, BLACK), (GREEN,) * 99), ((WHITE, BLACK), HALVES)],
    ids=["blanc-sur-noir", "noir-sur-blanc", "noir-et-blanc-sur-vert", "noir-et-blanc-sur-moities"],
)
@pytest.mark.parametrize("rate", [4, 5])
def test_chords_in_rhythm_never_flash_the_keyboard(colors, keys, rate):
    """Le pire cas : dix touches frappées ensemble, en rythme. Une telle salve reste sous le seuil, sans plus."""
    ground = Layer(PAINTED, (WHITE,), "right") if keys else None
    settings = reactive(size=100, colors=colors, ground=ground, keys=keys)
    strikes = [(beat / rate, int(chance(n, beat) * 98.9)) for beat in range(4 * rate) for n in range(10)]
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
