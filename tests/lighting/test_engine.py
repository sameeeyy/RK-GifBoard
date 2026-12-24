import logging
import time
from threading import Condition, Event, Thread
from types import SimpleNamespace

import pytest

from rk_gifboard.lighting import engine as engine_module
from rk_gifboard.lighting.engine import LightingEngine
from rk_gifboard.lighting.layout import KEYS
from rk_gifboard.lighting.reactive import Ripples
from rk_gifboard.lighting.settings import REACTIVE, LightSettings, Phase, render
from rk_gifboard.protocol.discovery import KNOWN_VERSION, PID_WIRED, DeviceInfo, Selection
from rk_gifboard.protocol.packets import lighting_packet
from rk_gifboard.protocol.transport import DeviceGone, LatestTransport

DEVICE = DeviceInfo(b"simule", PID_WIRED, KNOWN_VERSION, 0xFF02, 2, 520, 8)
READY = Selection("ready", DEVICE)
ABSENT = Selection("absent", None)
WAVES = LightSettings("waves", ((255, 0, 0), (0, 0, 255)))
BLACK = LightSettings("waves", ((255, 0, 0), (0, 0, 255)), brightness=0)
ON, OFF, PAUSED = ("on", ""), ("off", ""), ("paused", "")
FAILED = ("off", "error")


def packet(settings, hits=()):
    colors = render(settings, 0.0, hits)
    return lighting_packet({key.led: color for key, color in zip(KEYS, colors, strict=True)})


class Keyboard(LatestTransport):
    """Clavier simulé d'un banc : note ses instants d'envoi et vérifie qu'il est bien fermé une seule fois."""

    def __init__(self, bench):
        super().__init__()
        self.bench = bench
        self.writes = []
        self.closes = 0

    def send(self, report):
        begin = time.monotonic()
        assert not self.closed, "envoi après la fermeture"
        self.bench.on_send(self)
        with self.bench.changed:
            super().send(report)
            self.writes.append((begin, time.monotonic()))
            self.bench.changed.notify_all()

    def close(self):
        with self.bench.changed:
            self.closes += 1
            super().close()
            self.bench.changed.notify_all()


class Bench:
    """Un moteur, ses claviers simulés et tout ce qu'il a annoncé."""

    def __init__(self):
        self.changed = Condition()
        self.keyboards = []
        self.states = []
        self.searches = 0
        self.selection = READY
        self.on_send = lambda keyboard: None
        self.on_open = lambda: None
        self.listener = lambda state, reason: None
        phase = Phase(clock=lambda: 0.0)
        self.ripples = Ripples(phase)
        self.engine = LightingEngine(self.search, self.open, self.state, phase, self.ripples, retry_s=0.02)

    def search(self):
        with self.changed:
            self.searches += 1
            self.changed.notify_all()
            return self.selection

    def open(self, device):
        assert device is DEVICE
        assert all(keyboard.closed for keyboard in self.keyboards), "clavier ouvert deux fois"
        self.on_open()
        with self.changed:
            self.keyboards.append(Keyboard(self))
            self.changed.notify_all()
            return self.keyboards[-1]

    def state(self, state, reason):
        with self.changed:
            self.states.append((state, reason))
            self.changed.notify_all()
        self.listener(state, reason)

    @property
    def count(self):
        return sum(keyboard.count for keyboard in self.keyboards)

    def until(self, predicate, timeout=10.0):
        with self.changed:
            assert self.changed.wait_for(predicate, timeout), self.states

    def never(self, predicate, during=0.15):
        with self.changed:
            assert not self.changed.wait_for(predicate, during), self.states

    def until_state(self, state):
        self.until(lambda: self.states and self.states[-1] == state)

    def until_images(self, more=3):
        goal = self.count + more
        self.until(lambda: self.count >= goal)


@pytest.fixture
def bench():
    bench = Bench()
    yield bench
    bench.engine.close()
    assert not engine_threads(bench)
    assert [keyboard.closes for keyboard in bench.keyboards] == [1] * len(bench.keyboards)
    # Seuls les changements sont annoncés.
    assert all(a != b for a, b in zip(bench.states, bench.states[1:], strict=False)), bench.states


