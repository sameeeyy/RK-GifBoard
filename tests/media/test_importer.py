from fractions import Fraction

import av
import pytest
from PIL import Image

from rk_gifboard.media.importer import MediaError, load_media


def gif(path, frames, durations, **options):
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=durations, loop=0, **options)
    return path


def video(path, seconds, fps=10, size=(320, 180)):
    with av.open(str(path), "w") as out:
        stream = out.add_stream("mpeg4", rate=fps)
        stream.cctx.width, stream.cctx.height, stream.cctx.pix_fmt = *size, "yuv420p"
        count = round(seconds * fps)
        for i in range(count):
            frame = av.VideoFrame.from_image(Image.new("RGB", size, (round(250 * i / count),) * 3))
            frame.pts, frame.time_base = i, Fraction(1, fps)
            out.mux(stream.encode(frame))
        out.mux(stream.encode())
    return path


def test_partial_transparent_gif_is_fully_composed(tmp_path):
    base = Image.new("RGBA", (40, 40), "red")
    patch = Image.new("RGBA", (40, 40))
    patch.paste("blue", (10, 10, 20, 20))
    path = gif(tmp_path / "a.gif", [base, patch], [200, 200], disposal=1)
    second = load_media(path).frames[1].image
    assert second.getpixel((15, 15)) == (0, 0, 255)
    assert second.getpixel((35, 35)) == (255, 0, 0)


@pytest.mark.parametrize("duration", [0, 10])
def test_tiny_gif_delays_become_100_ms(tmp_path, duration):
    frames = [Image.new("RGB", (40, 40), c) for c in ("red", "blue")]
    path = gif(tmp_path / "a.gif", frames, duration)
    assert [f.duration_ms for f in load_media(path).frames] == [100, 100]


def test_gif_delays_and_name_are_kept(tmp_path):
    frames = [Image.new("RGB", (40, 40), c) for c in ("red", "blue")]
    animation = load_media(gif(tmp_path / "chat.gif", frames, [50, 300]))
    assert [f.duration_ms for f in animation.frames] == [50, 300]
    assert animation.name == "chat"


def test_still_image_with_transparency(tmp_path):
    Image.new("RGBA", (50, 50), (255, 0, 0, 0)).save(tmp_path / "a.png")
    (frame,) = load_media(tmp_path / "a.png").frames
    assert (frame.image.mode, frame.image.getpixel((0, 0))) == ("RGB", (0, 0, 0))


def test_photo_orientation_is_applied(tmp_path):
    exif = Image.Exif()
    exif[0x0112] = 6
    Image.new("RGB", (60, 30)).save(tmp_path / "a.jpg", exif=exif)
    assert load_media(tmp_path / "a.jpg").frames[0].image.size == (30, 60)


def test_large_photo_is_reduced(tmp_path):
    Image.new("RGB", (4000, 3000)).save(tmp_path / "a.jpg")
    width, height = load_media(tmp_path / "a.jpg").frames[0].image.size
    assert 320 <= width <= 1280 and width / height == pytest.approx(4 / 3, abs=0.01)


def test_video_keeps_order_and_length(tmp_path):
    frames = load_media(video(tmp_path / "a.mp4", 3)).frames
    greys = [f.image.getpixel((5, 5))[0] for f in frames]
    assert greys == sorted(greys) and greys[0] < 10 and greys[-1] > 220
    assert sum(f.duration_ms for f in frames) == pytest.approx(3000, abs=100)
    assert len(frames) <= 17


def test_long_video_is_refused(tmp_path):
    with pytest.raises(MediaError, match="60"):
        load_media(video(tmp_path / "a.mp4", 62, fps=2, size=(64, 64)))


def test_huge_image_is_refused_before_decoding(tmp_path):
    Image.new("1", (8000, 5001)).save(tmp_path / "a.png")
    with pytest.raises(MediaError, match="grande"):
        load_media(tmp_path / "a.png")


@pytest.mark.parametrize("name", ["a.gif", "a.png", "a.mp4", "a.txt", "a.m3u8"])
@pytest.mark.parametrize("content", [b"", b"GIF89a bad", b"not a picture" * 50])
def test_corrupt_files_are_refused(tmp_path, name, content):
    (tmp_path / name).write_bytes(content)
    with pytest.raises(MediaError):
        load_media(tmp_path / name)


def test_truncated_png_is_refused(tmp_path):
    Image.effect_noise((200, 200), 50).save(tmp_path / "a.png")
    data = (tmp_path / "a.png").read_bytes()
    (tmp_path / "a.png").write_bytes(data[: len(data) // 2])
    with pytest.raises(MediaError):
        load_media(tmp_path / "a.png")


def test_missing_file_is_refused(tmp_path):
    with pytest.raises(MediaError):
        load_media(tmp_path / "absent.gif")


def many(count, size):
    return [Image.new("RGB", size, (i * 9, 0, 0)) for i in range(count)]


def test_moving_gif_keeps_its_full_resolution(tmp_path):
    path = gif(tmp_path / "a.gif", many(4, (900, 700)), 100)
    assert {f.image.size for f in load_media(path).frames} == {(900, 700)}


def test_very_heavy_gif_is_reduced_to_protect_memory(tmp_path, monkeypatch):
    monkeypatch.setattr("rk_gifboard.media.importer.MAX_MEMORY", 4 * 600 * 450 * 3)
    path = gif(tmp_path / "a.gif", many(4, (1200, 900)), 100)
    (size,) = {f.image.size for f in load_media(path).frames}
    assert size == (600, 450)


def test_reduction_never_goes_below_the_screen(tmp_path, monkeypatch):
    monkeypatch.setattr("rk_gifboard.media.importer.MAX_MEMORY", 1)
    path = gif(tmp_path / "a.gif", many(4, (1200, 900)), 100)
    (size,) = {f.image.size for f in load_media(path).frames}
    assert size[0] >= 480 and size[1] >= 258


def test_video_keeps_a_good_resolution(tmp_path):
    frames = load_media(video(tmp_path / "a.mp4", 1, size=(1280, 720))).frames
    assert {f.image.size for f in frames} == {(1280, 720)}
