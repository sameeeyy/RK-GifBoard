import pytest
from PIL import Image

from rk_gifboard.library.store import LibraryStore
from rk_gifboard.media.animation import Animation, Edit, Frame, Origin
from rk_gifboard.providers import GifResult, ProviderError
from rk_gifboard.ui.library_panel import LibraryPanel
from tests.ui.test_gif_search import gif_bytes

CLIP = Animation((Frame(Image.new("RGB", (320, 172), "red"), 500),), "a")


class Provider:
    code = "giphy"
    error = None

    def by_id(self, id):
        if self.error:
            raise ProviderError(self.error)
        return GifResult(id, "Chat", "https://x/s.gif", f"https://x/{id}.gif", None, 1, 1)


class Bench:
    def __init__(self, qtbot, tmp_path):
        self.qtbot, self.provider, self.asked, self.fetched, self.opened = qtbot, Provider(), [], [], []
        self.folder = tmp_path / "library"
        self.store = LibraryStore(self.folder, trash=lambda path: path.unlink())
        self.panel = LibraryPanel(self.store, self.make, self.fetch)
        self.panel.chosen.connect(lambda *a: self.opened.append(a))
        qtbot.addWidget(self.panel)
        self.panel.show()

    def make(self, code):
        self.asked.append(code)
        return self.provider

    def fetch(self, url, max_bytes):
        self.fetched.append(url)
        return gif_bytes()

    def refresh(self, count):
        self.panel.refresh()
        self.qtbot.waitUntil(lambda: len(self.panel.cards) == count)


@pytest.fixture
def bench(qtbot, tmp_path):
    return Bench(qtbot, tmp_path)


def test_empty_library_explains_what_to_do(bench):
    bench.panel.refresh()
    bench.qtbot.waitUntil(lambda: "Garder" in bench.panel.status.text())


def test_delete(bench):
    bench.store.save("un", CLIP, Edit())
    bench.store.save("deux", CLIP, Edit())
    bench.refresh(2)
    bench.panel.cards[0].remove.click()
    bench.qtbot.waitUntil(lambda: len(bench.panel.cards) == 1)
    assert bench.panel.cards[0].entry.name == "un"
    assert "corbeille" in bench.panel.status.text()


def test_damaged_files_are_mentioned(bench):
    bench.store.save("un", CLIP, Edit())
    (bench.folder / "x.rkstudio").write_bytes(b"bad")
    bench.refresh(1)
    assert "1" in bench.panel.status.text()


def test_online_gif_is_fetched_again(bench):
    edit = Edit(speed=2.0)
    bench.store.save("Chat", Animation(CLIP.frames, "Chat", Origin("giphy", "abc")), edit)
    bench.refresh(1)
    assert bench.fetched == []
    bench.panel.cards[0].picture.click()
    bench.qtbot.waitUntil(lambda: bool(bench.opened))
    animation, opened_edit = bench.opened[0]
    assert (len(animation.frames), animation.origin, opened_edit) == (2, Origin("giphy", "abc"), edit)
    assert bench.asked == ["giphy"] and bench.fetched == ["https://x/abc.gif"]


@pytest.mark.parametrize("missing_key, word", [(True, "clé"), (False, "disponible")])
def test_online_gif_that_cannot_be_opened(bench, missing_key, word):
    bench.store.save("Chat", Animation(CLIP.frames, "Chat", Origin("giphy", "abc")), Edit())
    bench.refresh(1)
    if missing_key:
        bench.provider = None
    else:
        bench.provider.error = "not_found"
    bench.panel.cards[0].picture.click()
    bench.qtbot.waitUntil(lambda: word in bench.panel.status.text())
    assert bench.opened == []
