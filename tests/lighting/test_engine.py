import logging
import os
import time
from threading import Condition, Event, Thread
from types import SimpleNamespace

import pytest

from rk_gifboard.lighting import engine as engine_module
from rk_gifboard.lighting.engine import LightingEngine
from rk_gifboard.lighting.layout import KEYS
from rk_gifboard.lighting.output import WiredOutput, open_output
from rk_gifboard.lighting.reactive import Ripples
from rk_gifboard.lighting.settings import PAINTED, REACTIVE, Layer, LightSettings, Phase, render
from rk_gifboard.protocol.discovery import KNOWN_VERSION, PID_WIRED, PID_WIRELESS, DeviceInfo, Selection
from rk_gifboard.protocol.packets import lighting_packet
from rk_gifboard.protocol.transport import DeviceGone, LatestTransport
from rk_gifboard.protocol.wireless import KeyboardAsleep, NotAnS98

DEVICE = DeviceInfo(b"simule", PID_WIRED, KNOWN_VERSION, 0xFF02, 2, 520, 8)
RECEIVER = DeviceInfo(b"recepteur-%d" % os.getpid(), PID_WIRELESS, 0x0100, 0xFF02, 2, 0, 64)
READY = Selection("ready", DEVICE)
NO_CABLE = Selection("ready", RECEIVER)
ABSENT = Selection("absent", None)
WAVES = LightSettings("waves", ((255, 0, 0), (0, 0, 255)))
BLACK = LightSettings("waves", ((255, 0, 0), (0, 0, 255)), brightness=0)
ON, OFF, PAUSED = ("on", ""), ("off", ""), ("paused", "")
FAILED = ("off", "error")
WIRELESS, ASLEEP, IDLE = ("on", "wireless"), ("waiting", "asleep"), ("waiting", "idle")
SEARCHING, NOT_S98, OPEN = ("waiting", "searching"), ("waiting", "not_s98"), ("waiting", "open")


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


class Receiver:
    """Sortie sans fil simulée : note ses images et vérifie qu'elle est bien fermée une seule fois."""

    wireless = True

    def __init__(self, bench):
        self.bench = bench
        self.images = []  # couleurs, dessin fixe ou non
        self.grounds = []  # l'image sans ses ondes, si elle est donnée
        self.closes = 0

    @property
    def count(self):
        return len(self.images)

    @property
    def closed(self):
        return self.closes > 0

    def show(self, colors, still, faint=255, ground=None):
        assert not self.closed, "envoi après la fermeture"
        self.bench.on_send(self)
        with self.bench.changed:
            self.images.append((dict(colors), still))
            self.grounds.append(ground)
            self.bench.changed.notify_all()
        return True

    def close(self):
        with self.bench.changed:
            self.closes += 1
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
        self.idle = 0.0  # secondes depuis la dernière action sur le PC
        phase = Phase(clock=lambda: 0.0)
        self.ripples = Ripples(phase)
        self.engine = LightingEngine(
            self.search, self.open, self.state, phase, self.ripples, lambda: self.idle, retry_s=0.02
        )

    def search(self):
        with self.changed:
            self.searches += 1
            self.changed.notify_all()
            return self.selection

    def open(self, device, interrupted):
        assert device in (DEVICE, RECEIVER)
        assert all(keyboard.closed for keyboard in self.keyboards), "clavier ouvert deux fois"
        self.interrupted = interrupted
        self.on_open()
        keyboard = Keyboard(self) if device is DEVICE else Receiver(self)
        with self.changed:
            self.keyboards.append(keyboard)
            self.changed.notify_all()
        return WiredOutput(keyboard) if device is DEVICE else keyboard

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
        lambda: READY,
        lambda device, interrupted: WiredOutput(Slow()),
        lambda *state: None,
        phase,
        Ripples(phase),
        lambda: 0.0,
        clock=lambda: now[0],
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
    bench.engine._output_factory = lambda device, interrupted: WiredOutput(keyboard)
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


# --- Sans fil ---


