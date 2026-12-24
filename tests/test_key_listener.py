import ctypes
import logging
import time
from queue import Queue
from threading import Event, Thread, current_thread
from threading import enumerate as threads
from types import SimpleNamespace

import pytest

from rk_gifboard import key_listener
from rk_gifboard.key_listener import KeyFilter, KeyListener
from rk_gifboard.lighting.layout import KEYS

RK = r"\\?\HID#VID_258A&PID_0241&MI_00#7&1234&0&0000#{884b96c3-56ef-11d1-bc8c-00a0c91405dd}"
RECEIVER = RK.replace("PID_0241", "PID_0150")
OTHER = RK.replace("258A", "046D")
COUSIN = RK.replace("PID_0241", "PID_0049")  # autre appareil du même fabricant
MAKE, BREAK, E0, E1 = 0, 1, 2, 4
A, B = 0x1E, 0x30  # codes des touches A et B
FAILED = 0xFFFFFFFF


def index(led):
    return next(i for i, key in enumerate(KEYS) if key.led == led)


# --- Le filtre ---


@pytest.fixture
def clock():
    return [100.0]


@pytest.fixture
def keys(clock):
    return KeyFilter(lambda: clock[0])


def test_a_press_gives_a_position_and_a_release_nothing(keys):
    assert keys.accept(A, MAKE, RK) == index(9)
    assert keys.accept(A, BREAK, RK) is None
    assert keys.accept(A, MAKE, RK) == index(9)
    assert keys.accept(0x48, MAKE | E0, RK) == index(88)
    assert keys.accept(0x48, BREAK | E0, RK) is None


def test_auto_repeat_gives_nothing(keys, clock):
    assert keys.accept(A, MAKE, RK) is not None
    for _ in range(5):  # chaque répétition relance le délai
        clock[0] += 1.0
        assert keys.accept(A, MAKE, RK) is None
    assert keys.accept(B, MAKE, RK) == index(34)  # une autre touche passe


def test_a_lost_release_recovers(keys, clock):
    keys.accept(A, MAKE, RK)
    clock[0] += 1.2
    assert keys.accept(A, MAKE, RK) == index(9)
    assert keys.accept(A, MAKE, RK) is None


def test_only_held_keys_are_remembered(keys, clock):
    keys.accept(A, MAKE, RK)
    keys.accept(A, BREAK, RK)
    assert not keys._held
    keys.accept(A, MAKE, RK)
    clock[0] += 1.2
    keys.accept(B, MAKE, RK)
    assert list(keys._held) == [index(34)]


@pytest.mark.parametrize("name", [OTHER, COUSIN, ""])
def test_other_keyboards_and_injected_input_give_nothing(keys, name):
    assert keys.accept(A, MAKE, name) is None
    assert keys.accept(A, MAKE, RK) is not None  # et ne comptent pas comme une touche tenue


def test_name_is_compared_without_case(keys):
    assert keys.accept(A, MAKE, RK.lower()) == index(9)
    assert keys.accept(B, MAKE, RECEIVER.lower()) == index(34)


def test_shift_added_by_the_keyboard_gives_nothing(keys):
    assert keys.accept(0x2A, MAKE | E0, RK) is None


def test_pause_gives_nothing(keys):
    """Pause envoie E1 1D, puis 45 sans marque, qui est aussi le code de Verr. num."""
    for flags in (MAKE, BREAK):
        assert keys.accept(0x1D, flags | E1, RK) is None
        assert keys.accept(0x45, flags, RK) is None
    assert keys.accept(0x45, MAKE, RK) == index(91)


# --- L'écoute, avec de faux appels à Windows ---


