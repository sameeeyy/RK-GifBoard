import threading

import pytest
from PIL import Image

from rk_gifboard.lighting.output import WiredOutput
from rk_gifboard.lighting.settings import LightSettings
from rk_gifboard.protocol.discovery import DeviceInfo, Selection
from rk_gifboard.protocol.transport import DeviceGone, FakeTransport, LatestTransport, accept, reject
from rk_gifboard.ui.lighting_controller import LightingController
from rk_gifboard.ui.upload_controller import UploadController
from tests.ui.test_lighting_controller import FakeListener

S98 = DeviceInfo(b"s98", 0x0241, 0x7017, 0xFF02, 0x0002, 520, 8)
IMAGES = (Image.new("RGB", (320, 172), "red"),)


class Bench:
    def __init__(self):
        self.selection, self.rk, self.transport, self.opened = Selection("ready", S98), False, FakeTransport(), []
        self.controller = UploadController(
            lambda: self.selection, self.open, rk_software_running=lambda: self.rk, sleep=lambda s: None
        )

    def open(self, device):
        self.opened.append(device)
        return self.transport


@pytest.fixture
def bench(qtbot):
    return Bench()


def test_success(bench, qtbot):
    steps = []
    bench.controller.progress.connect(lambda done, total: steps.append((done, total)))
    with qtbot.waitSignal(bench.controller.finished) as signal:
        assert bench.controller.start(IMAGES, 1000, S98)
        assert bench.controller.busy
    assert signal.args == ["done"]
    assert steps[-1] == (215, 215)
    assert len(bench.transport.sent) == 217
    assert bench.transport.sent[1][8:10] == b"\xf8\x00"
    assert bench.transport.closed and not bench.controller.busy


def test_failure_gives_the_reason(bench, qtbot):
    bench.transport = FakeTransport(reject)
    with qtbot.waitSignal(bench.controller.failed) as signal:
        bench.controller.start(IMAGES, 1000, S98)
    assert signal.args == ["rejected"]
    assert bench.transport.closed and not bench.controller.busy


def test_cancel_stops_and_second_start_is_ignored(bench, qtbot):
    reached, release = threading.Event(), threading.Event()

    def pause(i, report):
        if i == 20:
            reached.set()
            release.wait(5)
        return accept(i, report)

    bench.transport = FakeTransport(pause)
    with qtbot.waitSignal(bench.controller.finished) as signal:
        bench.controller.start(IMAGES, 1000, S98)
        assert reached.wait(5)
        assert not bench.controller.start(IMAGES, 1000, S98)
        assert not bench.controller.set_time(S98)
        bench.controller.cancel()
        release.set()
    assert signal.args == ["cancelled"]
    assert len(bench.opened) == 1
    assert bench.transport.sent[-1][8] == 0x80


@pytest.mark.parametrize(
    "change, reason", [({"rk": True}, "rk_running"), ({"selection": Selection("absent", None)}, "changed")]
)
def test_nothing_is_opened_if_the_situation_changed(bench, qtbot, change, reason):
    vars(bench).update(change)
    with qtbot.waitSignal(bench.controller.failed) as signal:
        bench.controller.start(IMAGES, 1000, S98)
    assert signal.args == [reason]
    assert bench.opened == []


def test_open_failure(bench, qtbot):
    def gone(device):
        raise DeviceGone()

    bench.controller = UploadController(lambda: bench.selection, gone, rk_software_running=lambda: False)
    with qtbot.waitSignal(bench.controller.failed) as signal:
        bench.controller.start(IMAGES, 1000, S98)
    assert signal.args == ["open"]


def test_unexpected_error_frees_the_controller(bench, qtbot):
    with qtbot.waitSignal(bench.controller.failed) as signal:
        bench.controller.start((Image.new("RGB", (5, 5)),), 1000, S98)
    assert signal.args == ["internal"]
    assert bench.transport.sent == [] and not bench.controller.busy


def test_set_time_sends_one_packet(bench, qtbot):
    with qtbot.waitSignal(bench.controller.finished) as signal:
        assert bench.controller.set_time(S98)
    assert signal.args == ["time"]
    assert [r[1] for r in bench.transport.sent] == [0x0B]


