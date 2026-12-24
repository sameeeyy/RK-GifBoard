import os
import time

import pytest

from rk_gifboard.lighting.effects import EFFECTS
from rk_gifboard.lighting.layout import KEYS
from rk_gifboard.lighting.settings import LightSettings, render
from rk_gifboard.protocol import wireless
from rk_gifboard.protocol.discovery import DeviceInfo
from rk_gifboard.protocol.transport import DeviceGone, ForbiddenReport
from rk_gifboard.protocol.wireless import (
    KeyboardAsleep,
    NotAnS98,
    WirelessTransport,
    check_wireless_report,
    live_packets,
    reduce_colors,
)

RECEIVER = DeviceInfo(b"receiver-%d" % os.getpid(), 0x0150, 0x0100, 0xFF02, 0x0002, 0, 64)
WHITE = (255, 255, 255)


def report(hex_start: str) -> bytes:
    """Rapport complet de 20 octets : début donné, zéros, puis somme de contrôle."""
    body = bytes.fromhex(hex_start).ljust(19, b"\0")
    return body + bytes([sum(body) & 0xFF])


# Réponses relevées sur le vrai clavier. La dernière finit par 00 : sa somme de contrôle est fausse.
ONLINE = bytes.fromhex("13 07 01 00 01 01").ljust(19, b"\0") + b"\x1d"
ASLEEP = report("13 07 01 00 01 00")
S98 = bytes.fromhex("13 05 01 00 06 06 00 00 00 00 79").ljust(20, b"\0")
OTHER = report("13 05 01 00 06 06 00 00 00 00 80")
NOTICE = report("13 0a 01 00 04 02 01")  # envoyée d'elle-même quand le clavier se rallume
ASK_ONLINE = report("13 07 01 00 00")
ASK_IDENTITY = report("13 05 01 00 06")


def data_of(packets: list[bytes]) -> bytes:
    """Vérifie l'habillage des paquets d'une image et rend ses données."""
    data = b""
    for index, packet in enumerate(packets):
        check_wireless_report(packet)
        length = packet[4] & 15
        assert packet[:4] == bytes([0x13, 0x88, len(packets), index])
        assert packet[4] == 0x10 | length and not any(packet[5 + length : 19])
        assert length == 14 or index == len(packets) - 1
        data += packet[5 : 5 + length]
    return data


def groups_of(data: bytes) -> dict[int, tuple[int, int, int]]:
    colors, position = {}, 0
    while position < len(data):
        green, red, blue, count = data[position : position + 4]
        for led in data[position + 4 : position + 4 + count]:
            colors[led] = (red, green, blue)
        position += 4 + count
    return colors


def test_three_white_keys_packet():
    expected = bytes.fromhex("13 88 01 00 17 FF FF FF 03 00 23 70 00 00 00 00 00 00 00")
    assert live_packets(dict.fromkeys((112, 0, 35), WHITE), 6) == [expected + bytes([sum(expected) & 0xFF])]


def test_colours_are_sent_green_red_blue():
    assert data_of(live_packets({5: (1, 200, 3)}, 6)) == bytes([200, 1, 3, 1, 5])


def test_all_dark_packet():
    expected = [report("13 88 01 00 23 00 00 00")]
    assert live_packets({}, 6) == expected
    assert live_packets({0: (0, 0, 0), 7: (0, 0, 0)}, 6) == expected


def test_waves_over_a_whole_ground_fit_in_an_image():
    ground = {led: (2 * led, 255 - led, 37 * led % 256) for led in range(126)}
    waves = {led: (255 - led, 2 * led, 91 * led % 256) if led % 2 else color for led, color in ground.items()}
    data = data_of(live_packets(waves, 25, ground=ground))
    assert len(data) <= 200
    assert groups_of(data).keys() == set(range(126))


def test_a_dark_wave_puts_keys_out():
    ground = dict.fromkeys(range(5), WHITE)
    packets = live_packets({**ground, 2: (0, 0, 0)}, 6, ground=ground)
    assert groups_of(data_of(packets)) == dict.fromkeys((0, 1, 3, 4), WHITE)


def lit_keys(colors):
    return groups_of(data_of(live_packets(colors, 6))).keys()


@pytest.mark.parametrize(
    "brightest, least", [((255, 0, 0), 12), ((0, 0, 128), 7), ((0, 21, 0), 1), ((22, 0, 0), 2), ((1, 0, 0), 1)]
)
def test_a_key_is_lit_compared_with_the_brightest(brightest, least):
    colors = {0: brightest, 1: (0, least, 0), 2: (least - 1,) * 3, 3: (0, 0, 0)}
    assert lit_keys(colors) == {0, 1}


