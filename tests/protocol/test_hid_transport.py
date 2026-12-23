import os

import pytest

from rk_gifboard.protocol.discovery import DeviceInfo
from rk_gifboard.protocol.packets import AnimState, animation_packet
from rk_gifboard.protocol.transport import DeviceGone, ForbiddenReport, HidTransport

DEVICE = DeviceInfo(b"s98-%d" % os.getpid(), 0x0241, 0x7017, 0xFF02, 0x0002, 520, 8)
PACKET = animation_packet(AnimState.START, 1, 0)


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