def engine_threads(bench):
    thread = bench.engine._thread
    return thread is not None and thread.is_alive()


def in_thread(action):
    """Lance l'action dans un autre fil. Rend le fil et la liste qui recevra son résultat."""
    results = []
    thread = Thread(target=lambda: results.append(action()), daemon=True)
    thread.start()
    return thread, results


def joined(thread, timeout=10.0):
    thread.join(timeout)
    return not thread.is_alive()


class Gate:
    """Bloque le fil du moteur à un endroit précis, jusqu'à l'ouverture."""

    def __init__(self):
        self.reached, self.opened = Event(), Event()

    def __call__(self, *_):
        self.reached.set()
        assert self.opened.wait(20)


def test_sends_and_stops(bench):
    bench.engine.start(WAVES)
    bench.until_images()
    bench.until_state(ON)
    assert bench.keyboards[0].last == packet(WAVES)
    bench.engine.stop()
    assert bench.keyboards[0].closed
    count = bench.count
    bench.never(lambda: bench.count != count or len(bench.keyboards) > 1)
    bench.until_state(OFF)
    assert bench.states == [ON, OFF]


def test_starts_again_after_a_stop(bench):
    for n in (1, 2, 3):
        bench.engine.start(WAVES)
        bench.until_images()
        bench.engine.stop()
        assert len(bench.keyboards) == n
    bench.until_state(OFF)
    assert bench.states == [ON, OFF] * 3


def test_update_changes_the_next_image(bench):
    bench.engine.start(WAVES)
    bench.until_images()
    bench.engine.update(BLACK)
    bench.until(lambda: bench.keyboards[0].last == packet(BLACK))
    assert len(bench.keyboards) == 1


def test_update_does_not_turn_the_light_on(bench):
    bench.engine.update(WAVES)
    bench.engine.start(WAVES)
    bench.until_images()
    bench.engine.stop()
    bench.engine.update(BLACK)
    bench.never(lambda: len(bench.keyboards) > 1)


def test_struck_key_reaches_the_keyboard_and_is_forgotten_at_the_stop(bench):
    settings = LightSettings(REACTIVE, ((255, 0, 0),))
    bench.engine.start(settings)
    bench.until_images()
    dark = packet(settings)
    assert bench.keyboards[0].last == dark
    bench.ripples.hit(40)
    lit = packet(settings, bench.ripples.current())
    assert lit != dark
    bench.until(lambda: bench.keyboards[0].last == lit)
    bench.engine.stop()
    assert bench.ripples.current() == ()


def test_waits_then_recovers_from_unplugging(bench):
    def unplugged(keyboard):
        if keyboard is bench.keyboards[0] and keyboard.count == 2:
            bench.selection = ABSENT
            raise DeviceGone

    bench.on_send = unplugged
    bench.engine.start(WAVES)
    bench.until_state(("waiting", "absent"))
    assert bench.keyboards[0].closed
    searches = bench.searches
    bench.until(lambda: bench.searches >= searches + 3)
    assert len(bench.keyboards) == 1
    bench.selection = READY
    bench.until_state(ON)
    assert len(bench.keyboards) == 2
    assert bench.states == [ON, ("waiting", "open"), ("waiting", "absent"), ON]


def test_waits_when_opening_fails(bench):
    failures = [DeviceGone(), DeviceGone()]

    def busy():
        if failures:
            raise failures.pop()

    bench.on_open = busy
    bench.engine.start(WAVES)
    bench.until_state(ON)
    assert bench.states == [("waiting", "open"), ON]


def test_release_after_a_failed_opening(bench):
    def busy():
        raise DeviceGone

    bench.on_open = busy
    bench.engine.start(WAVES)
    bench.until_state(("waiting", "open"))
    assert bench.engine.release() is True


def test_stop_while_waiting_never_restarts(bench):
    bench.selection = ABSENT
    bench.engine.start(WAVES)
    bench.until_state(("waiting", "absent"))
    bench.engine.stop()
    bench.until_state(OFF)
    bench.selection = READY
    searches = bench.searches
    bench.engine.set_rk_running(True)
    bench.engine.set_rk_running(False)
    bench.never(lambda: bench.searches != searches or bench.keyboards)
    assert bench.states == [("waiting", "absent"), OFF]


