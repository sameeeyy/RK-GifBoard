import ast
import threading
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QMimeData, QObject, QPointF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import QApplication, QMessageBox

import rk_gifboard
from rk_gifboard import messages
from rk_gifboard.history import UploadHistory
from rk_gifboard.library.store import LibraryError, LibraryStore
from rk_gifboard.lighting.output import WiredOutput
from rk_gifboard.lighting.settings import REACTIVE
from rk_gifboard.lighting.store import LightingStore
from rk_gifboard.media.animation import Animation, Frame, Origin
from rk_gifboard.protocol.discovery import DeviceInfo, Selection
from rk_gifboard.protocol.transport import FakeTransport, LatestTransport, accept, reject
from rk_gifboard.settings import KeyStore, Settings
from rk_gifboard.ui import main_window
from rk_gifboard.ui.cards import plain_tooltip
from rk_gifboard.ui.lighting_controller import LightingController
from rk_gifboard.ui.main_window import MainWindow
from rk_gifboard.ui.upload_controller import UploadController
from tests.ui.test_lighting_controller import FakeListener

S98 = DeviceInfo(b"s98", 0x0241, 0x7017, 0xFF02, 0x0002, 520, 8)
RECEIVER = DeviceInfo(b"recepteur", 0x0150, 0x0100, 0xFF02, 0x0002, 0, 64)


def animation(*colors, duration=1000):
    return Animation(tuple(Frame(Image.new("RGB", (320, 172), c), duration) for c in colors), "test")


class NoKeys:
    def get_password(self, service, name):
        return None


class FakeTray(QObject):
    """Zone de notification simulée : les tests ne dépendent pas de celle de Windows."""

    open_wanted, switch_wanted, quit_wanted = Signal(), Signal(), Signal()

    def __init__(self, usable=True):
        super().__init__()
        self.usable, self.on, self.explained, self.removed = usable, False, 0, False
        self.reports, self.light_errors = [], []

    def available(self):
        return self.usable and not self.removed

    def set_on(self, on):
        self.on = on

    def explain(self):
        self.explained += 1

    def report(self, text, failed):
        self.reports.append((text, failed))

    def light_stopped(self, text):
        self.light_errors.append(text)

    def remove(self):
        self.removed = True


class Bench:
    def __init__(self, qtbot, tmp_path, tray=None):
        self.tray, self.closed = tray, 0
        self.qtbot, self.selection, self.rk = qtbot, Selection("ready", S98), False
        self.transport, self.opened, self.answer, self.questions = FakeTransport(), [], True, []
        self.name = ""
        self.light_selection = None  # si l'éclairage voit autre chose que l'écran
        self.history = UploadHistory(tmp_path / "history.json")
        self.folder, self.lights = tmp_path, []
        self.light_store = LightingStore(tmp_path / "lighting.json")
        self.open_window()

    def open_window(self):
        self.lighting = LightingController(
            lambda: self.light_selection or self.selection, self.open_light, lambda: self.rk, self.listen, lambda: 0.0
        )
        controller = UploadController(
            lambda: self.selection,
            self.open,
            rk_software_running=lambda: self.rk,
            sleep=lambda s: None,
            free_keyboard=self.lighting.release,
            give_back=self.lighting.resume,
        )
        settings = Settings(self.folder / "settings.json", KeyStore(NoKeys()))
        self.window = MainWindow(
            controller,
            self.history,
            settings,
            LibraryStore(self.folder / "library", trash=lambda path: path.unlink()),
            self.lighting,
            self.light_store,
            LibraryStore(self.folder / "last-sent"),
            confirm=self.confirm,
            ask_name=lambda suggested: self.name or suggested,
            tray=self.tray,
        )
        self.window.closed.connect(self.on_closed)
        self.qtbot.addWidget(self.window)
        self.window.show()

    def open(self, device):
        assert all(light.closed for light in self.lights), "clavier encore pris par l'éclairage"
        self.opened.append(device)
        return self.transport

    def listen(self, on_key):
        self.listener = FakeListener(on_key)
        return self.listener

    def open_light(self, device, interrupted):
        self.lights.append(LatestTransport())
        output = WiredOutput(self.lights[-1])
        output.wireless = device is RECEIVER
        return output

    def unplug(self):
        """Câble débranché : il ne reste que le récepteur, qui ne sert qu'à l'éclairage."""
        self.selection, self.light_selection = Selection("wireless_only", None), Selection("ready", RECEIVER)
        self.window.refresh_device()

    def plug(self):
        self.selection, self.light_selection = Selection("ready", S98), None

    @property
    def lit(self):
        """L'éclairage écrit en ce moment sur le clavier simulé."""
        return bool(self.lights) and not self.lights[-1].closed and self.lights[-1].count > 0

    def turn_on(self):
        self.window.show_page("lighting")
        self.window.lighting_panel.switch.click()
        self.qtbot.waitUntil(lambda: self.lit)

    def on_closed(self):
        self.closed += 1

    def gone(self):
        """Fermée pour de bon : ni moteur, ni icône, ni envoi."""
        return (
            not self.window.isVisible()
            and self.closed == 1
            and not light_thread()
            and (self.tray is None or self.tray.removed)
            and not self.window.controller.busy
        )

    def confirm(self, title, text):
        self.questions.append(text)
        return self.answer

    def load(self, clip=None):
        self.window.open_animation(clip or animation("red", "blue"))
        self.qtbot.waitUntil(lambda: self.window.clip is not None)
        self.window.refresh_device()

    def settled_width(self):
        """Largeur minimale, une fois l'aperçu prêt et la mise en page recalculée par Qt."""
        self.qtbot.waitUntil(lambda: not self.window._stale)
        # Qt ne remonte que d'un niveau à la fois : du bas de la fenêtre jusqu'à la fenêtre.
        for widget in (self.window.send_button.parentWidget(), self.window.centralWidget(), self.window):
            widget.layout().activate()
        return self.window.minimumSizeHint().width()

    def click(self):
        self.qtbot.mouseClick(self.window.send_button, Qt.MouseButton.LeftButton)

    def send(self):
        with self.qtbot.waitSignal(self.window.controller.finished):
            self.click()

    def pause_at(self, n):
        reached, release = threading.Event(), threading.Event()

        def script(i, report):
            if i == n:
                reached.set()
                release.wait(5)
            return accept(i, report)

        self.transport = FakeTransport(script)
        return reached, release


@pytest.fixture
def bench(qtbot, tmp_path):
    bench = Bench(qtbot, tmp_path)
    yield bench
    bench.lighting.close()


@pytest.fixture
def tray_bench(qtbot, tmp_path):
    bench = Bench(qtbot, tmp_path, FakeTray())
    yield bench
    bench.lighting.close()


def test_one_click_sends_the_animation_once(bench):
    bench.load()
    assert bench.opened == []
    bench.send()
    assert len(bench.opened) == 1
    assert len(bench.transport.sent) == 432
    assert bench.history.count == 1
    assert bench.questions == []


@pytest.mark.parametrize(
    "selection, text",
    [
        (Selection("absent", None), "Branchez"),
        (Selection("wireless_only", None), "câble"),
        (Selection("unsupported", None), "pris en charge"),
    ],
)
def test_send_is_disabled_with_the_reason(bench, selection, text):
    bench.selection = selection
    bench.load()
    assert not bench.window.send_button.isEnabled()
    assert text in bench.window.reason_label.text()


