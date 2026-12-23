import pytest
from PIL import Image

from rk_studio.media.animation import Animation, ColorAdjust, Edit, Frame, TextLayer, crop_for, render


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
    steps = [b - a for a, b in zip(shown(result), shown(result)[1:])]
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


@pytest.mark.parametrize("edit", [Edit(start_ms=500, end_ms=500), Edit(start_ms=5000), Edit(speed=0), Edit(max_frames=61), Edit(max_frames=0)])
def test_impossible_edits_are_refused(edit):
    with pytest.raises(ValueError):
        render(clip(1000), edit)


def test_default_crop_is_centred_and_fills_the_screen():
    image = Image.new("RGB", (172, 172), "red")
    image.paste("blue", (0, 60, 172, 112))
    picture = render(Animation((Frame(image, 1000),), "x"), Edit()).images[0]
    assert picture.size == (320, 172)
    assert picture.getpixel((160, 86)) == (0, 0, 255)
    assert picture.getpixel((160, 1)) == picture.getpixel((160, 170)) == (255, 0, 0)


@pytest.mark.parametrize("size", [(1000, 200), (200, 1000), (320, 172), (33, 77)])
@pytest.mark.parametrize("zoom, x, y", [(1, 0.5, 0.5), (3, 0, 1), (2, 0.9, 0.1)])
def test_crop_keeps_the_screen_ratio_inside_the_image(size, zoom, x, y):
    left, top, right, bottom = crop_for(size, zoom, x, y)
    assert 0 <= left < right <= 1 and 0 <= top < bottom <= 1
    ratio = (right - left) * size[0] / ((bottom - top) * size[1])
    assert ratio == pytest.approx(320 / 172)


def test_distorting_crop_is_refused():
    with pytest.raises(ValueError):
        render(clip(1000), Edit(crop=(0, 0, 0.5, 1)))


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
