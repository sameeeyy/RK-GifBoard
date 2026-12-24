import threading

import pytest
from PySide6.QtCore import Qt

from rk_gifboard.lighting.output import WiredOutput
from rk_gifboard.lighting.settings import REACTIVE, LightSettings
from rk_gifboard.protocol.discovery import DeviceInfo, Selection
from rk_gifboard.protocol.transport import LatestTransport
from rk_gifboard.ui.lighting_controller import LightingController

S98 = DeviceInfo(b"s98", 0x0241, 0x7017, 0xFF02, 0x0002, 520, 8)
WAVES = LightSettings("waves", ((255, 0, 0), (0, 0, 255)))
TYPING = LightSettings(REACTIVE, ((255, 0, 0),), brightness=100)
ON, OFF, PAUSED, RK_RUNNING = ("on", ""), ("off", ""), ("paused", ""), ("waiting", "rk_running")
FAILED = ("off", "error")
WIRELESS, IDLE = ("on", "wireless"), ("waiting", "idle")
RECEIVER = DeviceInfo(b"recepteur", 0x0150, 0x0100, 0xFF02, 0x0002, 0, 64)


class FakeListener:
    """Écoute simulée : aucun test ne lit les vraies frappes."""

    def __init__(self, on_key):
        self._on_key = on_key
        self.listening = self.refuse = False
        self.starts = 0
        self.last = None  # touche frappée juste avant l'arrêt
        self.on_stop = lambda: None

    def start(self):
        if self.listening:
            return True
        self.starts += 1
        self.listening = not self.refuse
        return self.listening

    def stop(self):
        self.on_stop()
        if self.listening and self.last is not None:
            self._on_key(self.last)
        self.listening = False

    def press(self, key):
        assert self.listening
        self._on_key(key)


class Bench:
    def __init__(self, qtbot):
        self.qtbot, self.selection, self.keyboards, self.rk = qtbot, Selection("ready", S98), [], lambda: False
        self.make = LatestTransport
        self.states, self.threads = [], set()
        self.idle = 0.0
        self.lighting = LightingController(
            lambda: self.selection, self.open, lambda: self.rk(), self.listen, lambda: self.idle
        )
        self.lighting.state_changed.connect(self.on_state)
        self.refusals = []
        self.lighting.keys_refused.connect(self.refusals.append)

    def open(self, device, interrupted):
        self.keyboards.append(self.make())
        output = WiredOutput(self.keyboards[-1])
        output.wireless = device is RECEIVER
        return output

    def listen(self, on_key):
        self.listener = FakeListener(on_key)
        return self.listener

    def on_state(self, state, reason):
        self.states.append((state, reason))
        self.threads.add(threading.current_thread())

    def until_state(self, state):
        self.qtbot.waitUntil(lambda: self.states[-1:] == [state])

    def announced(self, state):
        """Événement levé par le fil du moteur dès qu'il annonce `state`, avant que l'interface ne le sache."""
        event = threading.Event()
        self.lighting._announced.connect(
            lambda *seen: event.set() if seen == state else None, Qt.ConnectionType.DirectConnection
        )
        return event


@pytest.fixture
def bench(qtbot):
    bench = Bench(qtbot)
    yield bench
    bench.lighting.close()
    assert "eclairage" not in [thread.name for thread in threading.enumerate()]
    assert all(keyboard.closed for keyboard in bench.keyboards)


def test_states_reach_the_interface_thread(bench):
    bench.lighting.start(WAVES)
    bench.until_state(ON)
    bench.lighting.stop()
    assert bench.keyboards[0].closed
    bench.until_state(OFF)
    assert bench.states == [ON, OFF]
    assert bench.threads == {threading.main_thread()}


def test_release_then_resume(bench):
    bench.lighting.start(WAVES)
    bench.until_state(ON)
    assert bench.lighting.release()
    assert bench.keyboards[0].closed
    bench.until_state(PAUSED)
    bench.lighting.resume()
    bench.until_state(ON)
    assert len(bench.keyboards) == 2