def test_send_is_disabled_while_rk_software_runs(bench):
    bench.rk = True
    bench.load()
    assert not bench.window.send_button.isEnabled()
    assert "DeviceDriver.exe" in bench.window.reason_label.text()


def test_send_is_disabled_without_animation(bench):
    assert not bench.window.send_button.isEnabled()
    assert bench.window.reason_label.text()


def test_unknown_version_asks_first(bench):
    bench.selection = Selection("unknown_version", replace(S98, version=0x7018))
    bench.load()
    bench.answer = False
    bench.click()
    assert "7018" in bench.questions[0]
    assert bench.opened == []
    bench.answer = True
    bench.send()
    assert len(bench.opened) == 1


def test_identical_content_asks_first(bench):
    bench.load()
    bench.send()
    bench.answer = False
    bench.click()
    assert len(bench.questions) == 1
    assert len(bench.opened) == 1
    bench.load(animation("green"))
    bench.qtbot.waitUntil(lambda: len(bench.window.clip.images) == 1)
    bench.send()
    assert len(bench.questions) == 1
    assert len(bench.opened) == 2


def test_counter_ignores_failures(bench):
    bench.transport = FakeTransport(reject)
    bench.load()
    with bench.qtbot.waitSignal(bench.window.controller.failed):
        bench.click()
    assert bench.history.count == 0
    assert "refusé" in bench.window.message_label.text()
    assert bench.window.send_button.isEnabled()


def test_second_click_does_nothing_and_cancel_works(bench):
    reached, release = bench.pause_at(20)
    bench.load()
    with bench.qtbot.waitSignal(bench.window.controller.finished) as signal:
        bench.click()
        assert reached.wait(5)
        bench.window.send()
        bench.click()
        bench.qtbot.mouseClick(bench.window.cancel_button, Qt.MouseButton.LeftButton)
        release.set()
    assert signal.args == ["cancelled"]
    assert len(bench.opened) == 1
    assert bench.history.count == 0


def test_closing_during_upload_asks_then_cancels(bench):
    reached, release = bench.pause_at(20)
    bench.load()
    bench.click()
    assert reached.wait(5)
    bench.answer = False
    bench.window.close()
    assert bench.window.isVisible() and len(bench.questions) == 1
    bench.answer = True
    bench.window.close()
    assert bench.window.isVisible()
    release.set()
    bench.qtbot.waitUntil(lambda: not bench.window.isVisible())
    assert bench.transport.sent[-1][8] == 0x80
    assert bench.transport.closed


def test_closing_when_idle_does_not_ask(bench):
    bench.window.close()
    assert not bench.window.isVisible() and bench.questions == []


def test_what_was_sent_is_what_was_previewed(bench):
    bench.load(animation((255, 130, 3)))
    assert bench.window.preview.current_image().getpixel((0, 0)) == (255, 130, 0)
    bench.send()
    assert bench.transport.sent[1][8:10].hex() == "fc00"


def test_edits_change_the_result(bench):
    bench.load(animation(*["red", "blue"] * 5))
    bench.window.editor.max_frames.setValue(4)
    bench.qtbot.waitUntil(lambda: len(bench.window.clip.images) == 4)
    assert bench.window.clip.delay_ms == 2500
    bench.window.editor.speed.setValue(200)
    bench.qtbot.waitUntil(lambda: bench.window.clip.delay_ms == 1250)
    assert "4 images" in bench.window.summary_label.text()


def test_send_waits_for_the_preview_to_be_current(bench):
    bench.load(animation(*["red", "blue"] * 5))
    bench.window.editor.max_frames.setValue(4)
    assert not bench.window.send_button.isEnabled()
    bench.qtbot.waitUntil(lambda: bench.window.send_button.isEnabled())
    assert len(bench.window.clip.images) == 4


def test_dropping_a_file_opens_it(bench, tmp_path):
    path = tmp_path / "vert.png"
    Image.new("RGB", (400, 400), (0, 255, 0)).save(path)
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(path))])
    bench.window.dropEvent(
        QDropEvent(
            QPointF(5, 5), Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
        )
    )
    bench.qtbot.waitUntil(lambda: bench.window.clip is not None)
    assert bench.window.clip.images[0].getpixel((160, 86)) == (0, 255, 0)
    assert bench.opened == []


def test_bad_file_shows_a_message_and_keeps_the_current_animation(bench, tmp_path):
    bench.load()
    before = bench.window.clip
    (tmp_path / "a.gif").write_bytes(b"nope")
    bench.window.open_file(tmp_path / "a.gif")
    bench.qtbot.waitUntil(lambda: "image lisible" in bench.window.message_label.text())
    assert bench.window.clip is before


def test_time_button_sends_one_packet(bench):
    bench.window.refresh_device()
    with bench.qtbot.waitSignal(bench.window.controller.finished):
        bench.qtbot.mouseClick(bench.window.time_button, Qt.MouseButton.LeftButton)
    assert [r[1] for r in bench.transport.sent] == [0x0B]
    assert bench.history.count == 0


def test_ui_and_media_do_not_know_the_packets():
    root = Path(rk_gifboard.__file__).parent
    for path in [*root.glob("ui/*.py"), *root.glob("media/*.py")]:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                names = {f"{node.module}.{a.name}" for a in node.names} | {node.module or ""}
                assert not any(n.endswith("packets") for n in names), path


def test_nothing_overlaps_at_the_minimum_size(bench):
    bench.load()
    window = bench.window
    window.resize(window.minimumSize())
    bench.qtbot.wait(50)
    assert window.preview.geometry().bottom() < window.strip.geometry().top()
    assert window.strip.geometry().bottom() < window.editor.geometry().top()


def test_play_button_is_only_for_moving_animations(bench):
    bench.load(animation("red"))
    assert not bench.window.play_button.isEnabled()
    bench.load(animation("red", "blue"))
    bench.qtbot.waitUntil(lambda: bench.window.play_button.isEnabled())


def shades(count, duration=1000):
    return Animation(tuple(Frame(Image.new("RGB", (320, 172), (i * 8, 0, 0)), duration) for i in range(count)), "film")


def test_dragging_a_handle_shows_that_frame_then_trims(bench):
    bench.load(shades(10))
    bench.window.strip.set_trim(4, 9)
    bench.window.strip.trimmed.emit(4, 9)
    bench.qtbot.waitUntil(lambda: bench.window.preview.current_image().getpixel((0, 0))[0] == 33)
    bench.window.strip.released.emit()
    bench.qtbot.waitUntil(lambda: bench.window.clip.sources == (4, 5, 6, 7, 8, 9))
    assert bench.window.editor.trim() == (4, 9)


def test_number_boxes_move_the_handles(bench):
    bench.load(shades(10))
    bench.window.editor.end.setValue(3)
    assert bench.window.strip.trim() == (0, 2)
    bench.qtbot.waitUntil(lambda: bench.window.clip.sources == (0, 1, 2))


def test_shown_frame_can_become_the_start_or_the_end(bench):
    bench.load(shades(10))
    bench.window.strip.picked.emit(3)
    assert not bench.window.player.playing
    bench.window.editor.start_here.click()
    bench.qtbot.waitUntil(lambda: len(bench.window.clip.images) == 7)
    bench.window.strip.picked.emit(6)
    bench.window.editor.end_here.click()
    assert bench.window.editor.trim() == (3, 6)