def image(effect, brightness, moment=1.0):
    settings = LightSettings(effect, EFFECTS[effect].colors, brightness=brightness)
    return {key.led: color for key, color in zip(KEYS, render(settings, moment), strict=True)}


@pytest.mark.parametrize("brightness", [3, 5, 8])
def test_a_dim_image_keeps_its_lit_keys(brightness):
    for moment in (0.0, 1.0, 2.5, 7.0):
        assert len(lit_keys(image("aurora", brightness, moment))) == len(KEYS)


@pytest.mark.parametrize("brightness", [5, 10, 100])
def test_rain_still_leaves_its_dark_keys_out(brightness):
    assert 0 < len(lit_keys(image("rain", brightness))) < len(KEYS)


def test_full_keyboard_six_colours_is_nine_packets():
    six = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (0, 255, 255), (255, 0, 255)]
    colors = {key.led: six[index % 6] for index, key in enumerate(KEYS)}
    packets = live_packets(colors, 6)
    assert len(packets) == 9
    assert groups_of(data_of(packets)) == colors


def gradient(leds):
    return {led: (30 + led, 255 - led, led * 37 % 256) for led in leds}


@pytest.mark.parametrize("count", [0, 1, 99, 126])
def test_limits(count):
    colors = gradient([key.led for key in KEYS] if count == 99 else range(count))
    data = data_of(live_packets(colors, 25)) if count else b""
    assert len(data) <= 200
    assert groups_of(data).keys() == colors.keys()


@pytest.mark.parametrize(
    "colors",
    [
        {126: WHITE},
        {-1: WHITE},
        {0: (256, 0, 0)},
        {0: (0, -1, 0)},
        {0: (0, 0)},
        {0: (1.5, 0, 0)},
    ],
)
def test_bad_led_or_colour(colors):
    with pytest.raises(ValueError):
        live_packets(colors, 6)


def test_at_least_one_colour_is_needed():
    with pytest.raises(ValueError):
        reduce_colors({0: WHITE}, 0)


def test_reduction_keeps_what_fits_and_never_lights_a_dark_key():
    fits = {0: WHITE, 1: (200, 0, 0), 2: WHITE, 3: (5, 5, 5)}
    assert reduce_colors(fits, 2) == fits
    reduced = reduce_colors(fits, 1)
    assert reduced.keys() == fits.keys()
    assert reduced[3] == (5, 5, 5)
    assert reduced[0] == reduced[1] == reduced[2] == (237, 170, 170)  # moyenne pondérée par les touches


def test_merged_colours_stay_lit():
    colors = {0: (12, 0, 0), 1: (0, 12, 0), 2: (0, 0, 12)}
    reduced = reduce_colors({**colors, 3: WHITE}, 2)
    assert all(max(color) >= 12 for color in reduced.values())
    dimmest = {0: (1, 0, 0), 1: (0, 1, 0), 2: (0, 0, 1)}
    assert all(max(color) == 1 for color in reduce_colors(dimmest, 1).values())


def test_reduction_is_deterministic_and_close_to_a_gradient():
    colors = {key.led: (round(255 * key.cx), 0, round(255 * (1 - key.cx))) for key in KEYS}
    reduced = reduce_colors(colors, 6)
    assert reduced == reduce_colors(dict(reversed(colors.items())), 6)
    assert len(set(reduced.values())) == 6
    assert max(abs(a - b) for led in colors for a, b in zip(colors[led], reduced[led], strict=True)) <= 40


def test_reduction_is_fast():
    colors = {key.led: (i * 37 % 256, i * 91 % 256, (i * 53 + 40) % 256) for i, key in enumerate(KEYS)}
    assert len(set(colors.values())) == 99
    times = []
    for _ in range(30):
        begin = time.perf_counter()
        reduce_colors(colors, 6)
        times.append(time.perf_counter() - begin)
    assert min(times) < 0.005