# --- Partage du clavier avec l'éclairage ---


class Shared:
    """Note l'ordre des étapes d'un envoi et le fil de chacune."""

    def __init__(self, script=accept):
        self.log, self.threads = [], set()
        self.selection, self.rk, self.freed = Selection("ready", S98), False, True
        self.transport = FakeTransport(script)
        self.transport.close = lambda: self.note("close")
        self.open_error = self.free_error = self.back_error = None
        self.controller = UploadController(
            lambda: self.selection,
            self.open,
            rk_software_running=lambda: self.rk,
            sleep=lambda s: None,
            free_keyboard=self.free,
            give_back=self.give_back,
        )

    def note(self, step, error=None):
        self.log.append(step)
        self.threads.add(threading.current_thread())
        if error:
            raise error

    def open(self, device):
        self.note("open", self.open_error)
        return self.transport

    def free(self):
        self.note("free", self.free_error)
        return self.freed

    def give_back(self):
        # Encore occupé : un envoi suivant ne peut pas demander le clavier avant qu'il soit rendu.
        assert self.controller.busy
        self.note("give_back", self.back_error)

    def run(self, qtbot, images=IMAGES):
        """Un envoi complet. Rend le résultat, réussite ou échec."""
        results = []
        self.controller.finished.connect(results.append)
        self.controller.failed.connect(results.append)
        assert self.controller.start(images, 1000, S98)
        qtbot.waitUntil(lambda: bool(results))
        assert not self.controller.busy
        return results


@pytest.mark.parametrize("ending", ["done", "rejected", "cancelled", "unplugged", "internal"])
def test_keyboard_is_freed_then_given_back(qtbot, ending):
    def script(i, report):
        if i == 20:
            if ending == "cancelled":
                shared.controller.cancel()
            elif ending == "unplugged":
                raise DeviceGone()
            elif ending == "internal":
                raise RuntimeError("imprévu")
        return (reject if ending == "rejected" and i >= 20 else accept)(i, report)

    shared = Shared(script)
    assert shared.run(qtbot) == [ending]
    assert shared.log == ["free", "open", "close", "give_back"]
    assert len(shared.threads) == 1 and threading.main_thread() not in shared.threads


@pytest.mark.parametrize(
    "change, reason",
    [({"rk": True}, "rk_running"), ({"selection": Selection("absent", None)}, "changed")],
)
def test_keyboard_is_given_back_after_a_refusal(qtbot, change, reason):
    shared = Shared()
    vars(shared).update(change)
    assert shared.run(qtbot) == [reason]
    assert shared.log == ["free", "give_back"]


def test_keyboard_is_given_back_when_opening_fails(qtbot):
    shared = Shared()
    shared.open_error = DeviceGone()
    assert shared.run(qtbot) == ["open"]
    assert shared.log == ["free", "open", "give_back"]


def test_upload_refused_when_lighting_does_not_release(qtbot):
    shared = Shared()
    shared.freed = False
    assert shared.run(qtbot) == ["lighting"]
    assert shared.log == ["free", "give_back"]
    assert shared.transport.sent == []


def test_error_while_freeing_opens_nothing(qtbot):
    shared = Shared()
    shared.free_error = RuntimeError("imprévu")
    assert shared.run(qtbot) == ["internal"]
    assert shared.log == ["free", "give_back"]


def test_error_before_freeing_still_gives_back_once(qtbot):
    shared = Shared()
    assert shared.run(qtbot, (Image.new("RGB", (5, 5)),)) == ["internal"]
    assert shared.log == ["give_back"]


def test_error_while_giving_back_does_not_hide_the_result(qtbot):
    shared = Shared()
    shared.back_error = RuntimeError("imprévu")
    assert shared.run(qtbot) == ["done"]


def test_set_time_also_frees_the_keyboard(qtbot):
    shared = Shared()
    with qtbot.waitSignal(shared.controller.finished) as signal:
        assert shared.controller.set_time(S98)
    assert signal.args == ["time"]
    assert shared.log == ["free", "open", "close", "give_back"]