def test_a_frame_outside_the_trim_can_be_seen_and_chosen(bench):
    bench.load(shades(10))
    bench.window.editor.set_trim(4, 6)
    bench.qtbot.waitUntil(lambda: len(bench.window.clip.images) == 3)
    bench.window.strip.picked.emit(1)
    bench.qtbot.waitUntil(lambda: bench.window.preview.current_image().getpixel((0, 0))[0] == 8)
    bench.window.editor.start_here.click()
    assert bench.window.editor.trim() == (1, 6)


def test_gif_chosen_online_opens_in_the_editor_and_is_not_sent(bench):
    bench.window.show_page("online")
    bench.window.gif_panel.chosen.emit(animation("green"))
    bench.qtbot.waitUntil(lambda: bench.window.clip is not None)
    assert bench.window.pages.currentWidget() is bench.window.workspace
    assert bench.opened == []


def test_keep_then_reopen_with_the_same_settings(bench):
    bench.load(shades(10))
    bench.window.editor.set_trim(2, 5)
    bench.window.editor.saturation.setValue(150)
    saved = bench.window.editor.edit()
    bench.name = "Mon film"
    bench.window.keep_button.click()
    bench.qtbot.waitUntil(lambda: "Mon film" in bench.window.message_label.text())
    bench.load(animation("green"))
    bench.window.show_page("library")
    bench.qtbot.waitUntil(lambda: len(bench.window.library_panel.cards) == 1)
    bench.window.library_panel.cards[0].picture.click()
    bench.qtbot.waitUntil(lambda: bench.window.animation.name == "Mon film")
    assert bench.window.editor.edit() == saved
    assert bench.window.pages.currentWidget() is bench.window.workspace
    assert bench.opened == []


# --- Dernier envoi ---


def reopen(bench):
    bench.window.close()
    bench.open_window()
    return bench.window


def recalled(bench):
    return bench.window.last_button.isEnabled() and not bench.window._last_keeper._running


def test_nothing_to_recall_before_the_first_upload(bench):
    assert not bench.window.last_button.isEnabled()
    assert reopen(bench).animation is None


def test_last_upload_comes_back_at_startup_with_its_settings(bench):
    bench.load(shades(10))
    bench.window.editor.set_trim(2, 5)
    bench.window.editor.saturation.setValue(150)
    bench.qtbot.waitUntil(lambda: not bench.window._stale)
    sent, delay = bench.window.editor.edit(), bench.window.clip.delay_ms
    bench.send()
    bench.qtbot.waitUntil(lambda: recalled(bench))
    window = reopen(bench)
    bench.qtbot.waitUntil(lambda: window.clip is not None)
    assert window.editor.edit() == sent
    assert (len(window.clip.images), window.clip.delay_ms) == (4, delay)
    assert "dernier envoi" in window.file_label.text()
    assert len(bench.opened) == 1  # revoir n'est pas renvoyer


def test_button_brings_the_last_upload_back(bench):
    bench.load(animation("red", "blue"))
    bench.send()
    bench.qtbot.waitUntil(lambda: recalled(bench))
    bench.load(animation("green"))
    bench.window.show_page("lighting")
    bench.window.show_page("editor")
    bench.window.last_button.click()
    bench.qtbot.waitUntil(lambda: len(bench.window.animation.frames) == 2)
    assert "dernier envoi" in bench.window.file_label.text()


def test_what_was_sent_is_kept_even_if_the_editor_moves_on(bench):
    reached, release = bench.pause_at(5)
    bench.load(animation("red", "blue"))
    with bench.qtbot.waitSignal(bench.window.controller.finished):
        bench.click()
        assert reached.wait(5)
        bench.window.open_animation(animation("green"))
        release.set()
    bench.qtbot.waitUntil(lambda: recalled(bench))
    bench.window.last_button.click()
    bench.qtbot.waitUntil(lambda: len(bench.window.animation.frames) == 2)


@pytest.mark.parametrize("ending", ["cancelled", "failed"])
def test_an_unfinished_upload_does_not_replace_the_last_one(bench, ending):
    bench.load(animation("red", "blue"))
    bench.send()
    bench.qtbot.waitUntil(lambda: recalled(bench))
    bench.load(animation("green"))
    bench.qtbot.waitUntil(lambda: len(bench.window.clip.images) == 1)
    if ending == "failed":
        bench.transport = FakeTransport(reject)
        with bench.qtbot.waitSignal(bench.window.controller.failed):
            bench.click()
    else:
        reached, release = bench.pause_at(5)
        with bench.qtbot.waitSignal(bench.window.controller.finished):
            bench.click()
            assert reached.wait(5)
            bench.window.cancel_button.click()
            release.set()
    window = reopen(bench)
    bench.qtbot.waitUntil(lambda: window.animation is not None)
    assert len(window.animation.frames) == 2


def test_sending_the_recalled_upload_again_asks_first(bench):
    bench.load(shades(3))
    bench.send()
    bench.qtbot.waitUntil(lambda: recalled(bench))
    window = reopen(bench)
    bench.qtbot.waitUntil(lambda: window.clip is not None)
    window.refresh_device()
    bench.answer = False
    bench.click()
    assert "dernière envoyée" in bench.questions[-1] and len(bench.opened) == 1


def test_a_new_version_of_the_recalled_upload_is_sent_without_question(bench):
    bench.load(shades(3))
    bench.send()
    bench.qtbot.waitUntil(lambda: recalled(bench))
    window = reopen(bench)
    bench.qtbot.waitUntil(lambda: window.clip is not None)
    for saturation in (20, 180):
        window.editor.saturation.setValue(saturation)
        bench.qtbot.waitUntil(lambda: not window._stale)
        window.refresh_device()
        bench.send()
        bench.qtbot.waitUntil(lambda: recalled(bench))
    assert bench.questions == [] and len(bench.opened) == 3


def test_what_is_sent_is_what_is_kept_even_if_a_file_arrives_during_the_question(bench):
    bench.selection = Selection("unknown_version", replace(S98, version=0x1234))
    bench.load(animation("red", "blue"))

    def confirm(title, text):
        bench.window.open_animation(animation("green"))
        return True

    bench.window._confirm = confirm
    bench.send()
    bench.qtbot.waitUntil(lambda: recalled(bench))
    window = reopen(bench)
    bench.qtbot.waitUntil(lambda: window.animation is not None)
    assert len(window.animation.frames) == 2


def test_the_button_waits_for_the_end_of_the_save(bench, monkeypatch):
    go = threading.Event()
    save = LibraryStore.save

    def slow(store, *args):
        go.wait(5)
        return save(store, *args)

    monkeypatch.setattr(LibraryStore, "save", slow)
    bench.load()
    bench.send()
    assert not bench.window.last_button.isEnabled()
    go.set()
    bench.qtbot.waitUntil(lambda: recalled(bench))


def test_a_save_that_fails_is_told_and_the_older_upload_is_not_shown_instead(bench, monkeypatch):
    bench.load(animation("red", "blue"))
    bench.send()
    bench.qtbot.waitUntil(lambda: recalled(bench))

    def full(*args):
        raise LibraryError("plein")

    monkeypatch.setattr(LibraryStore, "save", full)
    bench.load(animation("green"))
    bench.qtbot.waitUntil(lambda: len(bench.window.clip.images) == 1)
    bench.send()
    bench.qtbot.waitUntil(lambda: "pas pu garder" in bench.window.message_label.text())
    assert not bench.window.last_button.isEnabled()
    window = reopen(bench)
    assert window.animation is None and not window.last_button.isEnabled()


