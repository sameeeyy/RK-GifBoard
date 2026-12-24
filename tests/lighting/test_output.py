import pytest

from rk_gifboard.lighting import output
from rk_gifboard.lighting.effects import EFFECTS
from rk_gifboard.lighting.layout import KEYS
from rk_gifboard.lighting.output import WiredOutput, WirelessOutput, open_output
from rk_gifboard.lighting.reactive import Hit
from rk_gifboard.lighting.settings import PAINTED, REACTIVE, Layer, LightSettings, render
from rk_gifboard.protocol.discovery import KNOWN_VERSION, PID_WIRED, PID_WIRELESS, DeviceInfo
from rk_gifboard.protocol.packets import lighting_packet
from rk_gifboard.protocol.transport import DeviceGone, LatestTransport
from rk_gifboard.protocol.wireless import KeyboardAsleep, live_packets

CABLE = DeviceInfo(b"cable", PID_WIRED, KNOWN_VERSION, 0xFF02, 2, 520, 8)
RECEIVER = DeviceInfo(b"recepteur", PID_WIRELESS, 0x0100, 0xFF02, 2, 0, 64)
FEW = {3: (255, 0, 0), 8: (0, 0, 255)}
MANY = {key.led: (40 + 2 * i, 255 - 2 * i, 37 * i % 256) for i, key in enumerate(KEYS)}


class Receiver:
    """RÃ©cepteur simulÃ©. Le temps n'avance que pendant les pauses et les Ã©critures."""

    def __init__(self, write_s=0.0):
        self.now, self.write_s = 100.0, write_s
        self.sent, self.pauses, self.closed = [], [], False
        self.asked = lambda: False
        self.questions, self.answers = [], []  # instants des questions, Ã©tats du clavier Ã  lire
        self.answered = 0  # questions auxquelles le test a dÃ©jÃ  rÃ©pondu
        self.output = WirelessOutput(self, lambda: self.now, self.sleep, lambda: self.asked())

    def send(self, report):
        self.sent.append(report)
        self.now += self.write_s

    def sleep(self, delay):
        self.pauses.append((len(self.sent), delay))
        self.now += delay

    def ask_online(self):
        self.questions.append(round(self.now, 3))
        self.sent.append("question")

    def online(self):
        return self.answers.pop(0) if self.answers else None

    def close(self):
        self.closed = True

    def show_at(self, second, still=True):
        self.now = 100.0 + second
        return self.shown(FEW, still)

    def shown(self, colors, still=False):
        """Paquets envoyÃ©s pour cette image."""
        before = len(self.sent)
        self.output.show(colors, still)
        return self.sent[before:]


@pytest.fixture
def receiver():
    return Receiver()


def sent_colors(packets):
    data = b"".join(packet[5 : 5 + (packet[4] & 15)] for packet in packets)
    colors = {}
    while data:
        green, red, blue, count = data[:4]
        colors |= dict.fromkeys(data[4 : 4 + count], (red, green, blue))
        data = data[4 + count :]
    return colors


def lit_keys(packets):
    return set(sent_colors(packets))


@pytest.mark.parametrize("ground", ["aurora", "plasma"])
@pytest.mark.parametrize("dim", [3, 5, 10, 20])
def test_a_strike_never_puts_out_a_dim_ground(receiver, ground, dim):
    below = Layer(ground, EFFECTS[ground].colors, "right")
    settings = LightSettings(REACTIVE, ((255, 255, 255),), brightness=100, ground=below, ground_brightness=dim)

    def keys(hits):
        image = {key.led: color for key, color in zip(KEYS, render(settings, 1.0, hits), strict=True)}
        lit = lit_keys(live_packets(image, 6, settings.faint, under if hits else None))
        return {led for led, color in image.items() if any(color)}, lit

    under = {key.led: color for key, color in zip(KEYS, render(settings, 1.0), strict=True)}
    wanted, alone = keys(())
    assert alone == wanted
    _, struck = keys([Hit(40, 0.7, 0)])
    assert struck >= alone


@pytest.mark.parametrize("ground", [*EFFECTS, PAINTED])
def test_a_wave_changes_no_key_before_reaching_it(ground):
    painted = ground == PAINTED
    settings = LightSettings(
        REACTIVE,
        ((0, 230, 255), (150, 60, 255), (255, 50, 150)),
        ground=Layer(ground, ((255, 0, 0),) if painted else EFFECTS[ground].colors, "right"),
        keys=tuple(MANY.values()) if painted else (),
    )

    def image(hits=()):
        return {key.led: color for key, color in zip(KEYS, render(settings, 5.0, hits), strict=True)}

    under = image()
    alone = sent_colors(live_packets(under, 6, settings.faint))
    changed = 0
    for age in (0.05, 0.1, 0.2, 0.4, 0.8, 1.2):
        struck = image([Hit(40, 5.0 - age, 0), Hit(70, 5.0 - age / 2, 1)])
        sent = sent_colors(live_packets(struck, 6, settings.faint, under))
        for led, color in struck.items():
            if color == under[led]:
                assert sent.get(led) == alone.get(led)
        changed += sent != alone
        assert sent.get(KEYS[70].led) != alone.get(KEYS[70].led)  # l'onde, elle, se voit
    assert changed == 6


