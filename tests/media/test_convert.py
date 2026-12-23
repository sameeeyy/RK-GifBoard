import pytest
from PIL import Image

from rk_gifboard.media.convert import from_rgb565, to_rgb565


@pytest.mark.parametrize(
    "color, expected",
    [
        ((255, 0, 0), "f8 00"),
        ((0, 255, 0), "07 e0"),
        ((0, 0, 255), "00 1f"),
        ((255, 255, 255), "ff ff"),
        ((8, 4, 8), "08 21"),
    ],
)
def test_reference_colours(color, expected):
    data = to_rgb565(Image.new("RGB", (320, 172), color))
    assert len(data) == 110080
    assert data == bytes.fromhex(expected) * (320 * 172)


def test_pixels_go_left_to_right_then_down():
    image = Image.new("RGB", (320, 172))
    image.putpixel((1, 0), (255, 0, 0))
    image.putpixel((0, 1), (0, 0, 255))
    data = to_rgb565(image)
    assert data[2:4] == b"\xf8\x00"
    assert data[640:642] == b"\x00\x1f"


@pytest.mark.parametrize("size", [(172, 320), (320, 171), (1, 1)])
def test_other_sizes_are_refused(size):
    with pytest.raises(ValueError):
        to_rgb565(Image.new("RGB", size))


def test_preview_shows_what_the_screen_can_display():
    image = Image.new("RGB", (320, 172), (255, 130, 3))
    image.putpixel((5, 7), (0, 0, 255))
    shown = from_rgb565(to_rgb565(image))
    assert shown.size == (320, 172)
    assert shown.getpixel((0, 0)) == (255, 130, 0)
    assert shown.getpixel((5, 7)) == (0, 0, 255)