def test_only_the_latest_upload_stays_on_the_disk(bench):
    for color in ("red", "green"):
        bench.load(animation(color))
        bench.qtbot.waitUntil(lambda: not bench.window._stale)
        bench.send()
        bench.qtbot.waitUntil(lambda: recalled(bench))
    assert len(list((bench.folder / "last-sent").iterdir())) == 1


def test_a_very_large_upload_waits_for_a_click(bench, monkeypatch):
    bench.load(animation("red", "blue"))
    bench.send()
    bench.qtbot.waitUntil(lambda: recalled(bench))
    monkeypatch.setattr(main_window, "_LAST_AT_ONCE", 10)
    window = reopen(bench)
    assert "Cliquez" in window.file_label.text() and not window._recaller._running
    window.last_button.click()
    bench.qtbot.waitUntil(lambda: window.animation is not None)


def test_a_file_opened_at_once_wins_over_the_last_upload(bench, tmp_path):
    bench.load(animation("red", "blue"))
    bench.send()
    bench.qtbot.waitUntil(lambda: recalled(bench))
    picture = tmp_path / "vert.png"
    Image.new("RGB", (320, 172), "green").save(picture)
    window = reopen(bench)
    window.open_file(picture)
    bench.qtbot.waitUntil(lambda: window.animation is not None and not window._recaller._running)
    bench.qtbot.wait(50)
    assert len(window.animation.frames) == 1


def test_another_animation_opened_during_the_recall_wins(bench):
    bench.load(animation("red", "blue"))
    bench.send()
    bench.qtbot.waitUntil(lambda: recalled(bench))
    bench.window.last_button.click()
    bench.window.open_animation(animation("green"))
    bench.qtbot.waitUntil(lambda: not bench.window._recaller._running)
    assert len(bench.window.animation.frames) == 1


def test_startup_does_not_pull_the_user_back_to_the_editor(bench):
    bench.load(animation("red", "blue"))
    bench.send()
    bench.qtbot.waitUntil(lambda: recalled(bench))
    window = reopen(bench)
    window.show_page("lighting")
    bench.qtbot.waitUntil(lambda: window.clip is not None)
    assert window.pages.currentWidget() is window.lighting_panel


def test_damaged_last_upload_never_blocks_the_window(bench):
    bench.load()
    bench.send()
    bench.qtbot.waitUntil(lambda: recalled(bench))
    next((bench.folder / "last-sent").iterdir()).write_bytes(b"abime")
    window = reopen(bench)
    bench.qtbot.waitUntil(lambda: not window._recaller._running)
    assert window.animation is None and window.message_label.text() == ""
    window.last_button.click()
    bench.qtbot.waitUntil(lambda: "abîmée" in window.message_label.text())


def test_last_upload_from_the_internet_is_loaded_only_on_demand(bench, monkeypatch):
    online = replace(animation("red", "blue"), origin=Origin("giphy", "abc"))
    asked = []

    def again(kept, provider, fetch):
        asked.append(kept.origin.id)
        return replace(kept, frames=online.frames)

    monkeypatch.setattr(main_window, "fetch_again", again)
    bench.load(online)
    bench.send()
    bench.qtbot.waitUntil(lambda: recalled(bench))
    window = reopen(bench)
    bench.qtbot.waitUntil(lambda: "Internet" in window.file_label.text())
    assert window.animation is None and asked == []
    window.last_button.click()  # sans clé
    bench.qtbot.waitUntil(lambda: "clé" in window.message_label.text())
    monkeypatch.setattr(window.settings, "make_provider", lambda name: object())
    window.last_button.click()
    bench.qtbot.waitUntil(lambda: window.animation is not None)
    assert asked == ["abc"] and len(window.animation.frames) == 2


def test_theme_opens_in_the_editor(bench):
    bench.window.show_page("themes")
    panel = bench.window.theme_panel
    bench.qtbot.waitUntil(lambda: panel.open_button.isEnabled())
    panel.cards[1].click()
    panel.text.setText("Salut")
    bench.qtbot.waitUntil(lambda: panel.open_button.isEnabled())
    panel.open_button.click()
    bench.qtbot.waitUntil(lambda: bench.window.clip is not None)
    assert bench.window.animation.name == "Vagues"
    assert bench.opened == []


def test_unwritable_history_does_not_block_the_window(bench, monkeypatch):
    def full(digest):
        raise OSError("disque plein")

    monkeypatch.setattr(bench.history, "record", full)
    bench.load()
    bench.send()
    bench.qtbot.waitUntil(lambda: bench.window.send_button.isVisible() and bench.window.send_button.isEnabled())
    assert "Envoyé" in bench.window.message_label.text()


def test_long_names_do_not_widen_the_window(bench):
    bench.load(animation("red"))
    before = bench.settled_width()
    bench.load(replace(animation("red"), name="tres long " * 60))
    assert bench.settled_width() == before


def test_names_from_the_internet_are_never_read_as_markup(bench):
    window = bench.window
    labels = [
        window.file_label,
        window.message_label,
        window.gif_panel.heading,
        window.gif_panel.status,
        window.library_panel.status,
    ]
    assert all(label.textFormat() == Qt.TextFormat.PlainText for label in labels)
    assert "<img" not in plain_tooltip("<img src='x'>")


def test_a_key_press_at_startup_sends_nothing(bench):
    bench.window.activateWindow()
    bench.qtbot.waitUntil(lambda: bench.window.focusWidget() is not None)
    assert bench.window.focusWidget() is bench.window.open_button


def test_very_long_image_can_still_fill_the_screen(bench):
    bench.load(Animation((Frame(Image.new("RGB", (3000, 100), "red"), 1000),), "x"))
    bench.window.editor.fill_button.click()
    assert bench.window.preview.knob.value() == bench.window.editor.zoom.value() > 1600
    bench.qtbot.waitUntil(lambda: bench.window.clip.images[0].getpixel((160, 0)) == (255, 0, 0))


# --- Éclairage ---


def light_thread():
    return "eclairage" in [thread.name for thread in threading.enumerate()]


def test_switch_turns_the_light_on_and_off(bench):
    panel = bench.window.lighting_panel
    bench.turn_on()
    panel.switch.click()
    assert bench.lights[-1].closed
    bench.qtbot.waitUntil(lambda: bench.lighting._state == ("off", ""))
    assert not panel.is_on() and len(bench.lights) == 1


def test_settings_reach_the_lit_keyboard(bench):
    bench.turn_on()
    bench.window.lighting_panel.brightness.setValue(0)
    bench.qtbot.waitUntil(lambda: not any(bench.lights[0].last[8:386]))
    assert len(bench.lights) == 1


def test_reactive_listens_only_while_it_lights_the_keyboard(bench):
    panel = bench.window.lighting_panel
    panel.effect_buttons[REACTIVE].click()
    assert not bench.listener.listening
    bench.turn_on()
    bench.qtbot.waitUntil(lambda: bench.listener.listening)
    panel.effect_buttons["fire"].click()
    assert not bench.listener.listening
    panel.effect_buttons[REACTIVE].click()
    assert bench.listener.listening
    panel.switch.click()
    assert not bench.listener.listening


def test_refused_listener_is_explained(bench):
    panel = bench.window.lighting_panel
    bench.listener.refuse = True
    panel.effect_buttons[REACTIVE].click()
    bench.turn_on()
    refused = "Windows refuse la lecture des touches : cliquez sur le clavier dessiné pour voir l'effet."
    bench.qtbot.waitUntil(lambda: panel.status.text() == refused)
    assert panel.is_on() and bench.lit
    panel.effect_buttons["fire"].click()
    assert panel.status.text() == ""


