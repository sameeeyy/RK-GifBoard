import json
import os
from dataclasses import replace

import pytest

from rk_gifboard.lighting.effects import EFFECTS
from rk_gifboard.lighting.settings import PAINTED, REACTIVE, Layer, LightSettings
from rk_gifboard.lighting.store import MAX_RECENT, LightingState, LightingStore, Look, clean_name, default_look

FIRE = LightSettings("fire", ((255, 0, 0), (0, 0, 255)), 12, "up", 34)
DEFAULT = LightSettings("aurora", EFFECTS["aurora"].colors)
PAINTING = tuple((n, 0, 255 - n) for n in range(99))
PAINTED_KEYS = LightSettings(PAINTED, ((255, 255, 255),), keys=PAINTING)
UNPAINTED = ((0, 0, 0),) * 99
AMBER = (255, 180, 84)
GOOD = {"effect": "fire", "colors": [[255, 0, 0], [0, 0, 255]], "speed": 12, "direction": "up", "brightness": 34}


@pytest.fixture
def store(tmp_path):
    return LightingStore(tmp_path / "data" / "lighting.json")


def load(tmp_path, content):
    path = tmp_path / "lighting.json"
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
    return LightingStore(path).load()


def test_first_launch(store):
    assert store.load() == LightingState(DEFAULT, {}, restore=False, tray_explained=False)


def test_round_trip(store):
    state = LightingState(FIRE, {"Été <b>": FIRE, "Calme": DEFAULT}, restore=True, tray_explained=True)
    state.looks = {"rain": Look(((1, 2, 3),), "left"), "waves": Look(FIRE.colors, "up")}
    state.recent = ((9, 8, 7), (0, 0, 0))
    store.save(state)
    assert store.load() == state
    assert list(store.load().presets) == ["Été <b>", "Calme"]


@pytest.mark.parametrize(
    "text",
    ["", "{", "[]", "null", "3", '{"current": {"effect": "disparu"}}', "[" * 100_000, "9" * 5000, "\ufeff{}"],
    ids=["vide", "coupé", "liste", "null", "nombre", "effet", "profond", "géant", "bom"],
)
def test_damaged_file_gives_defaults(tmp_path, text):
    assert load(tmp_path, text) == LightingState(DEFAULT, {}, restore=False, tray_explained=False)


def test_unreadable_bytes_give_defaults(tmp_path):
    path = tmp_path / "lighting.json"
    path.write_bytes(b"\xff\xfe\x00{")
    assert LightingStore(path).load().current == DEFAULT


BAD = [
    ("effect", ["disparu", None, 3, [], {}]),
    (
        "colors",
        [None, "rouge", 5, [], [[1, 2]], [[0, 0, 256]], [[-1, 0, 0]], [[1.5, 0, 0]], [[True, 0, 0]], [[0] * 3] * 5],
    ),
    ("speed", [None, "50", 50.5, True, 0, 101, [], float("nan"), 10**30]),
    ("direction", ["diagonale", None, 1, [], {}]),
    ("brightness", [None, "80", 80.0, False, -1, 101, {}]),
]


@pytest.mark.parametrize("field, value", [(field, value) for field, values in BAD for value in values])
def test_bad_value_never_raises_nor_enters(tmp_path, field, value):
    state = load(tmp_path, {"current": GOOD | {field: value}, "presets": {"a": GOOD | {field: value}, "b": GOOD}})
    assert state.current == DEFAULT
    assert state.presets == {"b": FIRE}


@pytest.mark.parametrize("field", GOOD)
def test_missing_field(tmp_path, field):
    partial = {name: value for name, value in GOOD.items() if name != field}
    assert load(tmp_path, {"current": partial}).current == DEFAULT


def test_one_bad_preset_does_not_lose_the_others(tmp_path):
    presets = {"un": GOOD, "deux": None, "trois": [1], "quatre": "x", "cinq": {}, "six": GOOD}
    state = load(tmp_path, {"current": GOOD, "presets": presets, "restore": True})
    assert (state.current, state.restore) == (FIRE, True)
    assert state.presets == {"un": FIRE, "six": FIRE}


