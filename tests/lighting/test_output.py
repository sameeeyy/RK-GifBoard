import pytest

from rk_gifboard.lighting import output
from rk_gifboard.lighting.effects import EFFECTS
from rk_gifboard.lighting.layout import KEYS
from rk_gifboard.lighting.output import WiredOutput, WirelessOutput, open_output
from rk_gifboard.lighting.settings import LightSettings, render
from rk_gifboard.protocol.discovery import KNOWN_VERSION, PID_WIRED, PID_WIRELESS, DeviceInfo
from rk_gifboard.protocol.packets import lighting_packet
from rk_gifboard.protocol.transport import DeviceGone, LatestTransport
from rk_gifboard.protocol.wireless import live_packets

CABLE = DeviceInfo(b"cable", PID_WIRED, KNOWN_VERSION, 0xFF02, 2, 520, 8)
RECEIVER = DeviceInfo(b"recepteur", PID_WIRELESS, 0x0100, 0xFF02, 2, 0, 64)
FEW = {3: (255, 0, 0), 8: (0, 0, 255)}
MANY = {key.led: (40 + 2 * i, 255 - 2 * i, 37 * i % 256) for i, key in enumerate(KEYS)}


class Receiver:
    """Récepteur simulé. Le temps n'avance que pendant les pauses et les écritures."""

    def __init__(self, write_s=0.0):
        self.now, self.write_s = 100.0, write_s
        self.sent, self.pauses, self.closed = [], [], False
        self.asked = lambda: False
        self.output = WirelessOutput(self, lambda: self.now, self.sleep, lambda: self.asked())

    def send(self, report):
        self.sent.append(report)
        self.now += self.write_s

    def sleep(self, delay):
        self.pauses.append((len(self.sent), delay))
        self.now += delay

    def close(self):
        self.closed = True

    def shown(self, colors, still=False):
        """Paquets envoyés pour cette image."""
        before = len(self.sent)
        self.output.show(colors, still)
        return self.sent[before:]


@pytest.fixture
def receiver():
    return Receiver()


@pytest.mark.parametrize("still", [False, True])
def test_wired_bytes_are_unchanged(still):
    settings = LightSettings("aurora", EFFECTS["aurora"].colors)
    colors = {key.led: color for key, color in zip(KEYS, render(settings, 1.0), strict=True)}
    keyboard = LatestTransport()
    wired = WiredOutput(keyboard)
    for _ in range(2):  # même inchangée, une image part à chaque fois
        wired.show(colors, still)
        assert keyboard.last == lighting_packet(colors)
    assert keyboard.count == 2 and not wired.wireless
    wired.close()
    assert keyboard.closed


def test_twelve_milliseconds_follow_every_packet(receiver):
    sent = receiver.shown(MANY)
    assert len(sent) > 5 and receiver.output.wireless
    assert receiver.pauses == [(n, 0.012) for n in range(1, len(sent) + 1)]


@pytest.mark.parametrize("still, most", [(False, 6), (True, 25)])
def test_colours_of_an_image(receiver, still, most):
    assert receiver.shown(MANY, still) == live_packets(MANY, most)
    assert live_packets(MANY, 6) != live_packets(MANY, 25)


def test_an_unchanged_image_is_sent_again_after_half_a_second(receiver):
    assert receiver.shown(FEW)
    first = 100.0
    for elapsed, sent in ((0.1, False), (0.49, False), (0.51, True), (0.9, False), (1.02, True)):
        receiver.now = first + elapsed
        assert bool(receiver.shown(FEW)) == sent, elapsed


def test_a_changed_image_leaves_at_once(receiver):
    receiver.shown(FEW)
    changed = {**FEW, 9: (0, 255, 0)}
    assert receiver.shown(changed) == live_packets(changed, 6)
    assert receiver.shown(FEW) == live_packets(FEW, 6)


def test_images_are_compared_as_they_would_be_sent(receiver):
    """Une touche presque noire est éteinte dans les deux cas : rien n'a changé."""
    receiver.shown(FEW)
    assert receiver.shown({**FEW, 9: (5, 5, 5)}) == []


def test_an_image_is_abandoned_between_two_packets(receiver):
    receiver.asked = lambda: len(receiver.sent) == 3
    assert receiver.shown(MANY) == live_packets(MANY, 6)[:3]
    receiver.asked = lambda: False
    assert receiver.shown(MANY) == live_packets(MANY, 6)  # jamais montrée en entier : elle repart aussitôt


def test_an_abandoned_image_replaces_the_one_before(receiver):
    """Le clavier a pu en montrer une partie : revenir à l'image d'avant est un changement."""
    receiver.shown(FEW)
    receiver.asked = lambda: len(receiver.sent) == 3
    assert receiver.shown(MANY)
    receiver.asked = lambda: False
    assert receiver.shown(FEW)


def test_nothing_is_sent_once_the_keyboard_is_asked_for(receiver):
    receiver.asked = lambda: True
    assert receiver.shown(FEW) == [] and receiver.pauses == []


def test_a_lost_receiver_is_reported(receiver):
    def gone(report):
        raise DeviceGone

    receiver.send = gone
    with pytest.raises(DeviceGone):
        receiver.output.show(FEW, False)
    receiver.output.close()
    assert receiver.closed


def test_each_device_gets_its_own_output(monkeypatch):
    opened = []

    def interrupted():
        return False

    monkeypatch.setattr(output, "HidTransport", lambda device: opened.append((device,)) or LatestTransport())
    monkeypatch.setattr(
        output,
        "WirelessTransport",
        lambda device, cancelled: opened.append((device, cancelled)) or LatestTransport(),
    )
    assert not open_output(CABLE).wireless
    assert open_output(RECEIVER, interrupted).wireless
    assert opened == [(CABLE,), (RECEIVER, interrupted)]
