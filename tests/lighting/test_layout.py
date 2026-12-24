from rk_gifboard.lighting.layout import BOARD, KEYS, ZONES


def test_keys():
    leds = [key.led for key in KEYS]
    assert len(leds) == len(set(leds)) == 99
    assert min(leds) == 0 and max(leds) == 112
    assert all(0 <= key.cx <= 1 and 0 <= key.cy <= 1 for key in KEYS)


def test_known_places():
    by_led = {key.led: key for key in KEYS}
    assert by_led[0].cx == 0 and by_led[0].cy == 0  # Échap
    assert by_led[112].cx > 0.98  # Entrée du pavé numérique
    assert by_led[35].width == max(key.width for key in KEYS)  # Espace
    assert len(by_led[81].outline) == 6  # Entrée en L


def test_positions_fill_the_whole_range():
    assert min(key.cx for key in KEYS) == 0 and max(key.cx for key in KEYS) == 1
    assert min(key.cy for key in KEYS) == 0 and max(key.cy for key in KEYS) == 1


def test_board_surrounds_keys_and_outlines():
    left, top, right, bottom = BOARD
    assert (left, top, right, bottom) == (30, 31, 919, 307)
    for key in KEYS:
        assert left <= key.x < key.x + key.width <= right
        assert top <= key.y < key.y + key.height <= bottom
        assert all(left <= x <= right and top <= y <= bottom for x, y in key.outline)


def leds(numbers):
    return {int(number) for number in numbers.split()}


def test_zones_match_the_led_numbers():
    letters = "8 14 20 26 32 38 44 50 56 62 9 15 21 27 33 39 45 51 57 63 10 16 22 28 34 40"
    expected = {
        "all": ("Tout", {key.led for key in KEYS}),
        "letters": ("Lettres", leds(letters)),
        "zqsd": ("ZQSD", leds("14 9 15 21")),
        "digits": ("Chiffres", leds("7 13 19 25 31 37 43 49 55 61")),
        "f_row": ("Rangée F", leds("12 18 24 30 36 42 48 54 60 66 72 78")),
        "arrows": ("Flèches", leds("88 83 89 95")),
        "numpad": ("Pavé numérique", leds("91 97 103 109 92 98 104 110 93 99 105 94 100 106 101 107 112")),
    }
    assert {zone: (name, {KEYS[i].led for i in keys}) for zone, (name, keys) in ZONES.items()} == expected
    assert list(ZONES) == list(expected)
    assert [len(keys) for _, keys in ZONES.values()] == [99, 26, 4, 10, 12, 4, 17]
