import threading

import pytest
from PySide6.QtCore import Qt

from rk_gifboard.lighting.settings import LightSettings
from rk_gifboard.protocol.discovery import DeviceInfo, Selection
from rk_gifboard.protocol.transport import LatestTransport
from rk_gifboard.ui.lighting_controller import LightingController

S98 = DeviceInfo(b"s98", 0x0241, 0x7017, 0xFF02, 0x0002, 520, 8)
WAVES = LightSettings("waves", ((255, 0, 0), (0, 0, 255)))
ON, OFF, PAUSED, RK_RUNNING = ("on", ""), ("off", ""), ("paused", ""), ("waiting", "rk_running")
FAILED = ("off", "error")


class Bench:
    def __init__(self, qtbot):
        self.qtbot, self.selection, self.keyboards, self.rk = qtbot, Selection("ready", S98), [], lambda: False
        self.make = LatestTransport
        self.states, self.threads = [], set()
        self.lighting = LightingController(lambda: self.selection, self.open, lambda: self.rk())
        self.lighting.state_changed.connect(self.on_state)

    def open(self, device):
        self.keyboards.append(self.make())
        return self.keyboards[-1]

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