@pytest.mark.parametrize(
    "packet",
    [
        *(report(f"13 {command:02x} 01 00 00") for command in range(256) if command not in (0x88, 0x05, 0x07)),
        report("09 88 01 00 23"),
        report("13 88 01 00 23")[:19],
        report("13 88 01 00 23") + b"\0",
        report("13 88 01 00 23")[:19] + b"\0",
        b"",
        # Les deux questions de lecture n'ont qu'une forme.
        report("13 05 01 00 00"),
        report("13 07 01 00 06"),
        report("13 05 02 00 06"),
        report("13 07 01 01 00"),
        report("13 05 01 00 06 01"),
        report("13 07 01 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 01"),
        # Un paquet de couleurs a un rang, une longueur et un remplissage cohérents.
        report("13 88 00 00 11 01"),
        report("13 88 10 00 11 01"),
        report("13 88 01 01 11 01"),
        report("13 88 02 02 11 01"),
        report("13 88 01 00 00"),
        report("13 88 01 00 10"),
        report("13 88 01 00 1f"),
        report("13 88 01 00 21 01"),
        report("13 88 02 00 23"),
        report("13 88 01 00 23 00 00 00 01"),
        report("13 88 01 00 23 01"),
        report("13 88 01 00 11 01 01"),
        report("13 88 01 00 1d 00 00 00 00 00 00 00 00 00 00 00 00 00 01"),
    ],
)
def test_guard(packet):
    with pytest.raises(ForbiddenReport):
        check_wireless_report(packet)


@pytest.mark.parametrize(
    "packet",
    [
        ASK_ONLINE,
        ASK_IDENTITY,
        report("13 88 01 00 23"),
        report("13 88 01 00 11 01"),
        report("13 88 0f 0e 1e 01 02 03 04 05 06 07 08 09 0a 0b 0c 0d 0e"),
    ],
)
def test_guard_lets_the_program_packets_through(packet):
    check_wireless_report(packet)


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class Handle:
    """Imite hid.device : à chaque écriture, le récepteur met en file les rapports prévus pour la commande."""

    def __init__(self, clock, online=(ONLINE,), identity=(S98,)):
        self.clock = clock
        # Une liste par essai ; la dernière sert pour les essais suivants.
        self.answers = {0x07: [list(online)], 0x05: [list(identity)]}
        self.queue, self.sent = [], []
        self.path, self.closed, self.result = None, False, 20
        self.broken: dict[str, Exception] = {}

    def _maybe_fail(self, step):
        if step in self.broken:
            raise self.broken[step]

    def open_path(self, path):
        self._maybe_fail("open")
        self.path = path

    def set_nonblocking(self, value):
        self.nonblocking = value

    def write(self, data):
        self._maybe_fail("write")
        self.sent.append(bytes(data))
        tries = self.answers.get(data[1], [[]])
        self.queue += tries.pop(0) if len(tries) > 1 else tries[0]
        return self.result

    def read(self, size, timeout_ms=0):
        self._maybe_fail("read")
        if self.queue:
            return list(self.queue.pop(0))
        self.clock.now += timeout_ms / 1000
        return []

    def close(self):
        self.closed = True


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(wireless.time, "monotonic", clock)
    return clock


def open_transport(handle, sleeps=None, **options):
    sleeps = [] if sleeps is None else sleeps
    return WirelessTransport(RECEIVER, open_handle=lambda: handle, sleep=sleeps.append, **options)


def the_receiver_is_free(clock):
    open_transport(Handle(clock)).close()
    return True


def test_asks_whether_it_is_online_then_who_it_is(clock):
    handle, sleeps = Handle(clock), []
    transport = open_transport(handle, sleeps)
    assert handle.path == RECEIVER.path
    assert handle.sent == [ASK_ONLINE, ASK_IDENTITY]
    assert sleeps == [0.012, 0.012]
    assert not handle.closed
    transport.close()
    assert handle.closed


def test_notices_and_refusals_are_skipped(clock):
    refused = report("13 07 81 00 01 00")  # bit 7 de l'octet 2
    handle = Handle(clock, online=(NOTICE, b"", refused, report("09 07 01 00 01 00"), ONLINE))
    open_transport(handle).close()
    assert handle.sent == [ASK_ONLINE, ASK_IDENTITY]


def test_an_answer_already_waiting_is_not_taken(clock):
    handle = Handle(clock)
    handle.queue = [ASLEEP, OTHER]  # restes d'un essai précédent
    open_transport(handle).close()