def test_preset_name_is_asked_by_the_window(bench):
    panel = bench.window.lighting_panel
    bench.name = "Mon aurore"
    panel.save_button.click()
    assert list(panel.state.presets) == ["Mon aurore"]


def test_replacing_a_preset_uses_the_window_question(bench):
    panel = bench.window.lighting_panel
    bench.name = "Soir"
    panel.save_button.click()
    panel.effect_buttons["fire"].click()
    bench.answer = False
    panel.save_button.click()
    assert len(bench.questions) == 1 and panel.state.presets["Soir"].effect == "aurora"


def test_questions_are_never_read_as_markup(bench, monkeypatch):
    seen = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: seen.append(box.textFormat()))
    assert bench.window._ask("Titre", "« <b>Soir</b> »") is False
    assert seen == [Qt.TextFormat.PlainText]


def bare_footer(window):
    """La barre du bas ne montre que le message."""
    others = (window.summary_label, window.reason_label, window.count_label, window.send_button)
    hidden = (*others, window.progress, window.cancel_button)
    return window.message_label.isVisible() and not any(widget.isVisible() for widget in hidden)


def test_footer_is_hidden_on_the_lighting_page_except_while_sending(bench):
    reached, release = bench.pause_at(20)
    window = bench.window
    bench.load()
    assert window.footer.isVisible()
    window.show_page("lighting")
    assert not window.footer.isVisible()
    window.refresh_device()
    assert not window.footer.isVisible()
    window.show_page("editor")
    assert window.footer.isVisible() and window.send_button.isVisible()
    with bench.qtbot.waitSignal(window.controller.finished):
        bench.click()
        assert reached.wait(5)
        window.show_page("lighting")
        assert window.footer.isVisible() and window.cancel_button.isVisible()
        assert window.summary_label.isVisible() and window.reason_label.isVisible()
        release.set()


@pytest.mark.parametrize("ending, text", [("done", "Envoyé"), ("rejected", "refusé"), ("cancelled", "annulé")])
def test_upload_result_is_shown_on_the_lighting_page(bench, ending, text):
    reached, release = threading.Event(), threading.Event()

    def script(i, report):
        if i == 20:
            reached.set()
            release.wait(5)
        return (reject if ending == "rejected" and i >= 20 else accept)(i, report)

    window = bench.window
    bench.transport = FakeTransport(script)
    bench.load()
    bench.click()
    assert reached.wait(5)
    window.show_page("lighting")
    if ending == "cancelled":
        window.cancel_button.click()
    release.set()
    bench.qtbot.waitUntil(lambda: window._sent_digest is None)
    assert text in window.message_label.text() and bare_footer(window)
    window.refresh_device()
    window.show_page("lighting")  # déjà sur cette page : rien ne change
    assert bare_footer(window)

    window.show_page("editor")
    assert window.message_label.isVisible() and text in window.message_label.text()
    assert window.summary_label.isVisible() and window.count_label.isVisible() and window.send_button.isVisible()
    window.show_page("lighting")
    assert not window.footer.isVisible()


@pytest.mark.parametrize("freed, text", [(True, "Heure envoyée"), (False, "pas libéré")])
def test_time_result_is_shown_on_the_lighting_page(bench, freed, text):
    window = bench.window
    window.controller._free_keyboard = lambda: freed
    window.show_page("lighting")
    window.time_button.click()
    bench.qtbot.waitUntil(lambda: text in window.message_label.text())
    assert bare_footer(window)
    window.show_page("themes")
    assert window.message_label.isVisible() and window.send_button.isVisible()
    window.show_page("lighting")
    assert not window.footer.isVisible()


def test_new_upload_replaces_the_message(bench):
    window = bench.window
    bench.load()
    window.show_page("lighting")
    window.time_button.click()
    bench.qtbot.waitUntil(lambda: bare_footer(window))
    reached, release = bench.pause_at(20)
    with bench.qtbot.waitSignal(window.controller.finished):
        window.send()
        assert reached.wait(5)
        assert window.cancel_button.isVisible() and not window.message_label.isVisible()
        release.set()
    assert "Envoyé" in window.message_label.text() and bare_footer(window)


def test_light_pauses_during_an_upload_then_comes_back(bench):
    reached, release = bench.pause_at(20)
    panel = bench.window.lighting_panel
    bench.load()
    bench.turn_on()
    bench.window.show_page("editor")
    with bench.qtbot.waitSignal(bench.window.controller.finished) as signal:
        bench.click()
        assert reached.wait(5)
        bench.qtbot.waitUntil(lambda: "pause" in panel.status.text())
        assert panel.is_on() and not bench.lit
        release.set()
    assert signal.args == ["done"]
    bench.qtbot.waitUntil(lambda: bench.lit and panel.status.text() == "")
    assert len(bench.lights) == 2 and panel.is_on()


def test_light_turned_on_during_an_upload_waits_for_its_end(bench):
    reached, release = bench.pause_at(20)
    panel = bench.window.lighting_panel
    bench.load()
    with bench.qtbot.waitSignal(bench.window.controller.finished):
        bench.click()
        assert reached.wait(5)
        panel.switch.click()
        bench.qtbot.waitUntil(lambda: "pause" in panel.status.text())
        assert bench.lights == []
        release.set()
    bench.qtbot.waitUntil(lambda: bench.lit)


def test_rk_software_state_reaches_the_engine(bench):
    panel = bench.window.lighting_panel
    bench.turn_on()
    bench.rk = True
    bench.window.refresh_device()
    bench.qtbot.waitUntil(lambda: "logiciel RK" in panel.status.text())
    assert bench.lights[-1].closed and panel.is_on()
    bench.rk = False
    bench.window.refresh_device()
    bench.qtbot.waitUntil(lambda: bench.lit)


@pytest.mark.parametrize("restore", [False, True])
def test_light_restarts_at_launch_only_if_ticked(bench, restore):
    bench.window.lighting_panel.restore_box.setChecked(restore)
    bench.window.show_page("lighting")
    bench.window.close()
    bench.open_window()
    assert bench.window.lighting_panel.is_on() == restore == light_thread()
    if restore:
        bench.qtbot.waitUntil(lambda: bench.lit)
    assert len(bench.lights) == restore


def test_light_restored_at_launch_respects_the_rk_software(bench):
    bench.window.lighting_panel.restore_box.setChecked(True)
    bench.window.show_page("lighting")
    bench.window.close()
    bench.rk = True
    bench.open_window()
    bench.qtbot.waitUntil(lambda: "logiciel RK" in bench.window.lighting_panel.status.text())
    assert bench.lights == []


def test_closing_turns_the_light_off(bench):
    bench.turn_on()
    bench.window.close()
    assert not bench.window.isVisible() and bench.questions == []
    assert bench.lights[-1].closed and not light_thread()


