import ctypes
import hashlib
import os
from ctypes import wintypes

import pytest

from rk_gifboard.protocol import transport as transport_module
from rk_gifboard.protocol.discovery import DeviceInfo
from rk_gifboard.protocol.packets import AnimState, animation_packet, lighting_packet
from rk_gifboard.protocol.transport import (
    DeviceGone,
    ForbiddenReport,
    HidTransport,
    LatestTransport,
    check_report,
)
from rk_gifboard.windows import SingleUse

DEVICE = DeviceInfo(b"s98-%d" % os.getpid(), 0x0241, 0x7017, 0xFF02, 0x0002, 520, 8)
PACKET = animation_packet(AnimState.START, 1, 0)
OLD_NAME = f"RK Studio {hashlib.sha256(DEVICE.path).hexdigest()}"  # celui de la version 1.0.0
SHARED_NAME = f"Global\\{OLD_NAME}"  # le même pour tous les utilisateurs connectés


class Handle:
    """Imite hid.device : read() rend une liste vide sans données, OSError si débranché."""

    def __init__(self):
        self.sent, self.queue, self.result, self.gone = [], [], 520, False
        self.path = self.nonblocking = None
        self.closed = False

    def open_path(self, path):
        if self.gone:
            raise OSError("open failed")
        self.path = path

    def set_nonblocking(self, value):
        self.nonblocking = value

    def send_feature_report(self, data):
        self.sent.append(bytes(data))
        return self.result

    def read(self, size, timeout_ms=0):
        assert self.nonblocking or timeout_ms > 0, "lecture sans limite de temps"
        if self.gone:
            raise OSError("read error")
        return list(self.queue.pop(0)) if self.queue else []

    def close(self):
        self.closed = True


@pytest.fixture
def handle():
    return Handle()


@pytest.fixture
def transport(handle):
    opened = HidTransport(DEVICE, open_handle=lambda: handle)
    yield opened
    opened.close()


def test_sends_the_report_to_the_selected_device(transport, handle):
    transport.send(PACKET)
    assert handle.path == DEVICE.path
    assert handle.sent == [PACKET]


def test_forbidden_report_never_reaches_the_device(transport, handle):
    with pytest.raises(ForbiddenReport):
        transport.send(b"\x05" + PACKET[1:])
    assert handle.sent == []


def test_failed_send_means_device_gone(transport, handle):
    handle.result = -1
    with pytest.raises(DeviceGone):
        transport.send(PACKET)


def test_read_returns_bytes_or_none(transport, handle):
    handle.queue = [b"\x09\x0a\x06\x01\x00\x00\x00\x00"]
    assert transport.read(10) == b"\x09\x0a\x06\x01\x00\x00\x00\x00"
    assert transport.read(10) is None


def test_read_error_means_device_gone(transport, handle):
    handle.gone = True
    with pytest.raises(DeviceGone):
        transport.read(10)
    with pytest.raises(DeviceGone):
        transport.drain()


def test_drain_empties_the_queue(transport, handle):
    handle.queue = [b"a", b"b", b"c"]
    transport.drain()
    assert handle.queue == []


def test_open_error_means_device_gone(handle):
    handle.gone = True
    with pytest.raises(DeviceGone):
        HidTransport(DEVICE, open_handle=lambda: handle)


def test_close(transport, handle):
    transport.close()
    assert handle.closed


def test_only_one_program_can_hold_the_keyboard(transport):
    with pytest.raises(DeviceGone):
        HidTransport(DEVICE, open_handle=Handle)
    transport.close()
    HidTransport(DEVICE, open_handle=Handle).close()


def test_failed_opening_does_not_keep_the_keyboard(handle):
    handle.gone = True
    with pytest.raises(DeviceGone):
        HidTransport(DEVICE, open_handle=lambda: handle)
    HidTransport(DEVICE, open_handle=Handle).close()


def both_names_are_free():
    for name in (SHARED_NAME, OLD_NAME):
        SingleUse(name).release()
    return True


class Names:
    """Remplace SingleUse : note les réservations et les libérations, et refuse le nom `taken`."""

    def __init__(self, monkeypatch, taken=None):
        self.taken, self.steps = taken, []
        monkeypatch.setattr(transport_module, "SingleUse", self.reserve)
        monkeypatch.setattr(transport_module, "in_services_session", lambda: False)

    def reserve(self, name):
        self.steps.append(("reserve", name))
        if name == self.taken:
            raise OSError("déjà utilisé")
        return type("Lock", (), {"release": lambda _: self.steps.append(("release", name))})()


BOTH_RESERVED = [("reserve", SHARED_NAME), ("reserve", OLD_NAME)]


