from itertools import pairwise

import pytest
from PIL import Image

from rk_gifboard.media.animation import Animation, ColorAdjust, Edit, Frame, TextLayer, crop_for, fill_zoom, render


def clip(*durations, size=(320, 172)):
    """Chaque image a une teinte de rouge différente, pour reconnaître son numéro."""
    return Animation(tuple(Frame(Image.new("RGB", size, (i, 0, 0)), d) for i, d in enumerate(durations)), "test")


def shown(result):
    return [image.getpixel((0, 0))[0] for image in result.images]


def test_fast_clip_is_sampled_evenly_and_keeps_its_length():
    result = render(clip(*[50] * 100), Edit())
    assert len(result.images) == 27
    assert result.delay_ms == 185
    assert result.dropped == 73
    steps = [b - a for a, b in pairwise(shown(result))]
    assert shown(result)[0] == 0 and set(steps) <= {3, 4}


def test_long_clip_uses_sixty_images():
    result = render(clip(*[100] * 200), Edit())
    assert (len(result.images), result.delay_ms) == (60, 333)


def test_still_image_gives_one_image():
    result = render(clip(1000), Edit())
    assert (len(result.images), result.dropped) == (1, 0)


def test_slow_regular_clip_is_not_padded_with_duplicates():
    result = render(clip(1000, 1000, 1000), Edit())
    assert (shown(result), result.delay_ms) == ([0, 1, 2], 1000)


def test_very_short_clip_respects_the_minimum_delay():
    result = render(clip(50, 50), Edit())
    assert (len(result.images), result.delay_ms) == (1, 180)


def test_irregular_durations_keep_their_share_of_time():
    result = render(clip(200, 600, 200), Edit())
    assert (shown(result), result.delay_ms) == ([0, 1, 1, 1, 2], 200)


def test_user_can_ask_for_fewer_images():
    result = render(clip(*[1000] * 10), Edit(max_frames=5))
    assert (shown(result), result.delay_ms, result.dropped) == ([0, 2, 4, 6, 8], 2000, 5)


def test_trim_and_speed():
    result = render(clip(*[1000] * 10), Edit(start_ms=2000, end_ms=6000, speed=2))
    assert (shown(result), result.delay_ms) == ([2, 3, 4, 5], 500)


def test_delay_never_exceeds_the_protocol_limit():
    assert render(clip(200_000), Edit()).delay_ms == 65535


@pytest.mark.parametrize(
    "edit",
    [Edit(start_ms=500, end_ms=500), Edit(start_ms=5000), Edit(speed=0), Edit(max_frames=61), Edit(max_frames=0)],
)
def test_impossible_edits_are_refused(edit):
    with pytest.raises(ValueError):
        render(clip(1000), edit)


def picture_of(image, edit=Edit()):  # noqa: B008 - Edit est immuable
    return render(Animation((Frame(image, 1000),), "x"), edit).images[0]


@pytest.mark.parametrize("size", [(400, 400), (480, 270), (200, 900), (900, 200)])
def test_whole_image_is_shown_by_default(size):
    image = Image.new("RGB", size, "blue")
    for corner in (
        (0, 0),
        (size[0] - size[0] // 8, 0),
        (0, size[1] - size[1] // 8),
        (size[0] - size[0] // 8, size[1] - size[1] // 8),
    ):
        image.paste("red", (*corner, corner[0] + size[0] // 8, corner[1] + size[1] // 8))
    shown = picture_of(image)
    left, top, right, bottom = shown.getbbox()  # partie non noire
    assert (left, top) == (320 - right, 172 - bottom) or abs(left - (320 - right)) + abs(top - (172 - bottom)) <= 1
    assert (right - left) / (bottom - top) == pytest.approx(size[0] / size[1], rel=0.03)
    assert right - left == 320 or bottom - top == 172
    for x, y in ((left + 1, top + 1), (right - 2, top + 1), (left + 1, bottom - 2), (right - 2, bottom - 2)):
        red, _, blue = shown.getpixel((x, y))
        assert red > 200 and blue < 60


def test_exact_ratio_has_no_bars():
    assert picture_of(Image.new("RGB", (640, 344), "red")).getcolors() == [(320 * 172, (255, 0, 0))]


@pytest.mark.parametrize("size", [(400, 400), (480, 270), (200, 900), (900, 200), (33, 77)])
@pytest.mark.parametrize("x, y", [(0.5, 0.5), (0, 1)])
def test_fill_zoom_leaves_no_bar(size, x, y):
    zoom = fill_zoom(size)
    shown = picture_of(Image.new("RGB", size, "red"), Edit(crop=crop_for(size, zoom, x, y)))
    assert shown.getcolors() == [(320 * 172, (255, 0, 0))]


@pytest.mark.parametrize("size", [(1000, 200), (200, 1000), (320, 172), (33, 77)])
@pytest.mark.parametrize("zoom, x, y", [(1, 0.5, 0.5), (1.5, 0, 1), (12, 0.9, 0.1)])
def test_crop_keeps_the_screen_ratio_and_never_drifts_outside(size, zoom, x, y):
    left, top, right, bottom = crop_for(size, zoom, x, y)
    for low, high in ((left, right), (top, bottom)):
        if high - low > 1:
            assert low == pytest.approx(1 - high)  # bandes égales des deux côtés
        else:
            assert low >= 0 and high <= 1 + 1e-9
    ratio = (right - left) * size[0] / ((bottom - top) * size[1])
    assert ratio == pytest.approx(320 / 172)


def test_distorting_crop_is_refused():
    with pytest.raises(ValueError):
        render(clip(1000), Edit(crop=(0, 0, 0.5, 1)))
    with pytest.raises(ValueError):
        render(clip(1000), Edit(crop=(2, 2, 3, 3)))


@pytest.mark.parametrize("position, inside, outside", [("top", (0, 57), (115, 172)), ("bottom", (115, 172), (0, 57))])
def test_text_is_drawn_at_the_chosen_place(position, inside, outside):
    layer = TextLayer("Bonjour", (255, 255, 0), 30, position)
    image = render(clip(1000), Edit(text=layer)).images[0]

    def yellow(rows):
        return any(image.getpixel((x, y)) == (255, 255, 0) for y in range(*rows) for x in range(320))

    assert yellow(inside) and not yellow(outside)


def test_colour_settings():
    grey = Animation((Frame(Image.new("RGB", (320, 172), (100, 50, 50)), 1000),), "x")
    r, g, b = render(grey, Edit(color=ColorAdjust(saturation=0))).images[0].getpixel((0, 0))
    assert r == g == b
    assert render(grey, Edit(color=ColorAdjust(brightness=2))).images[0].getpixel((0, 0)) == (200, 100, 100)


def test_result_tells_which_source_frame_each_image_comes_from():
    assert render(clip(200, 600, 200), Edit()).sources == (0, 1, 1, 1, 2)
    assert render(clip(*[1000] * 10), Edit(start_ms=2000, end_ms=5000)).sources == (2, 3, 4)