@pytest.fixture
def wireless(bench, monkeypatch):
    """Le même banc sans câble. La recherche lente du câble, qui cacherait un ordre oublié, a ses propres tests."""
    monkeypatch.setattr(engine_module, "_WATCH_S", 0.02)
    monkeypatch.setattr(engine_module, "_SEARCH_S", float("inf"))
    bench.selection = NO_CABLE
    return bench


def test_lights_through_the_receiver(wireless):
    wireless.engine.start(WAVES)
    wireless.until_images()
    wireless.until_state(WIRELESS)
    colors = {key.led: color for key, color in zip(KEYS, render(WAVES, 0.0, ()), strict=True)}
    assert wireless.keyboards[0].images[0] == (colors, False)
    wireless.engine.stop()
    assert wireless.keyboards[0].closed
    wireless.until_state(OFF)
    assert wireless.states == [SEARCHING, WIRELESS, OFF]


def test_a_drawing_is_announced_as_still(wireless):
    wireless.engine.start(LightSettings(PAINTED, ((255, 0, 0),), keys=((9, 200, 9),) * len(KEYS)))
    wireless.until_images()
    assert all(still for _, still in wireless.keyboards[0].images)


@pytest.mark.parametrize(
    "error, state",
    [(KeyboardAsleep, ASLEEP), (NotAnS98, NOT_S98), (DeviceGone, OPEN)],
)
def test_waits_for_the_wireless_keyboard_then_starts_alone(wireless, error, state):
    def refused():
        raise error

    wireless.on_open = refused
    wireless.engine.start(WAVES)
    wireless.until_state(state)
    searches = wireless.searches
    wireless.until(lambda: wireless.searches >= searches + 3)
    wireless.on_open = lambda: None
    wireless.until_state(WIRELESS)
    assert wireless.states == [SEARCHING, state, WIRELESS]  # sans clignoter à chaque essai


def test_the_ground_is_given_apart_only_under_waves(wireless):
    settings = LightSettings(REACTIVE, ((255, 0, 0),), ground=Layer("aurora", ((0, 0, 255),), "right"))
    wireless.engine.start(settings)
    wireless.until_images()
    receiver = wireless.keyboards[0]
    assert receiver.grounds[0] is None
    wireless.ripples.hit(40)
    wireless.until(lambda: receiver.grounds[-1] is not None)
    assert receiver.grounds[-1] == receiver.images[0][0] != receiver.images[-1][0]


def test_a_keyboard_switched_off_later_is_noticed(wireless):
    """La sortie s'en aperçoit entre deux images : le moteur ferme, l'annonce et réessaie seul."""

    def asleep(*_):
        raise KeyboardAsleep

    wireless.engine.start(LightSettings(REACTIVE, ((255, 0, 0),)))
    wireless.until_images()
    wireless.until_state(WIRELESS)
    wireless.ripples.hit(40)
    wireless.on_open = wireless.on_send = asleep
    wireless.until_state(ASLEEP)
    assert wireless.keyboards[0].closed and wireless.ripples.current() == ()
    wireless.on_open = wireless.on_send = lambda *_: None
    wireless.until_state(WIRELESS)
    assert wireless.states == [SEARCHING, WIRELESS, ASLEEP, WIRELESS]


def test_plugging_the_cable_moves_the_light_to_it(wireless):
    wireless.engine.set_cable(False)
    wireless.engine.start(WAVES)
    wireless.until_images()
    wireless.selection = READY
    wireless.engine.set_cable(True)
    wireless.until_state(ON)
    assert wireless.keyboards[0].closed and wireless.keyboards[1].last == packet(WAVES)
    wireless.engine.set_cable(True)
    wireless.until_images()
    assert len(wireless.keyboards) == 2 and wireless.states == [SEARCHING, WIRELESS, ON]


def test_the_same_cable_state_changes_nothing(wireless):
    wireless.engine.set_cable(True)
    wireless.engine.start(WAVES)
    wireless.until_images()
    wireless.selection = READY
    wireless.engine.set_cable(True)
    wireless.until_images()
    assert len(wireless.keyboards) == 1