def test_rk_software_opened_during_the_pause_is_seen_before_resuming(bench):
    bench.lighting.start(WAVES)
    bench.until_state(ON)
    assert bench.lighting.release()
    bench.until_state(PAUSED)
    bench.rk = lambda: True
    bench.lighting.resume()
    bench.qtbot.waitUntil(lambda: bench.states[-1] != PAUSED)
    assert bench.states[-1] == RK_RUNNING and len(bench.keyboards) == 1


def test_resume_checks_the_rk_software_first(bench, monkeypatch):
    steps = []
    bench.rk = lambda: steps.append("check") or True
    monkeypatch.setattr(bench.lighting._engine, "set_rk_running", lambda running: steps.append(running))
    monkeypatch.setattr(bench.lighting._engine, "resume", lambda: steps.append("resume"))
    bench.lighting.resume()
    assert steps == ["check", True, "resume"]


def test_failed_rk_check_still_resumes(bench, caplog):
    def broken():
        raise RuntimeError("imprévu")

    bench.lighting.start(WAVES)
    bench.until_state(ON)
    assert bench.lighting.release()
    bench.until_state(PAUSED)
    bench.rk = broken
    bench.lighting.resume()
    bench.until_state(ON)
    assert "logiciel RK" in caplog.text


def test_rk_software_makes_it_wait(bench):
    bench.lighting.set_rk_running(True)
    bench.lighting.start(WAVES)
    bench.until_state(RK_RUNNING)
    assert bench.keyboards == []
    bench.lighting.set_rk_running(False)
    bench.until_state(ON)


def test_update_changes_the_images(bench):
    bench.lighting.start(WAVES)
    bench.until_state(ON)
    assert any(bench.keyboards[0].last[8:386])
    bench.lighting.update(LightSettings("waves", WAVES.colors, brightness=0))
    bench.qtbot.waitUntil(lambda: not any(bench.keyboards[0].last[8:386]))


def test_late_off_does_not_switch_off_a_new_start(bench):
    bench.lighting.start(WAVES)
    bench.until_state(ON)
    off = bench.announced(OFF)
    bench.lighting.stop()
    assert off.wait(5)  # annoncé, mais l'interface ne l'a pas encore reçu
    bench.lighting.start(WAVES)
    # Le dernier état connu, répété par `start`, puis celui du second clavier, arrivé après l'« off » périmé.
    bench.qtbot.waitUntil(lambda: len(bench.states) == 3)
    assert bench.states == [ON, ON, ON] and len(bench.keyboards) == 2


def test_late_on_does_not_switch_on_a_stopped_light(bench):
    on, off = bench.announced(ON), bench.announced(OFF)
    bench.lighting.start(WAVES)
    assert on.wait(5)
    bench.lighting.stop()
    assert off.wait(5)
    bench.until_state(OFF)
    assert bench.states == [OFF]


def test_reason_is_repeated_when_the_engine_missed_the_stop(bench):
    """Éteindre et rallumer très vite : le moteur n'a rien vu et n'annonce donc rien."""
    reported, release = threading.Event(), threading.Event()

    def hold(*state):
        reported.set()
        release.wait(5)

    bench.lighting._announced.connect(hold, Qt.ConnectionType.DirectConnection)
    bench.lighting.set_rk_running(True)
    bench.lighting.start(WAVES)
    assert reported.wait(5)
    bench.until_state(RK_RUNNING)
    bench.lighting.stop()
    bench.lighting.start(WAVES)
    release.set()
    assert bench.states == [RK_RUNNING, RK_RUNNING]


def test_unexpected_error_switches_off(bench):
    class Broken(LatestTransport):
        def send(self, report):
            raise RuntimeError("imprévu")

    bench.make = Broken
    bench.lighting.start(WAVES)
    bench.until_state(FAILED)
    assert len(bench.keyboards) == 1 and bench.states == [FAILED]