def test_rk_software_pauses_and_resumes(bench):
    bench.engine.start(WAVES)
    bench.until_images()
    bench.engine.set_rk_running(True)
    bench.until_state(("waiting", "rk_running"))
    assert bench.keyboards[0].closed
    bench.never(lambda: len(bench.keyboards) > 1)
    bench.engine.set_rk_running(False)
    bench.until_state(ON)
    assert len(bench.keyboards) == 2
    assert bench.states == [ON, ("waiting", "rk_running"), ON]


def test_only_the_known_firmware(bench):
    bench.selection = Selection("unknown_version", DEVICE)
    bench.engine.start(WAVES)
    bench.until(lambda: bench.searches >= 3)
    bench.until_state(("waiting", "unknown_version"))
    assert bench.states == [("waiting", "unknown_version")]
    assert not bench.keyboards


def test_release_closes_and_resume_reopens(bench):
    bench.engine.start(WAVES)
    bench.until_images()
    assert bench.engine.release() is True
    assert bench.keyboards[0].closed
    count = bench.count
    bench.until_state(PAUSED)
    bench.never(lambda: bench.count != count or len(bench.keyboards) > 1)
    resumed = time.monotonic()
    bench.engine.resume()
    bench.until_state(ON)
    assert bench.keyboards[1].writes[0][0] - resumed >= 1.0
    assert bench.states == [ON, PAUSED, ON]


def test_release_when_off_is_immediate(bench):
    assert bench.engine.release() is True
    bench.engine.resume()
    bench.engine.start(WAVES)
    bench.until_images()
    bench.engine.stop()
    assert bench.engine.release(0) is True
    bench.engine.resume()
    bench.never(lambda: len(bench.keyboards) > 1, during=1.2)
    assert bench.states == [ON, OFF]


def test_start_while_paused_waits_for_resume(bench):
    assert bench.engine.release() is True
    bench.engine.start(WAVES)
    bench.until_state(PAUSED)
    bench.never(lambda: bench.keyboards)
    bench.engine.resume()
    bench.until_state(ON)
    assert bench.states == [PAUSED, ON]


def test_stop_while_paused_stays_off_after_resume(bench):
    bench.engine.start(WAVES)
    bench.until_images()
    assert bench.engine.release() is True
    bench.engine.stop()
    bench.until_state(OFF)
    bench.engine.resume()
    bench.never(lambda: len(bench.keyboards) > 1, during=1.2)
    assert bench.states[-1] == OFF


def test_release_that_times_out_stays_paused(bench):
    gate = bench.on_send = Gate()
    bench.engine.start(WAVES)
    assert gate.reached.wait(10)
    assert bench.engine.release(0.05) is False
    gate.opened.set()
    bench.until_state(PAUSED)
    assert bench.states == [PAUSED]  # l'image finie après la pause n'annonce pas « on »
    assert bench.keyboards[0].closed
    bench.never(lambda: len(bench.keyboards) > 1)
    assert bench.engine.release(0) is True
    bench.engine.resume()
    bench.until_state(ON)


def test_resume_during_a_stuck_write_still_closes_and_waits(bench):
    gate = bench.on_send = Gate()
    bench.engine.start(WAVES)
    assert gate.reached.wait(10)
    assert bench.engine.release(0.05) is False
    resumed = time.monotonic()
    bench.engine.resume()
    gate.opened.set()
    bench.until(lambda: len(bench.keyboards) == 2 and bench.keyboards[1].count)
    assert bench.keyboards[0].count == 1
    assert bench.keyboards[1].writes[0][0] - resumed >= 1.0


def test_pause_and_resume_during_the_search_keeps_the_delay(bench):
    gate = Gate()
    search = bench.engine._device_source

    def slow_search():
        gate()
        return search()

    bench.engine._device_source = slow_search
    bench.engine.start(WAVES)
    assert gate.reached.wait(10)
    assert bench.engine.release(0) is True  # chercher le clavier ne l'ouvre pas
    resumed = time.monotonic()
    bench.engine.resume()
    gate.opened.set()
    bench.until_images(1)
    assert bench.keyboards[0].writes[0][0] - resumed >= 1.0