class OneKeyboard:
    """Un seul clavier pour l'éclairage et l'écran : l'ouvrir deux fois à la fois est une erreur."""

    def __init__(self):
        self.lock, self.opened_by, self.history = threading.Lock(), None, []
        self.on_light = lambda: None
        self.rk = lambda: False
        self.lighting = LightingController(
            lambda: Selection("ready", S98),
            lambda device, interrupted: WiredOutput(self.open("light")),
            lambda: self.rk(),
            FakeListener,
            lambda: 0.0,
        )
        self.freeing = threading.Event()
        self.controller = UploadController(
            lambda: Selection("ready", S98),
            lambda device: self.open("screen"),
            rk_software_running=lambda: False,
            sleep=lambda s: None,
            free_keyboard=self.free,
            give_back=self.lighting.resume,
        )

    def free(self):
        self.freeing.set()
        return self.lighting.release()

    def open(self, user):
        with self.lock:
            assert self.opened_by is None, f"{user} ouvre le clavier déjà pris par {self.opened_by}"
            self.opened_by = user
            self.history.append(user)
        transport = FakeTransport() if user == "screen" else LatestTransport()
        send, close = transport.send, transport.close

        def checked_send(report):
            assert self.opened_by == user
            if user == "light":
                self.on_light()
            send(report)

        def checked_close():
            close()
            self.opened_by = None

        transport.send, transport.close = checked_send, checked_close
        return transport


@pytest.fixture
def one_keyboard(qtbot):
    one = OneKeyboard()
    yield one
    one.on_light = lambda: None
    one.lighting.close()
    assert one.opened_by is None


def hold_a_light_write(one):
    """Allume et bloque une écriture. Rend l'événement qui la laisse finir."""
    writing, release = threading.Event(), threading.Event()

    def hold():
        writing.set()
        release.wait(10)

    one.on_light = hold
    one.lighting.start(LightSettings("waves", ((255, 0, 0),)))
    assert writing.wait(5)
    return release


def test_upload_during_a_light_write_succeeds(one_keyboard, qtbot):
    release = hold_a_light_write(one_keyboard)
    with qtbot.waitSignal(one_keyboard.controller.finished) as signal:
        assert one_keyboard.controller.start(IMAGES, 1000, S98)
        assert one_keyboard.freeing.wait(5)
        assert one_keyboard.history == ["light"]
        release.set()
    assert signal.args == ["done"]
    qtbot.waitUntil(lambda: one_keyboard.history == ["light", "screen", "light"])


def test_light_comes_back_after_a_write_that_never_let_go(one_keyboard, qtbot):
    release = hold_a_light_write(one_keyboard)
    with qtbot.waitSignal(one_keyboard.controller.failed) as signal:
        assert one_keyboard.controller.start(IMAGES, 1000, S98)
    assert signal.args == ["lighting"]
    release.set()
    qtbot.waitUntil(lambda: one_keyboard.history == ["light", "light"])


def test_rk_software_is_checked_by_the_worker_before_giving_back(one_keyboard, qtbot):
    checks = []

    def check():
        checks.append((threading.current_thread(), one_keyboard.controller.busy, one_keyboard.opened_by))
        raise RuntimeError("imprévu")

    one_keyboard.lighting.start(LightSettings("waves", ((255, 0, 0),)))
    qtbot.waitUntil(lambda: one_keyboard.history == ["light"])
    one_keyboard.rk = check
    with qtbot.waitSignal(one_keyboard.controller.finished) as signal:
        assert one_keyboard.controller.start(IMAGES, 1000, S98)
    # Clavier fermé et envoi encore en cours. L'échec n'empêche ni la fin de l'envoi, ni le retour de l'éclairage.
    [(thread, busy, opened_by)] = checks
    assert thread is not threading.main_thread() and busy and opened_by is None
    assert signal.args == ["done"] and not one_keyboard.controller.busy
    qtbot.waitUntil(lambda: one_keyboard.history == ["light", "screen", "light"])