def test_nothing_starts_after_close(bench):
    bench.lighting.start(WAVES)
    bench.until_state(ON)
    bench.lighting.close()
    assert bench.keyboards[0].closed
    bench.lighting.start(WAVES)
    bench.lighting.close()
    assert len(bench.keyboards) == 1


# --- Écoute des touches ---


def in_another_thread(action):
    """Comme le fil d'un envoi, pendant que celui de l'interface est occupé et ne traite rien."""
    thread = threading.Thread(target=action)
    thread.start()
    thread.join(5)
    assert not thread.is_alive()


def test_listens_only_while_reactive_is_on(bench):
    listener, lighting = bench.listener, bench.lighting
    seen = [listener.listening]

    def then(state=None):
        if state:
            bench.until_state(state)
        seen.append(listener.listening)

    lighting.start(WAVES)
    then(ON)
    lighting.update(TYPING)
    then()
    lighting.update(WAVES)
    then()
    lighting.update(TYPING)
    then()
    assert lighting.release()
    then(PAUSED)
    lighting.resume()
    then(ON)
    lighting.set_rk_running(True)
    then(RK_RUNNING)
    lighting.set_rk_running(False)
    then(ON)
    lighting.stop()
    then()
    then(OFF)
    lighting.start(TYPING)
    then()
    then(ON)
    lighting.close()
    then()
    lighting.start(TYPING)
    then()
    assert seen == [
        *(False, False),  # éteint, puis allumé avec une ambiance
        *(True, False, True),  # réactif, ambiance, réactif
        *(False, True),  # envoi, puis reprise
        *(False, True),  # logiciel RK ouvert, puis fermé
        *(False, False),  # éteint, avant même l'annonce du moteur
        *(False, True),  # rallumé : seulement une fois le clavier animé
        *(False, False),  # fermé, pour de bon
    ]


def test_an_error_stops_listening(bench):
    bench.lighting.start(TYPING)
    bench.until_state(ON)
    assert bench.listener.listening

    def broken(report):
        raise RuntimeError("imprévu")

    bench.keyboards[0].send = broken
    bench.until_state(FAILED)
    assert not bench.listener.listening


def test_changing_a_setting_starts_listening_once(bench):
    bench.lighting.start(TYPING)
    bench.until_state(ON)
    for size in (10, 20, 30):
        bench.lighting.update(LightSettings(REACTIVE, TYPING.colors, size=size))
    assert bench.listener.listening and bench.listener.starts == 1


def test_a_listener_that_ended_alone_is_started_again(bench):
    bench.lighting.start(TYPING)
    bench.until_state(ON)
    bench.listener.listening = False
    bench.lighting.update(LightSettings(REACTIVE, TYPING.colors, size=10))
    assert bench.listener.listening and bench.refusals == []

    bench.listener.listening, bench.listener.refuse = False, True
    for size in (20, 30):
        bench.lighting.update(LightSettings(REACTIVE, TYPING.colors, size=size))
    assert bench.refusals == [True] and bench.listener.starts == 3  # refusé une fois, pas redemandé


def test_release_from_the_upload_thread_stops_listening(bench):
    bench.lighting.start(TYPING)
    bench.until_state(ON)
    order = []
    bench.listener.on_stop = lambda: order.append(bench.keyboards[0].closed)
    in_another_thread(bench.lighting.release)
    # Sans attendre l'interface, et avant que le clavier soit rendu.
    assert not bench.listener.listening and order == [False] and bench.keyboards[0].closed
    bench.lighting.update(LightSettings(REACTIVE, TYPING.colors, size=10))
    assert not bench.listener.listening
    bench.until_state(PAUSED)
    in_another_thread(bench.lighting.resume)
    bench.until_state(ON)
    assert bench.listener.listening


@pytest.mark.parametrize("leave", ["stop", "release", "close", "release and resume"])
def test_late_on_does_not_start_listening(bench, leave):
    """« on » annoncé par le moteur, mais reçu par l'interface après l'arrêt."""
    on, paused = bench.announced(ON), bench.announced(PAUSED)
    bench.lighting.start(TYPING)
    assert on.wait(5)
    if leave == "stop":
        bench.lighting.stop()
    elif leave == "close":
        bench.lighting.close()
    else:
        in_another_thread(bench.lighting.release)
        assert paused.wait(5)
    if leave == "release and resume":
        bench.selection = Selection("absent", None)  # rien à animer au retour
        in_another_thread(bench.lighting.resume)
    bench.qtbot.wait(50)
    assert bench.listener.starts == 0