@pytest.mark.parametrize("action", ["stop", "release"])
def test_freeing_while_opening_waits_for_the_close(bench, action):
    gate = bench.on_open = Gate()
    bench.engine.start(WAVES)
    assert gate.reached.wait(10)
    thread, results = in_thread(getattr(bench.engine, action))
    assert not joined(thread, 0.05)
    gate.opened.set()
    assert joined(thread)
    assert results == [None if action == "stop" else True]
    assert bench.keyboards[0].closed
    assert bench.count == 0


def test_stop_does_not_wait_for_a_stuck_write_forever(bench):
    gate = bench.on_send = Gate()
    bench.engine.start(WAVES)
    assert gate.reached.wait(10)
    begin = time.monotonic()
    bench.engine.stop()
    assert 1.5 < time.monotonic() - begin < 4
    assert not bench.keyboards[0].closed
    gate.opened.set()
    bench.until(lambda: bench.keyboards[0].closed)
    assert bench.keyboards[0].count == 1


def test_start_during_a_stop_does_not_trap_the_stop(bench):
    gate = bench.on_send = Gate()
    bench.engine.start(WAVES)
    assert gate.reached.wait(10)
    thread, _ = in_thread(bench.engine.stop)
    with bench.engine._changed:
        assert bench.engine._changed.wait_for(lambda: not bench.engine._wanted, 10)
    bench.engine.start(BLACK)
    gate.opened.set()
    assert joined(thread, 1.5)
    bench.until(lambda: len(bench.keyboards) == 2 and bench.keyboards[1].count)
    assert bench.keyboards[1].last == packet(BLACK)


@pytest.mark.parametrize("pausing", [True, False])
def test_calls_from_several_threads(bench, pausing):
    def shake():
        for _ in range(30):
            bench.engine.start(WAVES)
            bench.engine.set_rk_running(True)
            bench.engine.set_rk_running(False)
            if pausing:
                assert bench.engine.release() is True
                bench.engine.resume()
            bench.engine.stop()
        return "fini"

    calls = [in_thread(shake) for _ in range(4)]
    assert all(joined(thread, 30) for thread, _ in calls)
    assert [results for _, results in calls] == [["fini"]] * 4
    bench.engine.start(WAVES)
    bench.until_state(ON)


def test_slow_keyboard_never_queues(bench):
    def slow(keyboard):
        if keyboard.count < 4:
            Event().wait(0.1)

    bench.on_send = slow
    bench.engine.start(WAVES)
    bench.until_images(24)
    writes = bench.keyboards[0].writes[:24]
    gaps = [after[0] - before[1] for before, after in zip(writes, writes[1:], strict=False)]
    assert min(gaps) >= 0.018
    # Une rafale de rattrapage enverrait ces 19 images en 0,35 s au lieu de 0,76 s.
    assert writes[23][0] - writes[4][0] > 0.55


@pytest.mark.parametrize(
    "write_s, starts",
    [
        (0.0, [0.0, 0.040, 0.080, 0.120]),
        (0.0166, [0.0, 0.040, 0.080, 0.120]),  # écriture mesurée sur le vrai clavier : 25 images/s
        (0.030, [0.0, 0.048, 0.096, 0.144]),  # trop lente : 18 ms de pause quand même, sans rattrapage
    ],
)
def test_rhythm(monkeypatch, write_s, starts):
    """Sans fil ni attente réelle : seule l'horloge simulée avance."""
    now, begun = [1000.0], []

    class Slow(LatestTransport):
        def send(self, report):
            begun.append(now[0] - 1000)
            super().send(report)
            now[0] += write_s

    def sleep(delay):
        assert 0 < delay <= 0.040001
        now[0] += delay

    monkeypatch.setattr(engine_module, "time", SimpleNamespace(sleep=sleep))
    phase = Phase(clock=lambda: 0.0)
    engine = LightingEngine(
        lambda: READY, lambda device: Slow(), lambda *state: None, phase, Ripples(phase), clock=lambda: now[0]
    )
    engine._settings, engine._wanted = WAVES, True
    for _ in range(20):
        if len(begun) < len(starts):
            engine._step()
    assert begun == pytest.approx(starts)


