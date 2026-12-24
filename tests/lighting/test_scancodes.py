from collections import Counter

import pytest

from rk_gifboard.lighting.layout import KEYS
from rk_gifboard.lighting.scancodes import key_index

FN = 59


def led(make_code, extended=False):
    index = key_index(make_code, extended)
    return None if index is None else KEYS[index].led


def test_98_keys_have_one_scan_code_each():
    found = [key_index(code, extended) for code in range(0x10000) for extended in (False, True)]
    leds = Counter(KEYS[index].led for index in found if index is not None)
    assert leds == Counter(key.led for key in KEYS if key.led != FN)
    assert leds.total() == 98


@pytest.mark.parametrize(
    "make_code, plain, extended",
    [(0x48, 98, 88), (0x4B, 93, 83), (0x53, 107, 84), (0x1C, 81, 112), (0x1D, 5, 65), (0x38, 17, 53), (0x35, 64, 97)],
)
def test_numpad_and_arrows_differ_by_the_extended_flag(make_code, plain, extended):
    assert (led(make_code), led(make_code, True)) == (plain, extended)


def test_unknown_codes_give_nothing():
    assert key_index(0x00, False) is key_index(0xFF, False) is key_index(0x2A, True) is None