LOOK = {"colors": [[1, 2, 3]], "direction": "left"}


def test_file_written_without_looks(tmp_path):
    state = load(tmp_path, {"current": GOOD, "presets": {"a": GOOD}, "restore": True, "tray_explained": True})
    assert state == LightingState(FIRE, {"a": FIRE}, restore=True, tray_explained=True, looks={}, brightness=34)


@pytest.mark.parametrize(
    "damaged",
    [None, 3, "x", [], {}, LOOK | {"colors": [[0, 0, 256]]}, LOOK | {"colors": None}, LOOK | {"direction": []}],
)
def test_one_bad_look_does_not_lose_the_others(tmp_path, damaged):
    looks = {"waves": damaged, "disparu": LOOK, "rain": LOOK}
    state = load(tmp_path, {"current": GOOD, "presets": {"a": GOOD}, "looks": looks})
    assert (state.current, state.presets) == (FIRE, {"a": FIRE})
    assert state.looks == {"rain": Look(((1, 2, 3),), "left")}


@pytest.mark.parametrize("looks", [None, [], "x", 4])
def test_looks_of_the_wrong_type(tmp_path, looks):
    state = load(tmp_path, {"current": GOOD, "looks": looks})
    assert (state.current, state.looks) == (FIRE, {})


def test_damaged_recent_colours_are_dropped_one_by_one(tmp_path):
    damaged = [None, 3, "x", [], [1, 2], [0, 0, 256], [1.5, 0, 0], [True, 0, 0], {}, [[1]]]
    state = load(tmp_path, {"current": GOOD, "recent": [[1, 2, 3], *damaged, [4, 5, 6], [1, 2, 3]]})
    assert (state.current, state.recent) == (FIRE, ((1, 2, 3), (4, 5, 6)))


@pytest.mark.parametrize("recent", [None, {}, "x", 4])
def test_recent_colours_of_the_wrong_type(tmp_path, recent):
    state = load(tmp_path, {"current": GOOD, "recent": recent})
    assert (state.current, state.recent) == (FIRE, ())


def test_too_many_recent_colours_keep_the_newest(tmp_path):
    state = load(tmp_path, {"recent": [[n, 0, 0] for n in range(15)]})
    assert state.recent == tuple((n, 0, 0) for n in range(MAX_RECENT))


def test_damaged_current_does_not_lose_the_look_of_the_first_effect(tmp_path):
    state = load(tmp_path, {"current": None, "looks": {"aurora": LOOK}})
    assert state.current == LightSettings("aurora", ((1, 2, 3),), direction="left")


def test_default_look_of_each_effect():
    assert {name: default_look(name).direction for name in EFFECTS} == {
        name: "down" if name == "rain" else "right" for name in EFFECTS
    }
    assert all(default_look(name).colors == effect.colors for name, effect in EFFECTS.items())


@pytest.mark.parametrize("presets", [None, [], "x", 4])
def test_presets_of_the_wrong_type(tmp_path, presets):
    state = load(tmp_path, {"current": GOOD, "presets": presets})
    assert (state.current, state.presets) == (FIRE, {})


@pytest.mark.parametrize("value", [None, 1, "true", [], {}])
def test_only_true_ticks_a_box(tmp_path, value):
    state = load(tmp_path, {"restore": value, "tray_explained": value})
    assert (state.restore, state.tray_explained) == (False, False)


def test_preset_names_from_the_file_follow_the_same_rules(tmp_path):
    state = load(tmp_path, {"presets": {"  a  ": GOOD, "   ": GOOD, "é" * 60: GOOD, "\ud800": GOOD}})
    assert list(state.presets) == ["a", "é" * 40]


def test_clean_name():
    assert clean_name("  Mon aurore ") == "Mon aurore"
    assert clean_name("a" * 39 + " bcd") == "a" * 39
    assert clean_name(" \t") == ""