def test_the_keyboard_is_reserved_for_every_user_then_under_the_old_name(monkeypatch):
    names = Names(monkeypatch)
    opened = HidTransport(DEVICE, open_handle=Handle)
    assert names.steps == BOTH_RESERVED
    opened.close()
    assert sorted(names.steps[2:]) == sorted([("release", SHARED_NAME), ("release", OLD_NAME)])


def test_a_refused_second_name_gives_back_the_first(monkeypatch):
    names = Names(monkeypatch, taken=OLD_NAME)
    with pytest.raises(DeviceGone):
        HidTransport(DEVICE, open_handle=Handle)
    assert names.steps == [*BOTH_RESERVED, ("release", SHARED_NAME)]


def test_a_refused_first_name_stops_there(monkeypatch):
    names = Names(monkeypatch, taken=SHARED_NAME)
    with pytest.raises(DeviceGone):
        HidTransport(DEVICE, open_handle=Handle)
    assert names.steps == [("reserve", SHARED_NAME)]


def test_services_session_has_a_single_name(monkeypatch):
    """Les deux noms y désignent le même objet : le programme s'exclurait lui-même."""
    names = Names(monkeypatch)
    monkeypatch.setattr(transport_module, "in_services_session", lambda: True)
    HidTransport(DEVICE, open_handle=Handle).close()
    assert names.steps == [("reserve", SHARED_NAME), ("release", SHARED_NAME)]


@pytest.mark.parametrize("name", [SHARED_NAME, OLD_NAME], ids=["commun", "ancien"])
def test_either_name_held_elsewhere_excludes_this_program(name):
    other = SingleUse(name)
    with pytest.raises(DeviceGone):
        HidTransport(DEVICE, open_handle=Handle)
    other.release()
    assert both_names_are_free()


def test_both_names_are_held_until_the_close(transport):
    for name in {SHARED_NAME, OLD_NAME}:
        with pytest.raises(OSError):
            SingleUse(name)
    transport.close()
    assert both_names_are_free()


def test_a_name_that_may_not_be_opened_counts_as_used():
    """Le nom d'un autre utilisateur : Windows refuse l'accès au lieu de dire qu'il existe."""

    class Attributes(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("descriptor", ctypes.c_void_p), ("inherit", wintypes.BOOL)]

    kernel32, descriptor = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.c_void_p()
    nobody = "D:"  # liste d'accès vide
    assert ctypes.windll.advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
        nobody, 1, ctypes.byref(descriptor), None
    )
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    attributes = Attributes(ctypes.sizeof(Attributes), descriptor, False)
    other = kernel32.CreateMutexW(ctypes.byref(attributes), False, SHARED_NAME)
    assert other
    try:
        access_denied = 5
        assert not kernel32.CreateMutexW(None, False, SHARED_NAME) and ctypes.get_last_error() == access_denied
        with pytest.raises(DeviceGone):
            HidTransport(DEVICE, open_handle=Handle)
    finally:
        kernel32.CloseHandle(other)
        kernel32.LocalFree(descriptor)
    assert both_names_are_free()


@pytest.mark.parametrize("error", [OSError("absent"), RuntimeError("imprévu")])
def test_any_failed_opening_gives_back_both_names(error):
    def broken():
        raise error

    with pytest.raises(DeviceGone if isinstance(error, OSError) else RuntimeError):
        HidTransport(DEVICE, open_handle=broken)
    assert both_names_are_free()


def test_failing_close_still_gives_back_both_names(handle):
    def broken():
        raise RuntimeError("imprévu")

    handle.close = broken
    opened = HidTransport(DEVICE, open_handle=lambda: handle)
    with pytest.raises(RuntimeError):
        opened.close()
    assert both_names_are_free()


@pytest.mark.parametrize("position, value", [(2, 1), (3, 1), (4, 2), (5, 1), (6, 0x7B), (386, 1), (519, 1)])
def test_guard_refuses_an_altered_lighting_packet(position, value):
    report = bytearray(lighting_packet({}))
    report[position] = value
    with pytest.raises(ForbiddenReport):
        check_report(bytes(report))


@pytest.mark.parametrize("command", [0x04, 0x06, 0x0A, 0x11, 0x84, 0x88])
def test_guard_refuses_saving_commands(command):
    with pytest.raises(ForbiddenReport):
        check_report(bytes([9, command]).ljust(520, b"\0"))


def test_latest_transport_keeps_only_the_last_report():
    transport = LatestTransport()
    for red in range(3):
        transport.send(lighting_packet({0: (red, 0, 0)}))
    assert transport.count == 3 and transport.last == lighting_packet({0: (2, 0, 0)})