@pytest.mark.parametrize("idle", [False, True])
def test_a_cable_missed_by_the_window_is_found_by_the_slow_search(wireless, monkeypatch, idle):
    """Débranché puis rebranché entre deux regards de la fenêtre : elle répète la même valeur."""
    monkeypatch.setattr(engine_module, "_SEARCH_S", 0.05)
    wireless.engine.set_cable(True)
    wireless.idle = 400.0 if idle else 0.0
    wireless.engine.start(WAVES)
    wireless.until_state(IDLE if idle else WIRELESS)
    before, searches = len(wireless.keyboards), wireless.searches
    wireless.until(lambda: wireless.searches >= searches + 3)
    assert len(wireless.keyboards) == before  # chercher ne ferme et n'ouvre rien
    wireless.selection = READY
    wireless.until_state(ON)
    assert len(wireless.keyboards) == before + 1
    searches = wireless.searches
    wireless.until_images(5)
    assert wireless.searches == searches  # par câble, plus rien à chercher


def test_the_slow_search_moves_only_for_the_cable(wireless, monkeypatch):
    monkeypatch.setattr(engine_module, "_SEARCH_S", 0.02)
    wireless.engine.start(WAVES)
    wireless.until_state(WIRELESS)
    for selection in (ABSENT, Selection("unsupported", None), Selection("wireless_only", None)):
        wireless.selection, searches = selection, wireless.searches
        wireless.until(lambda goal=searches + 3: wireless.searches >= goal)
    assert len(wireless.keyboards) == 1 and wireless.states == [SEARCHING, WIRELESS]


def test_cable_seen_first_by_the_window_does_not_loop(wireless):
    """La fenêtre voit le câble, mais la recherche du moteur ne le trouve pas encore."""
    wireless.engine.start(WAVES)
    wireless.until_images()
    wireless.engine.set_cable(True)
    wireless.until(lambda: len(wireless.keyboards) == 2)
    wireless.until_images()
    assert len(wireless.keyboards) == 2


def test_unplugging_the_cable_falls_back_to_the_receiver(bench):
    def unplugged(keyboard):
        if keyboard is bench.keyboards[0] and keyboard.count == 2:
            bench.selection = NO_CABLE
            raise DeviceGone

    bench.engine.set_cable(True)
    bench.on_send = unplugged
    bench.engine.start(WAVES)
    bench.until_state(WIRELESS)
    assert bench.keyboards[0].closed
    assert bench.states == [ON, OPEN, SEARCHING, WIRELESS]


def test_plugging_the_cable_does_not_wait_for_the_next_try(wireless):
    def asleep():
        raise KeyboardAsleep

    wireless.engine._retry_s = 60
    wireless.on_open = asleep
    wireless.engine.start(WAVES)
    wireless.until_state(ASLEEP)
    wireless.on_open, wireless.selection = lambda: None, READY
    wireless.engine.set_cable(True)
    wireless.until_state(ON)


@pytest.mark.parametrize("action", ["stop", "release", "set_cable"])
def test_a_long_opening_gives_way_without_being_a_fault(wireless, action):
    """Le clavier dort et les questions durent : dès qu'on demande le clavier, l'ouverture est abandonnée."""
    reached = Event()

    def questions():
        reached.set()
        with wireless.changed:
            while not wireless.interrupted():
                wireless.changed.wait(0.01)
        raise DeviceGone("ouverture abandonnée")

    wireless.engine._retry_s = 60  # un abandon n'est pas une panne : il ne retarde pas l'ouverture suivante
    wireless.on_open = questions
    wireless.engine.start(WAVES)
    assert reached.wait(10)
    begin = time.monotonic()
    if action == "set_cable":
        wireless.selection, wireless.on_open = READY, lambda: None
        wireless.engine.set_cable(True)
    else:
        assert getattr(wireless.engine, action)() is (True if action == "release" else None)
        assert time.monotonic() - begin < 1
        if action == "release":
            wireless.until_state(PAUSED)
        wireless.on_open = lambda: None
        wireless.engine.start(WAVES)
        wireless.engine.resume()
    wireless.until_state(ON if action == "set_cable" else WIRELESS)
    assert time.monotonic() - begin < 10
    assert all(reason != "open" for _, reason in wireless.states)