def test_failed_save_is_logged_and_keeps_the_old_file(store, monkeypatch, caplog):
    store.save(LightingState(FIRE, {}, restore=False, tray_explained=False))

    def refuse(*args):
        raise PermissionError("fichier ouvert ailleurs")

    monkeypatch.setattr(os, "replace", refuse)
    store.save(LightingState(DEFAULT, {}, restore=True, tray_explained=False))
    assert "éclairage" in caplog.text
    assert store.load().current == FIRE


def test_save_in_an_impossible_folder_is_logged(tmp_path, caplog):
    (tmp_path / "file").write_text("")
    LightingStore(tmp_path / "file" / "lighting.json").save(LightingState(FIRE, {}, False, False))
    assert "éclairage" in caplog.text


# Tel que l'écrivait la 1.1 : ni dessin, ni pinceau, ni couleurs récentes.
FILE_1_1 = (
    '{"current": {"effect": "fire", "colors": [[255, 0, 0], [0, 0, 255]], "speed": 12, "direction": "up", '
    '"brightness": 34}, "presets": {"Soir": {"effect": "fire", "colors": [[255, 0, 0], [0, 0, 255]], '
    '"speed": 12, "direction": "up", "brightness": 34}, "Calme": {"effect": "waves", "colors": [[1, 2, 3]], '
    '"speed": 50, "direction": "left", "brightness": 80}}, "restore": true, "tray_explained": true, '
    '"looks": {"fire": {"colors": [[255, 0, 0], [0, 0, 255]], "direction": "up"}, '
    '"waves": {"colors": [[1, 2, 3]], "direction": "left"}}}'
)


def test_a_1_1_file_loads_unchanged(tmp_path):
    calm = LightSettings("waves", ((1, 2, 3),), direction="left")
    state = load(tmp_path, FILE_1_1)
    assert state == LightingState(
        FIRE,
        {"Soir": FIRE, "Calme": calm},
        restore=True,
        tray_explained=True,
        looks={"fire": Look(FIRE.colors, "up"), "waves": Look(calm.colors, "left")},
        brightness=34,
    )
    assert (state.painting, state.brush, state.current.keys) == (UNPAINTED, AMBER, ())


def test_painted_preset_survives_a_reload(store):
    state = LightingState(PAINTED_KEYS, {"Dessin": PAINTED_KEYS, "Feu": FIRE}, restore=False, tray_explained=False)
    state.painting = PAINTING
    state.brush = (1, 2, 3)
    store.save(state)
    assert store.load() == state


@pytest.mark.parametrize(
    "damaged",
    [None, 3, "x", {}, [], [[0, 0, 0]] * 98, [[0, 0, 0]] * 100, [[0, 0, 0]] * 98 + [[0, 0, 256]]],
    ids=["null", "nombre", "texte", "objet", "vide", "98", "100", "couleur"],
)
def test_damaged_painting_becomes_black_and_the_rest_is_kept(tmp_path, damaged):
    drawing = GOOD | {"effect": PAINTED, "keys": damaged}
    content = {"current": GOOD, "presets": {"a": GOOD, "b": drawing}, "painting": damaged, "brush": [1, 2, 3]}
    state = load(tmp_path, content)
    assert (state.painting, state.brush) == (UNPAINTED, (1, 2, 3))
    assert (state.current, state.presets) == (FIRE, {"a": FIRE})


@pytest.mark.parametrize("damaged", [None, 3, "x", [], [1, 2], [0, 0, 256]])
def test_damaged_brush_takes_its_default(tmp_path, damaged):
    state = load(tmp_path, {"current": GOOD, "painting": [list(c) for c in PAINTING], "brush": damaged})
    assert (state.current, state.painting, state.brush) == (FIRE, PAINTING, AMBER)


def test_default_look_of_painted_keys():
    assert default_look(PAINTED) == Look(((255, 255, 255),), "right")


DRAWN = Layer(PAINTED, ((255, 255, 255),), "right")
AURORA = Layer("aurora", ((1, 2, 3),), "left")
# Un fichier sans luminosité de fond donne au fond celle des ondes
WAVE = LightSettings(REACTIVE, FIRE.colors, 12, "up", 34, size=7, ground=AURORA, ground_brightness=34)