class FakeWindows:
    def __init__(self):
        self.messages = Queue()
        self.names = {1: RK, 2: OTHER}
        self.calls = []  # (nom de l'appel, fil)
        self.name_requests = 0
        self.refuse = None
        self.decode = None

    def named(self, name):
        return [thread for call, thread in self.calls if call == name]

    def type(self, make_code, flags=MAKE, device=1):
        self.messages.put((key_listener._WM_INPUT, (device, make_code, flags)))

    def install(self, monkeypatch):
        for name in (
            "create_window",
            "destroy_window",
            "register",
            "get_message",
            "post_message",
            "default",
            "raw_input",
            "device_info",
        ):
            monkeypatch.setattr(key_listener, f"_{name}", getattr(self, name))

    def _note(self, name):
        self.calls.append((name, current_thread()))

    def create_window(self, *args):
        self._note("create")
        assert args[1] == "STATIC" and args[8] == -3  # fenêtre réservée aux messages
        return None if self.refuse == "create" else 77

    def destroy_window(self, window):
        assert window == 77
        self._note("destroy")
        return 1

    def register(self, device, count, size):
        device = device._obj
        assert (device.usUsagePage, device.usUsage, count, size) == (1, 6, 1, ctypes.sizeof(device))
        if device.dwFlags == 0x100:  # RIDEV_INPUTSINK seul
            assert device.hwndTarget == 77
            self._note("register")
            return self.refuse != "register"
        assert device.dwFlags == 1 and device.hwndTarget is None  # RIDEV_REMOVE
        self._note("remove")
        return 1

    def get_message(self, message, *_):
        number, self.current = self.messages.get(timeout=10)
        if number is None:
            return -1  # erreur de GetMessage
        message._obj.message = number
        return 1

    def post_message(self, window, number, *_):
        assert window == 77
        self.messages.put((number, None))
        return 1

    def default(self, window, number, *_):
        self._note("default" if number == key_listener._WM_INPUT else "other")
        return 0

    def raw_input(self, handle, command, buffer, size, header_size):
        assert command == 0x10000003 and header_size == ctypes.sizeof(key_listener._Header)
        if self.decode:
            return self.decode()
        raw = buffer._obj
        raw.header.dwType = 1
        raw.header.hDevice, raw.keyboard.MakeCode, raw.keyboard.Flags = self.current
        return key_listener._KEYBOARD_SIZE

    def device_info(self, device, command, buffer, size):
        assert command == 0x20000007
        self.name_requests += buffer is None
        name = self.names.get(device)
        if name is None:
            return FAILED
        if buffer is None:
            size._obj.value = len(name) + 1
            return 0
        buffer.value = name
        return len(name) + 1


@pytest.fixture
def windows(monkeypatch):
    fake = FakeWindows()
    fake.install(monkeypatch)
    return fake


@pytest.fixture
def heard():
    return Queue()


@pytest.fixture
def listener(windows, heard):
    listener = KeyListener(heard.put)
    yield listener
    listener.stop()


def next_key(heard):
    return heard.get(timeout=5)


def wait_for_inputs(windows, count):
    """Attend que la boucle ait fini de traiter `count` événements."""
    end = time.monotonic() + 5
    while len(windows.named("default")) < count:
        assert time.monotonic() < end
        time.sleep(0.001)


def listening():
    return [thread for thread in threads() if thread.name == "touches"]


def test_tests_can_never_hear_the_real_keys(monkeypatch):
    """Garde-fou de conftest.py. Même s'il disparaissait, rien ne serait écouté ici."""
    monkeypatch.setattr(key_listener, "_open_window", lambda: None)
    with pytest.raises(AssertionError, match="vraies frappes"):
        KeyListener(lambda key: None).start()


def test_structures_have_the_size_windows_expects():
    wide = ctypes.sizeof(ctypes.c_void_p) == 8
    assert ctypes.sizeof(key_listener._Header) == (24 if wide else 16)
    assert key_listener._KEYBOARD_SIZE == (40 if wide else 32)
    assert ctypes.sizeof(key_listener._RawInput) == (48 if wide else 40)
    assert ctypes.sizeof(key_listener._Device) == (16 if wide else 12)


def test_starts_once_and_stops_cleanly(windows, listener, heard):
    assert listener.start() and listener.start()
    [thread] = windows.named("register")
    assert thread is not current_thread() and listening() == [thread]
    windows.type(A)
    assert next_key(heard) == index(9)
    listener.stop()
    listener.stop()
    assert not thread.is_alive()
    order = [name for name, _ in windows.calls if name not in ("default", "other")]
    assert order == ["create", "register", "remove", "destroy"]
    assert {by for _, by in windows.calls} == {thread}  # tout se fait dans le fil de l'écoute


def test_stop_before_start_does_nothing(windows, listener):
    listener.stop()
    assert windows.calls == []


def test_restarts_and_has_forgotten_held_keys(windows, listener, heard):
    for _ in range(2):
        assert listener.start()
        windows.type(A)
        assert next_key(heard) == index(9)
        listener.stop()
    assert len(windows.named("register")) == len(windows.named("remove")) == 2


@pytest.mark.parametrize("step", ["create", "register"])
def test_refusal_returns_false_and_can_be_retried(windows, listener, step, caplog):
    windows.refuse = step
    assert not listener.start()
    assert listening() == [] and len(caplog.records) == 1
    assert len(windows.named("destroy")) == (step == "register")
    assert windows.named("remove") == []
    windows.refuse = None
    assert listener.start()


def test_only_the_rk_keyboard_is_heard(windows, listener, heard):
    listener.start()
    windows.type(A, device=2)
    windows.names[None] = RK
    windows.type(A, device=None)  # frappe simulée : ignorée sans même demander un nom
    windows.type(A, device=3)  # débranché : Windows ne donne plus son nom
    windows.type(B)
    assert next_key(heard) == index(34)
    assert heard.empty()


def test_name_is_asked_once_per_device(windows, listener, heard):
    listener.start()
    for code in (A, B):
        windows.type(code)
        next_key(heard)
    assert windows.name_requests == 1