class SilentReceiver:
    """Poignée HID d'un récepteur dont le clavier ne répond jamais."""

    def __init__(self):
        self.asked, self.closed = Event(), False

    def open_path(self, path):
        pass

    def set_nonblocking(self, on):
        pass

    def write(self, report):
        self.asked.set()
        return len(report)

    def read(self, size, timeout_ms):
        time.sleep(timeout_ms / 1000)
        return []

    def close(self):
        self.closed = True


@pytest.mark.parametrize("action", ["stop", "release", "close"])
def test_the_real_opening_is_cut_short(bench, monkeypatch, action):
    import hid

    handle = SilentReceiver()
    monkeypatch.setattr(hid, "device", lambda: handle)
    bench.selection = NO_CABLE
    bench.engine._output_factory = open_output
    bench.engine.start(WAVES)
    assert handle.asked.wait(10)
    begin = time.monotonic()
    result = getattr(bench.engine, action)()
    assert time.monotonic() - begin < 1
    assert handle.closed and result is (True if action == "release" else None)
    if action == "release":
        bench.until_state(PAUSED)
    else:
        bench.until_state(OFF)
    assert len(bench.states) == 2  # la recherche, puis la fin : aucune panne


def test_release_during_an_image_asks_to_abandon_it(wireless):
    seen = []

    def long_image(receiver):
        reached.set()
        with wireless.changed:
            while not wireless.interrupted():
                wireless.changed.wait(0.01)
        seen.append(True)

    reached = Event()
    wireless.on_send = long_image
    wireless.engine.start(WAVES)
    assert reached.wait(10)
    assert not wireless.interrupted()
    assert wireless.engine.release() is True
    assert seen == [True] and wireless.keyboards[0].closed
    wireless.until_state(PAUSED)
    assert wireless.states == [SEARCHING, PAUSED]


@pytest.mark.parametrize("still", [False, True])
def test_idle_pauses_the_receiver_until_the_next_action(wireless, still):
    settings = LightSettings(PAINTED, ((255, 0, 0),), keys=((9, 9, 200),) * len(KEYS)) if still else WAVES
    wireless.idle = 299.9
    wireless.engine.start(settings)
    wireless.until_images()
    wireless.idle = 300.0
    wireless.until_state(IDLE)
    assert wireless.keyboards[0].closed
    searches = wireless.searches
    wireless.never(lambda: len(wireless.keyboards) > 1 or wireless.searches != searches)
    wireless.idle = 0.0
    wireless.until_state(WIRELESS)
    assert wireless.states == [SEARCHING, WIRELESS, IDLE, SEARCHING, WIRELESS]


def test_an_action_is_noticed_within_a_second_without_a_busy_loop():
    """Avec les vrais délais, en comptant les questions posées à Windows."""
    bench, asked = Bench(), []
    bench.selection, bench.idle = NO_CABLE, 400.0
    bench.engine._idle_s = lambda: asked.append(1) or bench.idle
    bench.engine.start(WAVES)
    bench.until_state(IDLE)
    asked.clear()
    time.sleep(0.6)
    assert 1 <= len(asked) <= 4 and bench.keyboards == []
    begin, bench.idle = time.monotonic(), 0.0
    bench.engine._retry_at = begin + 60  # un essai manqué avant la pause ne retarde pas la reprise
    bench.until_state(WIRELESS)
    assert time.monotonic() - begin < 1
    bench.engine.close()


@pytest.mark.parametrize("reason", ["first", "resume", "rk", "asleep", "not_s98"])
def test_nothing_is_opened_while_nobody_is_there(wireless, reason):
    engine, tries = wireless.engine, []

    def refused():
        tries.append(1)
        raise KeyboardAsleep if reason == "asleep" else NotAnS98

    if reason in ("asleep", "not_s98"):
        wireless.on_open = refused
        engine.start(WAVES)
        wireless.until_state(("waiting", reason))
    elif reason == "resume":
        engine.release()
        engine.start(WAVES)
        wireless.until_state(PAUSED)
    elif reason == "rk":
        engine.set_rk_running(True)
        engine.start(WAVES)
        wireless.until_state(("waiting", "rk_running"))
    wireless.idle = 300.0
    if reason == "first":
        engine.start(WAVES)
    engine.resume()
    engine.set_rk_running(False)
    wireless.until_state(IDLE)
    before = len(tries)
    wireless.never(lambda: wireless.keyboards or len(tries) != before)
    wireless.on_open, wireless.idle = lambda: None, 0.0
    wireless.until_state(WIRELESS)
    assert wireless.states[-3:] == [IDLE, SEARCHING, WIRELESS]