def test_closing_during_an_upload_never_turns_the_light_back_on(bench):
    reached, release = bench.pause_at(20)
    bench.load()
    bench.turn_on()
    bench.window.show_page("editor")
    bench.click()
    assert reached.wait(5)
    bench.answer = False
    bench.window.close()
    assert bench.window.isVisible() and light_thread()
    bench.answer = True
    bench.window.close()
    assert bench.window.isVisible()
    # Moteur arrêté avant la fin de l'envoi, donc avant que le clavier lui soit rendu.
    assert not light_thread()
    bench.window.lighting_panel.switch.click()
    assert not light_thread()
    release.set()
    bench.qtbot.waitUntil(lambda: not bench.window.isVisible())
    assert bench.transport.sent[-1][8] == 0x80 and bench.transport.closed
    assert not bench.window.lighting_panel.is_on()
    assert len(bench.lights) == 1 and bench.lights[0].closed and not light_thread()


# --- Arrière-plan et fermeture ---


def upload_at(bench, n=20):
    """Un envoi arrêté au milieu, jusqu'à `release.set()`."""
    reached, release = bench.pause_at(n)
    bench.load()
    bench.window.send()
    assert reached.wait(5)
    return release


def test_close_hides_while_the_light_is_on(tray_bench):
    bench, tray = tray_bench, tray_bench.tray
    bench.turn_on()
    bench.window.close()
    assert not bench.window.isVisible() and bench.closed == 0 and bench.questions == []
    assert light_thread() and not tray.removed and tray.explained == 1
    count = bench.lights[-1].count
    bench.qtbot.waitUntil(lambda: bench.lights[-1].count > count)  # l'animation continue
    assert not bench.window.lighting_panel._preview.isActive()

    tray.open_wanted.emit()
    assert bench.window.isVisible() and bench.window.lighting_panel._preview.isActive()
    bench.window.close()
    assert not bench.window.isVisible() and tray.explained == 1
    assert bench.light_store.load().tray_explained


def test_opens_near_the_clock_without_a_window(tray_bench):
    window = tray_bench.window
    window.hide()
    window.open_near_clock()
    tray_bench.qtbot.wait(50)
    assert not window.isVisible() and tray_bench.opened == []
    assert window.windowHandle() is not None  # sinon la fin de session de Windows ne serait pas annoncée
    tray_bench.tray.open_wanted.emit()
    assert window.isVisible()


@pytest.mark.parametrize("comes_back", [True, False])
def test_waits_for_the_notification_area_then_shows_the_window(tray_bench, monkeypatch, comes_back):
    """À l'ouverture de session, la barre des tâches peut arriver après le programme."""
    monkeypatch.setattr(main_window, "_TRAY_WAIT_S", 0.3)
    monkeypatch.setattr(main_window, "_TRAY_RETRY_MS", 20)
    window, tray_bench.tray.usable = tray_bench.window, False
    window.hide()
    window.open_near_clock()
    assert not window.isVisible()
    tray_bench.tray.usable = comes_back
    if comes_back:
        tray_bench.qtbot.wait(500)
        assert not window.isVisible()
    else:
        tray_bench.qtbot.waitUntil(window.isVisible)


def test_shows_the_window_at_once_without_a_tray_icon(bench):
    bench.window.hide()
    bench.window.open_near_clock()
    assert bench.window.isVisible()


def test_quitting_while_waiting_for_the_notification_area(tray_bench, monkeypatch):
    monkeypatch.setattr(main_window, "_TRAY_WAIT_S", 0.05)
    monkeypatch.setattr(main_window, "_TRAY_RETRY_MS", 20)
    tray_bench.tray.usable = False
    tray_bench.window.hide()
    tray_bench.window.open_near_clock()
    tray_bench.window.quit()
    tray_bench.qtbot.wait(200)
    assert tray_bench.gone() and not tray_bench.window.isVisible()


def test_refused_startup_is_explained(bench):
    bench.window.show_page("lighting")
    bench.window.lighting_panel.startup_refused.emit()
    assert bench.window.message_label.text() == messages.STARTUP_REFUSED
    assert bench.window.footer.isVisible()


def test_explanation_is_not_repeated_at_the_next_launch(tray_bench):
    state = tray_bench.light_store.load()
    state.tray_explained = True
    tray_bench.light_store.save(state)
    tray_bench.window.close()
    tray_bench.tray = FakeTray()
    tray_bench.open_window()
    tray_bench.turn_on()
    tray_bench.window.close()
    assert not tray_bench.window.isVisible() and light_thread() and tray_bench.tray.explained == 0


@pytest.mark.parametrize("reason", ["absent", "rk"])
def test_close_hides_while_the_light_waits(tray_bench, reason):
    bench, panel = tray_bench, tray_bench.window.lighting_panel
    if reason == "rk":
        bench.rk = True
        bench.window.refresh_device()
    else:
        bench.selection = Selection("absent", None)
    panel.set_on(True)
    bench.qtbot.waitUntil(lambda: panel.status.text() != "")
    bench.window.close()
    assert not bench.window.isVisible() and bench.closed == 0 and light_thread()
    # La recherche du clavier et du logiciel RK continue sans la fenêtre.
    assert bench.window._device_timer.isActive()
    bench.rk, bench.selection = False, Selection("ready", S98)
    bench.window.refresh_device()
    bench.qtbot.waitUntil(lambda: bench.lit)
    assert not bench.window.isVisible()


def test_close_quits_when_the_light_is_off(tray_bench):
    tray_bench.window.close()
    assert tray_bench.gone() and tray_bench.questions == [] and tray_bench.tray.explained == 0


def test_close_quits_without_a_notification_area(tray_bench):
    tray_bench.tray.usable = False
    tray_bench.turn_on()
    tray_bench.window.close()
    assert tray_bench.gone() and tray_bench.tray.explained == 0


@pytest.mark.parametrize("leave", ["close", "quit", "end_session"])
def test_no_listener_left_after_quit(bench, leave):
    bench.window.lighting_panel.effect_buttons[REACTIVE].click()
    bench.turn_on()
    bench.qtbot.waitUntil(lambda: bench.listener.listening)
    bench.listener.last = 5
    getattr(bench.window, leave)()
    assert bench.gone() and not bench.listener.listening and bench.lighting.ripples.current() == ()
    bench.qtbot.wait(50)  # annonces du moteur encore en route
    assert not bench.listener.listening and bench.listener.starts == 1


def test_listening_goes_on_near_the_clock_then_stops(tray_bench):
    tray_bench.window.lighting_panel.effect_buttons[REACTIVE].click()
    tray_bench.turn_on()
    tray_bench.qtbot.waitUntil(lambda: tray_bench.listener.listening)
    tray_bench.window.close()
    assert not tray_bench.window.isVisible() and tray_bench.listener.listening
    tray_bench.tray.quit_wanted.emit()
    assert tray_bench.gone() and not tray_bench.listener.listening


@pytest.mark.parametrize("hidden", [False, True])
def test_tray_quit_stops_the_engine(tray_bench, hidden):
    tray_bench.turn_on()
    if hidden:
        tray_bench.window.close()
    tray_bench.tray.quit_wanted.emit()
    assert tray_bench.gone() and tray_bench.lights[-1].closed and tray_bench.questions == []


def test_tray_switch_follows_the_light(tray_bench):
    bench, tray = tray_bench, tray_bench.tray
    tray.switch_wanted.emit()
    bench.qtbot.waitUntil(lambda: bench.lit)
    assert tray.on
    bench.window.close()
    tray.switch_wanted.emit()
    assert not tray.on and bench.lights[-1].closed
    # Éteint depuis l'icône : le programme reste là, et peut être rouvert.
    assert bench.closed == 0 and not tray.removed and not bench.window.isVisible()
    tray.open_wanted.emit()
    assert bench.window.isVisible()


