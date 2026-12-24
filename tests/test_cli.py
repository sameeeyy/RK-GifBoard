import io
import os
from dataclasses import replace

import pytest
from PIL import Image

from rk_gifboard.cli import main
from rk_gifboard.protocol.discovery import DeviceInfo
from rk_gifboard.protocol.transport import DeviceGone, FakeTransport, HidTransport, reject

S98 = DeviceInfo(b"s98", 0x0241, 0x7017, 0xFF02, 0x0002, 520, 8)


class Terminal(io.StringIO):
    def __init__(self, text="", tty=True):
        super().__init__(text)
        self._tty = tty

    def isatty(self):
        return self._tty


class Bench:
    def __init__(self, tmp_path, capsys):
        self.devices, self.rk, self.typed, self.tty = [S98], False, "ENVOYER\n", True
        self.transport = FakeTransport()
        self.opened = []
        self.image = tmp_path / "test-image.png"
        self._capsys = capsys

    def open(self, device):
        self.opened.append(device)
        return self.transport

    def run(self, *args):
        code = main(
            list(args),
            list_devices=lambda: self.devices,
            rk_software_running=self.rk if callable(self.rk) else lambda: self.rk,
            open_transport=self.open,
            stdin=Terminal(self.typed, self.tty),
            image_path=self.image,
            sleep=lambda s: None,
        )
        self.output = self._capsys.readouterr().out
        return code


@pytest.fixture
def bench(tmp_path, capsys):
    return Bench(tmp_path, capsys)


@pytest.mark.parametrize(
    "devices, text",
    [
        ([S98], "prêt"),
        ([replace(S98, version=0x7018)], "7018"),
        ([replace(S98, pid=0x0150)], "câble"),
        ([], "Aucun"),
        ([replace(S98, pid=0x01AF)], "pas pris en charge"),
    ],
)
def test_status_describes_the_state_and_opens_nothing(bench, devices, text):
    bench.devices = devices
    assert bench.run("status") == 0
    assert text in bench.output
    assert bench.opened == []


def test_status_mentions_running_rk_software(bench):
    bench.rk = True
    bench.run("status")
    assert "DeviceDriver.exe" in bench.output


def test_send_test_simulates_by_default(bench):
    assert bench.run("send-test") == 0
    assert "simulation" in bench.output.lower()
    assert bench.opened == []


def test_simulation_works_without_a_keyboard(bench):
    bench.devices = []
    assert bench.run("send-test") == 0


def test_test_image_shows_red_green_blue_in_order(bench):
    bench.run("send-test")
    image = Image.open(bench.image).convert("RGB")
    assert image.size == (320, 172)
    colors = [c for c in (image.getpixel((x, 100)) for x in range(320)) if c in {(255, 0, 0), (0, 255, 0), (0, 0, 255)}]
    assert list(dict.fromkeys(colors)) == [(255, 0, 0), (0, 255, 0), (0, 0, 255)]


def test_real_send_after_confirmation(bench):
    assert bench.run("send-test", "--real") == 0
    assert bench.opened == [S98]
    assert len(bench.transport.sent) == 217
    assert bench.transport.closed


def test_real_send_reports_packets_and_average_times(bench, monkeypatch):
    now = [0.0]
    monkeypatch.setattr("rk_gifboard.cli.time.perf_counter", lambda: now[0])

    class Slow(FakeTransport):
        def send(self, report):
            now[0] += 0.010
            super().send(report)

        def read(self, timeout_ms):
            now[0] += 0.050
            return super().read(timeout_ms)

    bench.transport = Slow()
    bench.run("send-test", "--real")
    assert "217 paquets" in bench.output
    assert "écriture 10.0 ms" in bench.output
    assert "réponse 50.0 ms" in bench.output


def test_real_send_of_several_distinct_frames(bench):
    assert bench.run("send-test", "--real", "--frames", "2") == 0
    sent = bench.transport.sent
    assert len(sent) == 432
    assert sent[1:216] != [bytes([*p[:3], 0, *p[4:]]) for p in sent[216:431]]


@pytest.mark.parametrize("typed", ["", "\n", "oui\n", "envoyer\n", "ENVOYER!\n"])
def test_real_send_needs_the_exact_word(bench, typed):
    bench.typed = typed
    assert bench.run("send-test", "--real") != 0
    assert bench.opened == []


def test_real_send_needs_a_terminal(bench):
    bench.tty = False
    assert bench.run("send-test", "--real") != 0
    assert bench.opened == []


def test_real_send_refused_while_rk_software_runs(bench):
    bench.rk = True
    assert bench.run("send-test", "--real") != 0
    assert bench.opened == []


def test_real_send_refused_if_rk_software_starts_during_the_question(bench):
    answers = iter([False, True])
    bench.rk = lambda: next(answers)
    assert bench.run("send-test", "--real") != 0
    assert bench.opened == []


@pytest.mark.parametrize(
    "devices", [[], [replace(S98, version=0x7018)], [replace(S98, pid=0x0150)], [replace(S98, feature_len=1032)]]
)
def test_real_send_refused_unless_ready(bench, devices):
    bench.devices = devices
    assert bench.run("send-test", "--real") != 0
    assert bench.opened == []


def test_failed_send_is_reported_and_closes_the_device(bench):
    bench.transport = FakeTransport(reject)
    assert bench.run("send-test", "--real") != 0
    assert "refusé" in bench.output
    assert bench.transport.closed


def test_open_failure_is_reported(bench):
    def gone(device):
        raise DeviceGone()

    bench.open = gone
    assert bench.run("send-test", "--real") != 0
    assert "débranché" in bench.output
    assert "quittez-le" in bench.output and "près de l'horloge" in bench.output


def test_keyboard_already_in_use_says_to_quit_the_program(bench):
    """Avec la vraie réservation du clavier, et un accès simulé."""
    device = replace(S98, path=b"s98-cli-%d" % os.getpid())
    bench.devices = [device]

    class Handle:
        def open_path(self, path):
            pass

        def set_nonblocking(self, value):
            pass

        def close(self):
            pass

    holder = HidTransport(device, open_handle=Handle)  # comme un éclairage dont la fenêtre est cachée
    bench.open = lambda device: HidTransport(device, open_handle=Handle)
    assert bench.run("send-test", "--real") == 3
    holder.close()
    assert "RK GifBoard" in bench.output and "quittez-le" in bench.output and "près de l'horloge" in bench.output


@pytest.mark.parametrize("frames", ["0", "61", "x"])
def test_frame_count_is_checked(bench, frames):
    with pytest.raises(SystemExit):
        bench.run("send-test", "--real", "--frames", frames)
    assert bench.opened == []