@pytest.mark.parametrize("reason", ["off", "resume", "rk"])
def test_a_wireless_search_replaces_the_reason_before(wireless, reason):
    engine, gate = wireless.engine, Gate()
    wireless.on_open = gate
    if reason == "resume":
        engine.release()
    elif reason == "rk":
        engine.set_rk_running(True)
    engine.start(WAVES)
    if reason != "off":
        wireless.until_state(PAUSED if reason == "resume" else ("waiting", "rk_running"))
    engine.resume()
    engine.set_rk_running(False)
    assert gate.reached.wait(10)
    assert wireless.states[-1] == SEARCHING
    gate.opened.set()
    wireless.until_state(WIRELESS)


def test_an_abandoned_first_image_is_not_announced(wireless):
    """Câble branché avant le premier paquet : l'éclairage n'a jamais été sans fil."""
    plugged = []

    def plug(receiver):
        if not plugged:
            plugged.append(receiver)
            wireless.selection = READY
            wireless.engine.set_cable(True)

    wireless.on_send = plug
    show = Receiver.show
    wireless.engine._output_factory = lambda device, interrupted: abandoning(wireless.open(device, interrupted))

    def abandoning(output):
        if output.wireless:
            output.show = lambda *image: show(output, *image) and not wireless.interrupted()
        return output

    wireless.engine.start(WAVES)
    wireless.until_state(ON)
    assert plugged and wireless.states == [SEARCHING, ON]


def test_idle_never_stops_the_cable(bench):
    bench.idle = 100_000.0
    bench.engine.start(WAVES)
    bench.until_images(5)
    assert bench.states == [ON]


def test_the_cable_ends_the_idle_pause(wireless):
    wireless.idle = 400.0
    wireless.engine.start(WAVES)
    wireless.until_state(IDLE)
    wireless.selection = READY
    wireless.engine.set_cable(True)
    wireless.until_state(ON)
    assert wireless.states == [IDLE, ON]


@pytest.mark.parametrize("action", ["stop", "release", "close"])
def test_leaving_the_idle_pause(wireless, action, monkeypatch):
    monkeypatch.setattr(engine_module, "_WATCH_S", 30)
    wireless.idle = 400.0
    wireless.engine.start(WAVES)
    wireless.until_state(IDLE)
    begin = time.monotonic()
    getattr(wireless.engine, action)()
    wireless.until_state(PAUSED if action == "release" else OFF)
    assert time.monotonic() - begin < 1
    if action == "release":
        wireless.engine.resume()
        wireless.until_state(IDLE)


@pytest.mark.parametrize("packets, period", [(1, 0.040), (2, 0.040), (3, 0.040), (8, 0.104)])
def test_wireless_rhythm(monkeypatch, packets, period):
    """La pause après chaque paquet suffit : quelques touches allumées partent à 25 images/s."""
    now, begun = [1000.0], []

    class Paced(Receiver):
        def show(self, colors, still, faint=255, ground=None):
            begun.append(now[0] - 1000)
            now[0] += packets * 0.013
            return True

    def sleep(delay):
        now[0] += delay

    monkeypatch.setattr(engine_module, "time", SimpleNamespace(sleep=sleep))
    phase = Phase(clock=lambda: 0.0)
    engine = LightingEngine(
        lambda: NO_CABLE,
        lambda device, interrupted: Paced(None),
        lambda *state: None,
        phase,
        Ripples(phase),
        lambda: 0.0,
        clock=lambda: now[0],
    )
    engine._settings, engine._wanted = WAVES, True
    for _ in range(20):
        if len(begun) < 4:
            engine._step()
    assert begun == pytest.approx([n * period for n in range(4)])
