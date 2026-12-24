import logging

import pytest
from PIL import Image, ImageChops

from rk_gifboard.library.store import LibraryError, LibraryStore
from rk_gifboard.media.animation import Animation, ColorAdjust, Edit, Frame, Origin, TextLayer, crop_for

CLIP = Animation(
    (Frame(Image.new("RGB", (480, 270), (200, 40, 40)), 120), Frame(Image.new("RGB", (480, 270), (20, 40, 200)), 480)),
    "Chat : é/\\*",
)
EDIT = Edit(
    crop_for((480, 270), 2, 0.3, 0.4),
    120,
    600,
    1.5,
    TextLayer("Été", (1, 2, 3), 30, "top"),
    ColorAdjust(1.1, 0.9, 0.5),
    12,
)


@pytest.fixture
def trash():
    return []


@pytest.fixture
def store(tmp_path, trash):
    def throw(path):
        trash.append(path)
        path.rename(tmp_path / "corbeille")

    return LibraryStore(tmp_path / "library", trash=throw)


def test_a_fixed_number_keeps_only_the_latest(store):
    assert not store.has("dernier")
    store.save("Un", CLIP, EDIT, "dernier")
    store.save("Deux", CLIP, Edit(), "dernier")
    assert store.has("dernier")
    assert [entry.name for entry in store.list()] == ["Deux"]
    assert store.load("dernier")[1] == Edit()


def test_round_trip(store):
    animation, edit = store.load(store.save("Mon chat", CLIP, EDIT))
    assert edit == EDIT
    assert animation.name == "Mon chat"
    assert [f.duration_ms for f in animation.frames] == [120, 480]
    for saved, original in zip(animation.frames, CLIP.frames, strict=True):
        assert max(high for _, high in ImageChops.difference(saved.image, original.image).getextrema()) <= 4


def test_list_has_names_and_thumbnails_newest_first(store):
    first, second = store.save("un", CLIP, Edit()), store.save("deux", CLIP, Edit(start_ms=120))
    entries = store.list()
    assert [(e.id, e.name) for e in entries] == [(second, "deux"), (first, "un")]
    red, _, blue = entries[0].thumbnail.getpixel((5, 5))
    assert blue > red  # la vignette suit la découpe


def test_online_gif_keeps_only_a_reference(store, tmp_path):
    online = Animation(CLIP.frames, "Chat", Origin("giphy", "abc"))
    entry_id = store.save("Chat", online, EDIT)
    (entry,) = store.list()
    assert entry.origin == Origin("giphy", "abc") and entry.thumbnail is None
    assert (tmp_path / "library").joinpath(f"{entry_id}.rkstudio").stat().st_size < 2000
    animation, edit = store.load(entry_id)
    assert animation.frames == () and animation.origin == Origin("giphy", "abc") and edit == EDIT


@pytest.mark.parametrize("content", [b"", b"PK\x03\x04 bad", b"hello"])
def test_corrupt_entry_is_skipped_with_a_warning(store, tmp_path, caplog, content):
    good = store.save("bon", CLIP, Edit())
    (tmp_path / "library" / "abime.rkstudio").write_bytes(content)
    with caplog.at_level(logging.WARNING):
        assert [e.id for e in store.list()] == [good]
    assert "abime" in caplog.text and store.skipped == 1
    with pytest.raises(LibraryError):
        store.load("abime")


def test_interrupted_save_leaves_nothing(store, tmp_path, monkeypatch):
    monkeypatch.setattr("os.replace", lambda *a: (_ for _ in ()).throw(OSError("disque plein")))
    with pytest.raises(LibraryError):
        store.save("x", CLIP, Edit())
    assert store.list() == [] and list((tmp_path / "library").iterdir()) == []


def test_delete_goes_to_the_recycle_bin(store, trash):
    entry_id = store.save("x", CLIP, Edit())
    store.delete(entry_id)
    assert [p.stem for p in trash] == [entry_id] and store.list() == []


def test_empty_library(store):
    assert store.list() == []