def test_a_late_resume_does_not_undo_the_next_release(bench, monkeypatch):
    """Moteur sans annonce : seule la reprise en retard pourrait relancer l'écoute."""
    bench.lighting.start(TYPING)
    bench.until_state(ON)
    monkeypatch.setattr(bench.lighting._engine, "release", lambda: True)
    monkeypatch.setattr(bench.lighting._engine, "resume", lambda: None)
    for action in (bench.lighting.release, bench.lighting.resume, bench.lighting.release):
        in_another_thread(action)
    bench.qtbot.wait(50)
    assert not bench.listener.listening and bench.listener.starts == 1


def test_listens_again_when_the_engine_missed_the_pause(bench, monkeypatch):
    """Il n'annonce alors rien au retour : la dernière annonce, « on », est toujours vraie."""
    bench.lighting.start(TYPING)
    bench.until_state(ON)
    monkeypatch.setattr(bench.lighting._engine, "release", lambda: True)
    monkeypatch.setattr(bench.lighting._engine, "resume", lambda: None)
    bench.lighting.release()
    assert not bench.listener.listening
    bench.lighting.resume()
    bench.qtbot.waitUntil(lambda: bench.listener.listening)


@pytest.mark.parametrize(
    "leave", [lambda b: b.lighting.stop(), lambda b: b.lighting.release(), lambda b: b.lighting.update(WAVES)]
)
def test_key_struck_at_the_last_moment_is_forgotten(bench, leave):
    bench.lighting.start(TYPING)
    bench.until_state(ON)
    bench.listener.press(3)
    assert [hit.index for hit in bench.lighting.ripples.current()] == [3]
    bench.listener.last = 5
    leave(bench)
    assert bench.lighting.ripples.current() == ()


def test_struck_key_reaches_the_keyboard(bench):
    bench.lighting.start(TYPING)
    bench.until_state(ON)
    assert not any(bench.keyboards[0].last[8:386])
    bench.listener.press(3)
    bench.qtbot.waitUntil(lambda: any(bench.keyboards[0].last[8:386]))


def test_refused_listener_is_told_and_lighting_goes_on(bench):
    bench.listener.refuse = True
    bench.lighting.start(TYPING)
    bench.until_state(ON)
    assert bench.refusals == [True]
    bench.lighting.update(LightSettings(REACTIVE, TYPING.colors, size=10))
    assert bench.listener.starts == 1  # une seule demande, et une seule ligne dans le journal
    count = bench.keyboards[0].count
    bench.qtbot.waitUntil(lambda: bench.keyboards[0].count > count)
    bench.lighting.update(WAVES)
    assert bench.refusals == [True, False]
    bench.listener.refuse = False
    bench.lighting.update(TYPING)
    assert bench.listener.listening and bench.refusals == [True, False]


def test_listens_through_the_receiver_but_not_while_idle(bench):
    bench.selection = Selection("ready", RECEIVER)
    bench.lighting.start(TYPING)
    bench.until_state(WIRELESS)
    assert bench.listener.listening
    bench.idle = 300.0
    bench.until_state(IDLE)
    assert not bench.listener.listening and bench.keyboards[0].closed
    bench.idle = 0.0
    bench.until_state(WIRELESS)
    assert bench.listener.listening


def test_the_cable_is_told_to_the_engine(bench):
    bench.selection = Selection("ready", RECEIVER)
    bench.lighting.start(TYPING)
    bench.until_state(WIRELESS)
    bench.selection = Selection("ready", S98)
    bench.lighting.set_cable(True)
    bench.until_state(ON)
    assert bench.keyboards[0].closed and bench.listener.listening