def test_unexpected_error_is_logged_and_closes(bench, caplog):
    def broken():
        raise RuntimeError("panne à l'ouverture")

    bench.on_open = broken
    bench.engine.start(WAVES)
    bench.until_state(FAILED)
    assert "panne à l'ouverture" in caplog.text
    assert bench.engine.release(0) is True
    bench.engine.resume()
    bench.on_open = lambda: None
    bench.engine.start(WAVES)
    bench.until_state(ON)
    assert bench.states == [FAILED, ON]
    bench.engine.stop()
    bench.until_state(OFF)  # un arrêt demandé ne garde pas la raison d'avant


def test_unexpected_error_after_a_stop_gives_no_reason(bench, caplog):
    gate = Gate()

    def broken_search():
        gate()
        raise RuntimeError("panne pendant la recherche")

    bench.engine._device_source = broken_search
    bench.engine.start(WAVES)
    assert gate.reached.wait(10)
    bench.engine.stop()
    gate.opened.set()
    bench.until_state(OFF)
    bench.engine.close()
    assert bench.states == [OFF] and "panne pendant la recherche" in caplog.text


def test_unexpected_error_while_sending_closes(bench, caplog):
    def broken(keyboard):
        raise RuntimeError("panne à l'envoi")

    bench.on_send = broken
    bench.engine.start(WAVES)
    bench.until_state(FAILED)
    assert bench.keyboards[0].closed
    assert "panne à l'envoi" in caplog.text
    bench.never(lambda: len(bench.keyboards) > 1)
    assert bench.states == [FAILED]  # la raison n'est pas remplacée ensuite par un arrêt ordinaire


def test_error_while_closing_is_logged(caplog):
    bench = Bench()

    class Stubborn(Keyboard):
        def close(self):
            super().close()
            raise RuntimeError("panne à la fermeture")

    keyboard = Stubborn(bench)
    bench.engine._transport_factory = lambda device: keyboard
    bench.engine.start(WAVES)
    bench.until_state(ON)
    assert bench.engine.release() is True
    bench.engine.close()
    assert keyboard.closes == 1
    assert "panne à la fermeture" in caplog.text


def test_state_listener_is_called_without_the_lock(bench):
    answers = []

    def listen(state, reason):
        thread, _ = in_thread(lambda: bench.engine.update(WAVES))
        answers.append(joined(thread, 5))

    bench.listener = listen
    bench.engine.start(WAVES)
    bench.until_state(ON)
    assert bench.engine.release() is True
    bench.engine.close()
    assert answers == [True, True, True]


def test_failing_state_listener_does_not_stop_the_engine(bench, caplog):
    def listen(state, reason):
        raise RuntimeError("panne de la page")

    bench.listener = listen
    with caplog.at_level(logging.ERROR):
        bench.engine.start(WAVES)
        bench.until_state(ON)
        bench.until_images()
    assert "panne de la page" in caplog.text


def test_close_leaves_no_thread(bench):
    bench.engine.start(WAVES)
    bench.until_images()
    bench.engine.close()
    assert not engine_threads(bench)
    assert bench.keyboards[0].closed
    assert bench.states == [ON, OFF]
    bench.engine.start(WAVES)
    bench.engine.close()
    assert len(bench.keyboards) == 1


@pytest.mark.parametrize("situation", ["never started", "waiting", "paused", "off"])
def test_close_from_every_situation(bench, situation):
    if situation == "waiting":
        bench.selection = ABSENT
        bench.engine.start(WAVES)
        bench.until_state(("waiting", "absent"))
    elif situation != "never started":
        bench.engine.start(WAVES)
        bench.until_images()
        bench.engine.release() if situation == "paused" else bench.engine.stop()
    bench.engine.close()
    assert not engine_threads(bench)