def test_tray_follows_a_light_stopped_by_an_error(tray_bench):
    tray_bench.turn_on()
    tray_bench.lighting._engine._give_up()
    tray_bench.qtbot.waitUntil(lambda: not tray_bench.tray.on)
    assert not tray_bench.window.lighting_panel.is_on()


@pytest.mark.parametrize("state", ["hidden", "minimized", "visible"])
def test_light_stopped_by_an_error_is_told_by_the_icon_only_without_the_window(tray_bench, state):
    bench, panel = tray_bench, tray_bench.window.lighting_panel

    def broken(report):
        raise RuntimeError("imprévu")

    bench.turn_on()
    if state == "hidden":
        bench.window.close()
    elif state == "minimized":
        bench.window.showMinimized()
    bench.lights[-1].send = broken
    bench.qtbot.waitUntil(lambda: not panel.is_on())
    text = "L'éclairage s'est arrêté à cause d'une erreur imprévue. Rallumez-le."
    assert panel.status.text() == text
    assert bench.tray.light_errors == ([] if state == "visible" else [text])
    assert bench.tray.reports == [] and bench.closed == 0


def test_light_switched_off_is_not_told_as_an_error(tray_bench):
    tray_bench.turn_on()
    tray_bench.window.close()
    tray_bench.tray.switch_wanted.emit()
    tray_bench.qtbot.waitUntil(lambda: tray_bench.lighting._state == ("off", ""))
    assert tray_bench.tray.light_errors == []


def test_light_error_without_an_icon_is_only_written_on_the_page(bench):
    bench.turn_on()
    bench.window.showMinimized()
    bench.lighting._engine._give_up()
    bench.qtbot.waitUntil(lambda: bench.window.lighting_panel.status.text() != "")


def test_tray_shows_a_light_restored_at_launch(tray_bench):
    tray_bench.window.lighting_panel.restore_box.setChecked(True)
    tray_bench.window.close()
    tray_bench.tray = FakeTray()
    tray_bench.open_window()
    assert tray_bench.tray.on


def test_opening_restores_a_minimised_window(tray_bench):
    tray_bench.window.showMinimized()
    tray_bench.tray.open_wanted.emit()
    assert tray_bench.window.isVisible() and not tray_bench.window.isMinimized()


def test_upload_goes_on_while_hidden(tray_bench):
    bench = tray_bench
    bench.turn_on()
    release = upload_at(bench)
    bench.window.close()
    assert not bench.window.isVisible() and bench.questions == []
    with bench.qtbot.waitSignal(bench.window.controller.finished) as signal:
        release.set()
    assert signal.args == ["done"] and bench.history.count == 1
    bench.qtbot.waitUntil(lambda: bench.lit)
    assert not bench.window.isVisible() and bench.closed == 0


def finish_upload(bench, ending):
    """Un envoi mené jusqu'à sa fin. La fenêtre est déjà dans l'état voulu."""
    reached, release = threading.Event(), threading.Event()

    def script(i, report):
        if i == 20:
            reached.set()
            release.wait(5)
        return (reject if ending == "rejected" and i >= 20 else accept)(i, report)

    bench.transport = FakeTransport(script)
    bench.window.send()
    assert reached.wait(5)
    if ending == "cancelled":
        bench.window._cancel()
    release.set()
    bench.qtbot.waitUntil(lambda: bench.window._sent_digest is None)


@pytest.mark.parametrize("state", ["hidden", "minimized", "visible"])
@pytest.mark.parametrize("ending", ["done", "rejected", "cancelled"])
def test_upload_result_is_told_by_the_icon_only_without_the_window(tray_bench, state, ending):
    bench = tray_bench
    bench.load()
    if state == "hidden":
        bench.turn_on()
        bench.window.close()
    elif state == "minimized":
        bench.window.showMinimized()
    finish_upload(bench, ending)
    text = bench.window.message_label.text()
    assert text and bench.tray.reports == ([] if state == "visible" else [(text, ending == "rejected")])


@pytest.mark.parametrize("freed", [True, False])
def test_time_update_is_never_told_by_the_icon(tray_bench, freed):
    window = tray_bench.window
    window.controller._free_keyboard = lambda: freed
    window.showMinimized()
    window._set_time()
    tray_bench.qtbot.waitUntil(lambda: window.message_label.text() != "")
    assert tray_bench.tray.reports == []


@pytest.mark.parametrize("ending", ["done", "rejected"])
def test_hidden_result_without_an_icon_changes_nothing(bench, ending):
    bench.load()
    bench.window.showMinimized()
    finish_upload(bench, ending)
    assert bench.window.message_label.text()


@pytest.mark.parametrize("hidden", [False, True])
def test_quit_during_upload_asks_first(tray_bench, hidden):
    bench = tray_bench
    bench.turn_on()
    release = upload_at(bench)
    if hidden:
        bench.window.close()
    bench.answer = False
    bench.tray.quit_wanted.emit()
    assert len(bench.questions) == 1 and bench.closed == 0
    assert bench.window.isVisible() and light_thread() and bench.window.controller.busy
    bench.window.close()  # « Quitter » refusé est oublié : la croix cache de nouveau
    assert not bench.window.isVisible() and len(bench.questions) == 1
    bench.answer = True
    bench.tray.quit_wanted.emit()
    assert len(bench.questions) == 2 and bench.window.isVisible() and not light_thread()
    bench.qtbot.waitUntil(lambda: not bench.window.lighting_panel.is_on())
    # Annulation en cours : plus de question, plus d'éclairage, et la croix ne cache rien.
    bench.tray.quit_wanted.emit()
    bench.tray.switch_wanted.emit()
    bench.window.close()
    assert len(bench.questions) == 2 and bench.window.isVisible() and not bench.window.lighting_panel.is_on()
    release.set()
    bench.qtbot.waitUntil(bench.gone)
    assert bench.transport.sent[-1][8] == 0x80 and bench.transport.closed


def test_quit_while_the_question_is_shown_does_not_ask_again(tray_bench):
    bench = tray_bench
    release = upload_at(bench)

    def confirm(title, text):
        bench.questions.append(text)
        bench.tray.quit_wanted.emit()
        return False

    bench.window._confirm = confirm
    bench.window.close()
    assert len(bench.questions) == 1 and bench.window.isVisible() and bench.closed == 0
    release.set()
    bench.qtbot.waitUntil(lambda: bench.history.count == 1)


@pytest.mark.parametrize("answer", ["Oui", "Non"])
def test_upload_ending_while_the_real_question_is_shown(bench, answer):
    release = upload_at(bench)
    window = bench.window
    window._confirm = window._ask
    asked = []

    def reply():
        box = QApplication.activeModalWidget()
        if not isinstance(box, QMessageBox):
            return
        if not asked:
            asked.append(box.text())
            release.set()
        elif window._sent_digest is None:  # la fin de l'envoi a été traitée derrière la question
            next(button for button in box.buttons() if button.text() == answer).click()

    timer = QTimer(interval=5)
    timer.timeout.connect(reply)
    timer.start()
    window.close()
    timer.stop()
    assert len(asked) == 1 and bench.history.count == 1
    assert window.isVisible() == (answer == "Non")
    assert bench.gone() == (answer == "Oui")


@pytest.mark.parametrize("hidden", [False, True])
def test_windows_shutdown_is_not_blocked(tray_bench, hidden):
    tray_bench.turn_on()
    if hidden:
        tray_bench.window.close()
    tray_bench.window.end_session()
    assert tray_bench.gone() and tray_bench.questions == []
    assert tray_bench.window.close()  # Qt ferme encore les fenêtres après : accepté