def test_a_late_answer_is_dropped_before_asking_again(clock):
    class Late(Handle):
        """La réponse au premier essai arrive après son délai : elle attend quand le second commence."""

        late = [ASLEEP]

        def read(self, size, timeout_ms=0):
            answer = super().read(size, timeout_ms)
            if len(self.sent) == 1 and clock.now >= 101 and self.late:  # le premier essai vient de finir
                self.queue.append(self.late.pop())
            return answer

    handle = Late(clock)
    handle.answers[0x07] = [[], [ONLINE]]
    open_transport(handle).close()
    assert handle.sent == [ASK_ONLINE, ASK_ONLINE, ASK_IDENTITY]


@pytest.mark.parametrize(
    "answers, error, sent",
    [
        (dict(online=(ASLEEP,)), KeyboardAsleep, [ASK_ONLINE]),
        (dict(online=()), KeyboardAsleep, [ASK_ONLINE] * 3),
        (dict(online=(NOTICE,)), KeyboardAsleep, [ASK_ONLINE] * 3),
        (dict(identity=()), KeyboardAsleep, [ASK_ONLINE] + [ASK_IDENTITY] * 3),
        (dict(identity=(OTHER,)), NotAnS98, [ASK_ONLINE, ASK_IDENTITY]),
    ],
    ids=["en veille", "muet", "notifications seules", "identité muette", "autre clavier"],
)
def test_no_s98_to_light(clock, answers, error, sent):
    handle = Handle(clock, **answers)
    with pytest.raises(error):
        open_transport(handle)
    assert issubclass(error, DeviceGone)
    assert handle.sent == sent
    assert handle.closed
    assert the_receiver_is_free(clock)


def test_three_tries_of_one_second(clock):
    begin = clock.now
    with pytest.raises(KeyboardAsleep):
        open_transport(Handle(clock, online=()))
    assert clock.now - begin == pytest.approx(3, abs=0.02)


@pytest.mark.parametrize("silent_tries, identity_sent", [(1, 2), (2, 1)])
def test_both_questions_share_three_seconds(clock, silent_tries, identity_sent):
    handle = Handle(clock, identity=())
    handle.answers[0x07] = [[]] * silent_tries + [[ONLINE]]
    begin = clock.now
    with pytest.raises(KeyboardAsleep):
        open_transport(handle)
    assert handle.sent == [ASK_ONLINE] * (silent_tries + 1) + [ASK_IDENTITY] * identity_sent
    assert clock.now - begin == pytest.approx(3, abs=0.02)


class Chatty(Handle):
    """Des notifications sans fin : la file n'est jamais vide."""

    def read(self, size, timeout_ms=0):
        self.clock.now += 0.001
        return list(NOTICE)


def test_endless_notices_do_not_hang_the_opening(clock):
    begin = clock.now
    handle = Chatty(clock)
    with pytest.raises(KeyboardAsleep):
        open_transport(handle)
    assert handle.sent
    assert clock.now - begin < 3.5
    assert handle.closed
    assert the_receiver_is_free(clock)


@pytest.mark.parametrize(
    "kind, answers, after",
    [
        (Handle, dict(), 0),
        (Handle, dict(online=()), 0.45),
        (Handle, dict(online=()), 1.5),
        (Handle, dict(identity=()), 0.25),
        (Chatty, dict(), 0.02),  # pendant qu'on vide la file
        (Chatty, dict(), 0.5),
    ],
    ids=["d'emblée", "première question", "deuxième essai", "identité", "en vidant", "en attendant"],
)
def test_cancelled_while_opening(clock, kind, answers, after):
    begin, checks = clock.now, []

    def cancelled():
        checks.append(clock.now)
        return clock.now - begin >= after

    handle = kind(clock, **answers)
    with pytest.raises(DeviceGone) as caught:
        open_transport(handle, cancelled=cancelled)
    assert not isinstance(caught.value, KeyboardAsleep | NotAnS98)
    assert clock.now - begin <= after + 0.101
    assert max((b - a for a, b in zip(checks, checks[1:], strict=False)), default=0) <= 0.101
    assert bool(handle.sent) == (after > 0.1)  # abandonnée avant la fin du premier vidage : rien n'est demandé
    assert handle.closed
    assert the_receiver_is_free(clock)


@pytest.mark.parametrize("step", ["open", "write", "read"])
def test_unplugged_while_opening_or_asking(clock, step):
    handle = Handle(clock)
    handle.broken[step] = OSError("débranché")
    with pytest.raises(DeviceGone):
        open_transport(handle)
    assert handle.closed
    assert the_receiver_is_free(clock)