def test_reactive_survives_a_reload(store):
    drawn = LightSettings(REACTIVE, FIRE.colors, keys=PAINTING, ground=DRAWN)
    state = LightingState(WAVE, {"Dessin": drawn, "Noir": LightSettings(REACTIVE, FIRE.colors)}, False, False)
    state.looks = {REACTIVE: Look(FIRE.colors, "right", 7, "aurora"), "rain": Look(FIRE.colors, "up")}
    store.save(state)
    assert store.load() == state


def saved_wave(**changes):
    layer = {"effect": "aurora", "colors": [[1, 2, 3]], "direction": "left"}
    return GOOD | {"effect": REACTIVE, "keys": [], "size": 7, "ground": layer} | changes


@pytest.mark.parametrize("size", [None, "7", 7.5, True, 0, 101, [], float("nan")])
def test_damaged_size_takes_its_default(tmp_path, size):
    look = {"colors": [[1, 2, 3]], "direction": "left", "size": size, "ground": "aurora"}
    state = load(tmp_path, {"current": saved_wave(size=size), "looks": {REACTIVE: look}})
    assert state.current == replace(WAVE, size=50)
    assert state.looks == {REACTIVE: Look(((1, 2, 3),), "left", 50, "aurora")}


@pytest.mark.parametrize(
    "ground", [3, "aurora", [], {}, {"effect": "disparu", "colors": [[1, 2, 3]], "direction": "up"}]
)
def test_damaged_ground_becomes_black(tmp_path, ground):
    state = load(tmp_path, {"current": saved_wave(ground=ground, keys=[[0, 0, 0]] * 99)})
    assert state.current == replace(WAVE, ground=None)


@pytest.mark.parametrize("ground", [None, 3, "disparu", REACTIVE, [], {}])
def test_damaged_ground_of_a_look_becomes_none(tmp_path, ground):
    look = {"colors": [[1, 2, 3]], "direction": "left", "size": 7, "ground": ground}
    assert load(tmp_path, {"looks": {REACTIVE: look}}).looks == {REACTIVE: Look(((1, 2, 3),), "left", 7, "none")}


def test_damaged_drawing_under_the_waves_becomes_black(tmp_path):
    drawn = {"effect": PAINTED, "colors": [[255, 255, 255]], "direction": "right"}
    state = load(tmp_path, {"current": saved_wave(ground=drawn, keys=[1, 2])})
    assert state.current == replace(WAVE, ground=DRAWN, keys=UNPAINTED)


def test_damaged_new_fields_do_not_lose_an_ambience(tmp_path):
    damaged = GOOD | {"keys": None, "size": "x", "ground": {"effect": 3}}
    assert load(tmp_path, {"presets": {"a": damaged}}).presets == {"a": FIRE}


def test_ground_brightness_of_an_older_file_follows_the_waves(tmp_path):
    """Un préréglage de la première 1.2 garde l'aspect qu'il avait."""
    layer = {"effect": "aurora", "colors": [[1, 2, 3]], "direction": "up"}
    old = GOOD | {"effect": REACTIVE, "keys": [], "size": 7, "ground": layer, "brightness": 35}
    state = load(tmp_path, {"current": old, "presets": {"Nuit": old}})
    assert state.current.ground_brightness == state.presets["Nuit"].ground_brightness == 35


@pytest.mark.parametrize("value", [None, "x", -1, 101, 5.5, True])
def test_damaged_ground_brightness_takes_its_default(tmp_path, value):
    data = GOOD | {"effect": REACTIVE, "keys": [], "size": 7, "ground": None, "ground_brightness": value}
    state = load(tmp_path, {"current": data})
    assert state.current.effect == REACTIVE and state.current.ground_brightness == 80


def test_default_look_of_reactive():
    look = default_look(REACTIVE)
    assert LightSettings(REACTIVE, look.colors, direction=look.direction, size=look.size).ground is None
    assert (look.size, look.ground) == (50, "none")
