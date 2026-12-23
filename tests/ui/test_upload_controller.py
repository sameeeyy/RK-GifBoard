import threading

import pytest
from PIL import Image

from rk_gifboard.protocol.discovery import DeviceInfo, Selection
from rk_gifboard.protocol.transport import DeviceGone, FakeTransport, accept, reject
from rk_gifboard.ui.upload_controller import UploadController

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