def test_rain_still_leaves_its_dark_keys_out():
    settings = LightSettings("rain", EFFECTS["rain"].colors, brightness=100)
    image = {key.led: color for key, color in zip(KEYS, render(settings, 1.0), strict=True)}
    assert len(lit_keys(live_packets(image, 6, settings.faint))) < 70


@pytest.mark.parametrize("still", [False, True])
def test_wired_bytes_are_unchanged(still):
    settings = LightSettings("aurora", EFFECTS["aurora"].colors)
    colors = {key.led: color for key, color in zip(KEYS, render(settings, 1.0), strict=True)}
    keyboard = LatestTransport()
    wired = WiredOutput(keyboard)
    for _ in range(2):  # mÃªme inchangÃ©e, une image part Ã  chaque fois
        assert wired.show(colors, still)
        assert keyboard.last == lighting_packet(colors)
    assert keyboard.count == 2 and not wired.wireless
    wired.close()
    assert keyboard.closed


def test_a_short_pause_follows_every_packet(receiver):
    sent = receiver.shown(MANY)
    assert len(sent) > 5 and receiver.output.wireless
    assert receiver.pauses == [(n, 0.004) for n in range(1, len(sent) + 1)]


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
    assert receiver.output.show(FEW, False)
    changed = {**FEW, 9: (0, 255, 0)}
    assert receiver.shown(changed) == live_packets(changed, 6)
    assert receiver.shown(FEW) == live_packets(FEW, 6)


def test_images_are_compared_as_they_would_be_sent(receiver):
    """Une touche presque noire est Ã©teinte dans les deux cas : rien n'a changÃ©."""
    receiver.shown(FEW)
    assert receiver.shown({**FEW, 9: (5, 5, 5)}) == []


def test_an_image_is_abandoned_between_two_packets(receiver):
    receiver.asked = lambda: len(receiver.sent) == 3
    assert receiver.shown(MANY) == live_packets(MANY, 6)[:3]
    receiver.asked = lambda: False
    assert receiver.shown(MANY) == live_packets(MANY, 6)  # jamais montrÃ©e en entier : elle repart aussitÃ´t


def test_an_abandoned_image_replaces_the_one_before(receiver):
    """Le clavier a pu en montrer une partie : revenir Ã  l'image d'avant est un changement."""
    receiver.shown(FEW)
    receiver.asked = lambda: len(receiver.sent) == 3
    assert receiver.shown(MANY)
    receiver.asked = lambda: False
    assert receiver.shown(FEW)


def test_nothing_is_sent_once_the_keyboard_is_asked_for(receiver):
    receiver.asked = lambda: True
    assert not receiver.output.show(FEW, False)
    assert receiver.sent == [] and receiver.pauses == []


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


def test_an_unchanged_drawing_is_not_recomputed(receiver, monkeypatch):
    computed = []
    monkeypatch.setattr(output, "live_packets", lambda *args: computed.append(args) or live_packets(*args))
    for n in range(20):
        receiver.show_at(n / 10)
    assert len(computed) == 1
    receiver.shown(FEW, still=False)
    receiver.shown(dict(FEW), still=False)
    receiver.shown(MANY)
    assert [most for _, most, *_ in computed] == [25, 6, 6]


# --- Le clavier est-il toujours lÃ  ? ---


def test_an_unchanged_drawing_still_asks_every_ten_seconds(receiver):
    for tenth in range(0, 320):
        if receiver.questions and len(receiver.questions) != receiver.answered:
            receiver.answers, receiver.answered = [True], len(receiver.questions)
        receiver.show_at(tenth / 10)
    first, *others = receiver.questions
    assert first == pytest.approx(110, abs=0.15)
    assert [b - a for a, b in zip([first, *others], others, strict=False)] == pytest.approx([10, 10], abs=0.35)


def test_the_question_follows_a_whole_image_and_its_pause(receiver):
    receiver.now = 111.0
    sent = receiver.shown(MANY)
    assert sent == [*live_packets(MANY, 6), "question"]
    assert receiver.pauses == [(n, 0.004) for n in range(1, len(sent) + 1)]
    receiver.asked = lambda: True
    receiver.now = 130.0
    assert receiver.shown(FEW) == []


def test_a_keyboard_that_says_no_is_asleep_at_once(receiver):
    receiver.show_at(0)
    receiver.answers = [False]
    with pytest.raises(KeyboardAsleep):
        receiver.show_at(0.04)
    assert receiver.questions == []


def test_silence_counts_after_three_questions(receiver):
    asleep_at = None
    for tick in range(0, 400):
        try:
            receiver.show_at(tick / 25)
        except KeyboardAsleep:
            asleep_at = tick / 25
            break
    assert receiver.questions == pytest.approx([110, 111, 112], abs=0.15)
    assert asleep_at == pytest.approx(13, abs=0.15)


def test_an_answer_forgets_the_silence_before_it(receiver):
    for tick in range(0, 25 * 24):
        if len(receiver.questions) == 3 and not receiver.answered:
            receiver.answers, receiver.answered = [True], 1
        receiver.show_at(tick / 25)
    assert receiver.questions == pytest.approx([110, 111, 112, 122, 123], abs=0.2)
