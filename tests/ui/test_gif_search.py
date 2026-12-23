import io

import pytest
from PIL import Image
from PySide6.QtCore import Qt

from rk_gifboard.media.animation import Origin
from rk_gifboard.providers import GifPage, GifResult, ProviderError
from rk_gifboard.ui.gif_search import GifSearchPanel


def gif_bytes():
    out = io.BytesIO()
    frames = [Image.new("RGB", (40, 30), c) for c in ("red", "blue")]
    frames[0].save(out, "GIF", save_all=True, append_images=frames[1:], duration=200)
    return out.getvalue()


def results(start, count):
    return tuple(
        GifResult(str(i), f"Chat {i}", f"https://x/{i}/s.gif", f"https://x/{i}/g.gif", None, 480, 270)
        for i in range(start, start + count)
    )


class FakeProvider:
    code, name, attribution, placeholder, key_page = (
        "giphy",
        "GIPHY",
        "Powered By GIPHY",
        "Rechercher sur GIPHY",
        "https://x/",
    )

    def __init__(self):
        self.calls, self.error = [], None

    def _answer(self, *call):
        self.calls.append(call)
        if self.error:
            raise ProviderError(self.error)
        return GifPage(results(0, 24), "24") if call[-1] is None else GifPage(results(24, 5), None)

    def search(self, query, cursor):
        return self._answer(query, cursor)

    def trending(self, cursor):
        return self._answer("(tendances)", cursor)


class Bench:
    def __init__(self, qtbot):
        self.qtbot, self.provider, self.fetched, self.opened = qtbot, FakeProvider(), [], []
        self.current = self.provider
        self.panel = GifSearchPanel(lambda: self.current, fetch=self.fetch)
        self.panel.chosen.connect(self.opened.append)
        qtbot.addWidget(self.panel)
        self.panel.resize(900, 600)

    def fetch(self, url, max_bytes):
        self.fetched.append(url)
        if "bad" in url:
            return b"<html>"
        return gif_bytes()

    def show(self):
        self.panel.show()
        self.panel.activate()

    def wait_tiles(self, count):
        self.qtbot.waitUntil(lambda: len(self.panel.tiles) == count)

    def search(self, text):
        self.panel.query.setText(text)
        self.qtbot.keyClick(self.panel.query, Qt.Key.Key_Return)


@pytest.fixture
def bench(qtbot):
    return Bench(qtbot)


def test_trending_is_shown_once_on_opening(bench):
    bench.show()
    bench.wait_tiles(24)
    bench.panel.activate()
    bench.qtbot.wait(50)
    assert bench.provider.calls == [("(tendances)", None)]
    assert bench.panel.attribution.text() == "Powered By GIPHY"
    assert bench.panel.attribution.isVisible()


def test_typing_does_not_search_but_enter_does(bench):
    bench.show()
    bench.wait_tiles(24)
    bench.qtbot.keyClicks(bench.panel.query, "chat")
    bench.qtbot.wait(50)
    assert len(bench.provider.calls) == 1
    bench.qtbot.keyClick(bench.panel.query, Qt.Key.Key_Return)
    bench.qtbot.waitUntil(lambda: bench.provider.calls[-1] == ("chat", None))


def test_same_query_again_makes_no_new_call(bench):
    bench.show()
    bench.search("chat")
    bench.qtbot.waitUntil(lambda: bench.panel.more.isVisible())
    calls = len(bench.provider.calls)
    bench.search(" chat ")
    bench.qtbot.wait(50)
    assert len(bench.provider.calls) == calls


def test_more_results_are_added_until_the_end(bench):
    bench.show()
    bench.wait_tiles(24)
    bench.panel.more.click()
    bench.wait_tiles(29)
    assert bench.provider.calls[-1] == ("(tendances)", "24")
    assert not bench.panel.more.isVisible()


def test_previews_are_loaded(bench):
    bench.show()
    bench.wait_tiles(24)
    bench.qtbot.waitUntil(lambda: all(tile.loaded for tile in bench.panel.tiles))
    assert all(url.endswith("/s.gif") for url in bench.fetched)


@pytest.mark.parametrize("kind, word", [("bad_key", "clé"), ("rate_limited", "heure"), ("offline", "Internet")])
def test_errors_are_explained_and_can_be_retried(bench, kind, word):
    bench.provider.error = kind
    bench.show()
    bench.qtbot.waitUntil(lambda: word in bench.panel.status.text())
    bench.provider.error = None
    bench.search("chat")
    bench.wait_tiles(24)
    bench.provider.error = kind
    bench.search("chien")
    bench.qtbot.waitUntil(lambda: word in bench.panel.status.text())
    bench.provider.error = None
    bench.search("chien")
    bench.qtbot.waitUntil(lambda: bench.panel.status.text() == "")


def test_without_a_key_nothing_is_called_and_help_is_shown(bench):
    bench.current = None
    bench.show()
    assert bench.panel.help.isVisible() and not bench.panel.query.isEnabled()
    assert bench.provider.calls == []
    bench.current = bench.provider
    bench.panel.provider_changed()
    bench.wait_tiles(24)
    assert not bench.panel.help.isVisible() and bench.panel.query.isEnabled()


def test_choosing_a_gif_opens_it_and_leaves_no_copy(bench, tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    bench.show()
    bench.wait_tiles(24)
    bench.panel.tiles[3].click()
    bench.qtbot.waitUntil(lambda: bool(bench.opened))
    assert bench.opened[0].name == "Chat 3"
    assert bench.opened[0].origin == Origin("giphy", "3")
    assert len(bench.opened[0].frames) == 2
    assert "https://x/3/g.gif" in bench.fetched
    assert list(tmp_path.iterdir()) == []


def test_unreadable_gif_is_explained(bench):
    bench.show()
    bench.wait_tiles(24)
    bad = GifResult("9", "x", "https://x/s.gif", "https://x/bad.gif", None, 1, 1)
    bench.panel.choose(bad)
    bench.qtbot.waitUntil(lambda: "inattendue" in bench.panel.status.text())
    assert bench.opened == []