def test_windows_shutdown_cancels_the_upload_cleanly(tray_bench):
    bench = tray_bench
    bench.turn_on()
    release = upload_at(bench)
    # L'envoi reprend une fois l'annulation demandée, pendant que l'interface attend.
    cancel = bench.window.controller.cancel
    bench.window.controller.cancel = lambda: (cancel(), release.set())
    bench.window.end_session()
    assert bench.gone() and bench.questions == []
    assert bench.transport.sent[-1][8] == 0x80 and bench.transport.closed


def test_windows_shutdown_does_not_wait_for_a_stuck_upload(tray_bench, monkeypatch):
    bench = tray_bench
    monkeypatch.setattr("rk_gifboard.ui.main_window._SESSION_END_S", 0.05)
    release = upload_at(bench)
    bench.window.end_session()
    assert not bench.window.isVisible() and bench.closed == 1 and bench.questions == []
    with bench.qtbot.waitSignal(bench.window.controller.finished) as signal:
        release.set()
    assert signal.args == ["cancelled"] and bench.gone()


def test_windows_shutdown_shares_one_deadline(tray_bench, monkeypatch):
    """Lumière et envoi bloqués ensemble : l'envoi est annulé d'abord, et les attentes ne s'ajoutent pas."""
    monkeypatch.setattr("rk_gifboard.ui.main_window._SESSION_END_S", 0.2)
    window, steps, waits = tray_bench.window, [], []
    now = [100.0]
    monkeypatch.setattr("rk_gifboard.ui.main_window.time.monotonic", lambda: now[0])

    def blocked(name):
        def wait(timeout_s=0.0):
            steps.append(name)
            waits.append(timeout_s)
            now[0] += timeout_s
            return False

        return wait

    monkeypatch.setattr(window.controller, "cancel", lambda: steps.append("cancel"))
    monkeypatch.setattr(window.controller, "wait", blocked("upload"))
    monkeypatch.setattr(window.lighting, "close", blocked("light"))
    window.end_session()
    assert steps[:3] == ["cancel", "light", "upload"]
    assert sum(waits) == pytest.approx(0.2)
    assert tray_bench.closed == 1 and not window.isVisible()


def test_light_never_comes_back_after_a_shutdown_during_an_upload(tray_bench, monkeypatch):
    bench = tray_bench
    monkeypatch.setattr("rk_gifboard.lighting.engine._RESUME_S", 0)
    bench.turn_on()
    release = upload_at(bench)
    cancel = bench.window.controller.cancel
    bench.window.controller.cancel = lambda: (cancel(), release.set())
    bench.window.end_session()
    assert bench.gone() and all(light.closed for light in bench.lights)


@pytest.mark.parametrize("way", ["quit", "session"])
def test_closing_is_announced_before_waiting_for_the_upload(tray_bench, monkeypatch, way):
    bench, busy = tray_bench, []
    monkeypatch.setattr("rk_gifboard.ui.main_window._SESSION_END_S", 0.05)
    release = upload_at(bench)
    bench.window.closing.connect(lambda: busy.append(bench.window.controller.busy))
    getattr(bench.window, "quit" if way == "quit" else "end_session")()
    assert busy == [True]
    release.set()
    bench.qtbot.waitUntil(bench.gone)
    assert busy == [True]


def test_refused_closing_is_not_announced(tray_bench):
    bench, announced = tray_bench, []
    bench.window.closing.connect(lambda: announced.append(1))
    release = upload_at(bench)
    bench.answer = False
    bench.window.close()
    assert announced == []
    release.set()
    bench.qtbot.waitUntil(lambda: bench.history.count == 1)


def test_windows_shutdown_while_the_question_is_shown(tray_bench):
    bench = tray_bench
    release = upload_at(bench)

    def confirm(title, text):
        release.set()
        bench.window.end_session()
        return False  # Qt ferme la question sans réponse

    bench.window._confirm = confirm
    bench.window.close()
    assert bench.gone()


def test_file_from_a_second_launch_opens_in_the_hidden_window(tray_bench, tmp_path):
    bench = tray_bench
    Image.new("RGB", (400, 400), (0, 255, 0)).save(tmp_path / "vert.png")
    bench.turn_on()
    bench.window.close()
    bench.window.open_again(str(tmp_path / "vert.png"))
    assert bench.window.isVisible()
    bench.qtbot.waitUntil(lambda: bench.window.clip is not None)
    assert bench.window.animation.name.startswith("vert") and bench.opened == []


def test_a_network_file_from_a_second_launch_is_refused_with_a_message(tray_bench):
    window = tray_bench.window
    window.refuse_network_file()
    assert window.message_label.text() == "Ce fichier est sur le réseau : ouvrez-le depuis la fenêtre."
    assert not window.message_label.isHidden() and window.animation is None


def test_second_launch_without_a_file_keeps_the_current_animation(tray_bench):
    tray_bench.load()
    before = tray_bench.window.clip
    tray_bench.window.open_again("")
    assert tray_bench.window.clip is before and tray_bench.window.message_label.text() == ""


def test_a_file_arriving_during_the_name_question_is_not_kept_instead(bench):
    bench.load(animation("red"))
    kept = bench.window.animation

    def ask(suggested):
        bench.window.open_animation(replace(animation("green"), name="autre"))
        return "Mon rouge"

    saved = []
    bench.window._ask_name = ask
    bench.window.library.save = lambda name, animation, edit: saved.append((name, animation))
    bench.window.keep_button.click()
    bench.qtbot.waitUntil(lambda: saved != [])
    assert saved == [("Mon rouge", kept)]


# --- Sans fil ---


def test_wireless_light_is_told_and_the_upload_still_wants_the_cable(bench):
    bench.load()
    bench.unplug()
    bench.turn_on()
    panel = bench.window.lighting_panel
    bench.qtbot.waitUntil(lambda: panel.status.text() == messages.LIGHTING["wireless"])
    assert bench.window.device_label.text() == "S98 en sans fil"
    bench.window.show_page("editor")
    assert not bench.window.send_button.isEnabled() and not bench.window.time_button.isEnabled()
    assert "câble" in bench.window.reason_label.text()


def test_light_moves_to_the_cable_seen_by_the_window(bench):
    bench.unplug()
    bench.turn_on()
    bench.plug()
    bench.window.refresh_device()
    bench.qtbot.waitUntil(lambda: len(bench.lights) == 2 and bench.lit)
    assert bench.lights[0].closed and bench.window.device_label.text() == "S98 branché en USB"
    bench.qtbot.waitUntil(lambda: bench.window.lighting_panel.status.text() == "")
    for _ in range(3):
        bench.window.refresh_device()
    assert len(bench.lights) == 2


def test_upload_takes_the_keyboard_from_the_wireless_light(bench):
    bench.load()
    bench.unplug()
    bench.turn_on()
    bench.plug()  # la fenêtre ne le sait pas encore : l'envoi le découvre
    bench.window.show_page("editor")
    with bench.qtbot.waitSignal(bench.window.controller.finished) as signal:
        bench.window.send()  # `open` vérifie que l'éclairage a tout rendu
    assert signal.args == ["done"] and bench.opened == [S98]
    bench.qtbot.waitUntil(lambda: bench.lit)
    bench.qtbot.waitUntil(lambda: bench.window.lighting_panel.status.text() == "")