def test_refused_question(clock):
    handle = Handle(clock)
    handle.result = -1
    with pytest.raises(DeviceGone):
        open_transport(handle)
    assert handle.closed
    assert the_receiver_is_free(clock)


@pytest.mark.parametrize("step", ["open", "write", "read"])
def test_an_unexpected_error_frees_everything(clock, step):
    handle = Handle(clock)
    handle.broken[step] = RuntimeError("imprévu")
    with pytest.raises(RuntimeError):
        open_transport(handle)
    assert handle.closed
    assert the_receiver_is_free(clock)


def test_no_handle_at_all_frees_the_receiver(clock):
    def broken():
        raise RuntimeError("imprévu")

    with pytest.raises(RuntimeError):
        WirelessTransport(RECEIVER, open_handle=broken)
    assert the_receiver_is_free(clock)


def test_only_one_program_can_hold_the_receiver(clock):
    transport = open_transport(Handle(clock))
    second = Handle(clock)
    with pytest.raises(DeviceGone):
        open_transport(second)
    assert second.sent == []
    transport.close()


def test_send(clock):
    handle, sleeps = Handle(clock), []
    transport = open_transport(handle, sleeps)
    packet = live_packets({0: WHITE}, 6)[0]
    transport.send(packet)
    assert handle.sent[-1] == packet
    assert len(sleeps) == 2  # la pause entre les paquets d'une image revient à l'appelant
    with pytest.raises(ForbiddenReport):
        transport.send(report("13 04 01 00 00"))
    assert handle.sent[-1] == packet
    handle.result = -1
    with pytest.raises(DeviceGone):
        transport.send(packet)
    handle.broken["write"] = OSError("débranché")
    with pytest.raises(DeviceGone):
        transport.send(packet)
    transport.close()


def test_failing_close_still_frees_the_receiver(clock):
    handle = Handle(clock)

    def broken():
        raise RuntimeError("imprévu")

    handle.close = broken
    transport = open_transport(handle)
    with pytest.raises(RuntimeError):
        transport.close()
    assert the_receiver_is_free(clock)


# --- Clavier toujours là, récepteur ouvert ---

GONE = report("13 0a 01 00 04 02 00")


def test_asking_again_sends_one_question_without_waiting(clock):
    handle, sleeps = Handle(clock), []
    transport = open_transport(handle, sleeps)
    begin, before = clock.now, len(sleeps)
    transport.ask_online()
    assert handle.sent == [ASK_ONLINE, ASK_IDENTITY, ASK_ONLINE]
    assert transport.online() is True
    assert transport.online() is None
    assert clock.now == begin and len(sleeps) == before
    transport.close()


@pytest.mark.parametrize(
    "waiting, answer",
    [
        ([], None),
        ([ONLINE], True),
        ([ASLEEP], False),
        ([GONE], False),
        ([NOTICE], None),
        ([S98, report("13 07 81 00 01 00"), report("09 07 01 00 01 00")], None),
        ([report("13 0a 81 00 04 02 00"), report("13 0a 01 00 04 05 00"), b"\x13\x0a"], None),
        ([ONLINE, GONE], False),
        ([ASLEEP, ONLINE], True),  # la dernière nouvelle compte
    ],
    ids=["rien", "là", "en veille", "parti", "revenu", "autres", "autres annonces", "puis parti", "puis là"],
)
def test_news_of_the_keyboard(clock, waiting, answer):
    handle = Handle(clock)
    transport = open_transport(handle)
    handle.queue = list(waiting)
    assert transport.online() is answer
    assert handle.queue == []
    transport.close()


def test_endless_notices_do_not_hold_the_light(clock):
    handle = Handle(clock)
    transport = open_transport(handle)
    handle.queue = [NOTICE] * 1000
    assert transport.online() is None
    assert 900 < len(handle.queue) < 1000
    transport.close()


@pytest.mark.parametrize("step", ["write", "read"])
def test_receiver_pulled_out_while_watching(clock, step):
    handle = Handle(clock)
    transport = open_transport(handle)
    handle.broken[step] = OSError("débranché")
    with pytest.raises(DeviceGone) as caught:
        transport.ask_online()
        transport.online()
    assert not isinstance(caught.value, KeyboardAsleep)
    transport.close()


def test_watching_ignores_the_cancelled_opening(clock):
    wanted = []
    handle = Handle(clock)
    transport = open_transport(handle, cancelled=lambda: bool(wanted))
    wanted.append(True)
    transport.ask_online()
    assert transport.online() is True
    transport.close()
