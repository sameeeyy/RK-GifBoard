from rk_gifboard.lighting.layout import BOARD, KEYS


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