def test_a_reused_handle_does_not_pass_for_the_rk_keyboard(windows, listener, heard, monkeypatch):
    """Windows peut donner à un autre clavier le numéro du RK débranché."""
    now = [100.0]
    monkeypatch.setattr(key_listener, "time", SimpleNamespace(monotonic=lambda: now[0]))
    listener.start()
    windows.type(A)
    assert next_key(heard) == index(9)
    windows.names[1] = OTHER
    now[0] += 10.1
    windows.type(B)
    wait_for_inputs(windows, 2)
    assert heard.empty() and windows.name_requests == 2
    windows.names[1] = RK
    now[0] += 10.1
    windows.type(B)
    assert next_key(heard) == index(34)


def test_name_is_asked_again_after_a_failure(windows, listener, heard):
    del windows.names[1]
    listener.start()
    windows.type(A)
    wait_for_inputs(windows, 1)
    windows.names[1] = RK
    windows.type(A)
    assert next_key(heard) == index(9)


def test_every_input_goes_on_to_windows(windows, listener, heard):
    listener.start()
    windows.decode = lambda: FAILED
    windows.type(A)
    windows.type(A)
    wait_for_inputs(windows, 2)
    windows.decode = None
    windows.type(A)
    assert next_key(heard) == index(9)
    listener.stop()
    assert len(windows.named("default")) == 3


def test_stop_waits_for_a_running_call_and_drops_the_rest(windows):
    entered, leave, calls = Event(), Event(), []

    def on_key(key):
        calls.append(key)
        entered.set()
        leave.wait(5)

    listener = KeyListener(on_key)
    listener.start()
    windows.type(A)
    assert entered.wait(5)
    windows.type(B)
    stopper = Thread(target=listener.stop)
    stopper.start()
    stopper.join(0.1)
    assert stopper.is_alive()
    leave.set()
    stopper.join(5)
    assert not stopper.is_alive() and listening() == []
    assert calls == [index(9)]


def test_stop_from_inside_the_call(windows):
    calls, done = [], Event()

    def on_key(key):
        calls.append(key)
        listener.stop()
        done.set()

    listener = KeyListener(on_key)
    listener.start()
    windows.type(A)
    windows.type(B)
    assert done.wait(5)
    listener.stop()
    assert listening() == [] and calls == [index(9)]
    windows.messages = Queue()
    assert listener.start()  # et l'écoute peut repartir
    listener.stop()


def test_stop_from_inside_the_call_ends_the_thread_without_another_event(windows):
    listener = KeyListener(lambda _: listener.stop())
    listener.start()
    [thread] = listening()
    windows.type(A)
    thread.join(2)
    ended = not thread.is_alive()
    windows.messages.put((0, None))  # si le fil attend encore, le libère pour ne pas gêner les autres tests
    thread.join(5)
    assert ended and len(windows.named("remove")) == len(windows.named("destroy")) == 1
    windows.messages = Queue()
    begin = time.monotonic()
    assert listener.start() and time.monotonic() - begin < 1
    listener.stop()


def test_a_thread_that_cannot_start_is_a_refusal(windows, listener, monkeypatch, caplog):
    def refuse(self):
        raise RuntimeError("can't start new thread")

    with monkeypatch.context() as patch:
        patch.setattr(Thread, "start", refuse)
        assert not listener.start()
    assert len(caplog.records) == 1
    listener.stop()
    assert listener.start()


def test_a_loop_that_ends_alone_is_logged_and_can_restart(windows, listener, heard, caplog):
    listener.start()
    [thread] = listening()
    windows.type(A)
    next_key(heard)
    windows.messages.put((None, None))
    thread.join(5)
    assert not thread.is_alive() and len(windows.named("remove")) == 1
    [record] = caplog.records
    assert not any(character.isdigit() for character in record.getMessage())
    assert listener.start()
    listener.stop()
    assert len(caplog.records) == 1  # un arrêt demandé ne se signale pas


@pytest.mark.parametrize("culprit", ["on_key", "decode"])
def test_nothing_typed_reaches_the_log(windows, caplog, capfd, culprit):
    """Un code, une LED, une position, ou même le nombre de touches frappées."""
    caplog.set_level(logging.DEBUG)
    codes, failures = (0x57, 0x58, 0x4E), Queue()

    def fail(*key):
        make_code = windows.current[1]
        failures.put(None)
        raise ValueError(f"touche {make_code} {make_code:02X} {key} {windows.current}")

    listener = KeyListener(fail)
    if culprit == "decode":
        windows.decode = fail
    listener.start()
    for code in codes:
        windows.type(code)
    for _ in codes:
        failures.get(timeout=5)
    listener.stop()
    assert len(windows.named("default")) == len(codes)  # une erreur n'arrête pas l'écoute

    [record] = caplog.records  # une seule ligne, quel que soit le nombre de touches
    text = logging.Formatter("%(levelname)s %(name)s : %(message)s").format(record) + "".join(capfd.readouterr())
    assert "ValueError" in text
    assert "touche " not in text and not any(character.isdigit() for character in text)
