import pytest

from rk_gifboard.protocol.transport import (
    DeviceGone,
    FakeTransport,
    ForbiddenReport,
    accept,
    check_report,
    reject,
    silent,
)
from rk_gifboard.protocol.upload import UploadFailed, UploadSession

FRAME = bytes(110080)
START, CANCEL, END_OK = 0x40, 0x80, 0x00


def states(transport):
    return [r[8] for r in transport.sent if r[1] == 0x0D]


def data_packets(transport):
    return [r for r in transport.sent if r[1] == 0x0C]


def run(transport, frames=1, delay=1000, on_progress=lambda done, total: None, cancelled=lambda: False):
    sleeps = []
    session = UploadSession(transport, sleep=lambda s: sleeps.append(round(s * 1000)))
    try:
        return session.run([FRAME] * frames, delay, on_progress, cancelled), sleeps
    finally:
        transport.sleeps = sleeps


def at(n, reply, otherwise=accept):
    """Répond `reply` au n-ième envoi (0 = début), `otherwise` aux autres."""
    return lambda i, report: (reply if i == n else otherwise)(i, report)


def unplug(i, report):
    raise DeviceGone()


def test_success_sequence():
    t = FakeTransport()
    progress = []
    result, sleeps = run(t, frames=2, on_progress=lambda *p: progress.append(p))
    assert result == "done"
    assert len(t.sent) == 432
    assert t.sent[0][8:13].hex(" ") == "40 02 00 34 03"
    assert t.sent[-1][8:13].hex(" ") == "00 02 00 e8 03"
    assert [(r[3], r[4]) for r in t.sent[1:-1]] == [(f, p) for f in range(2) for p in range(215)]
    assert progress == [(i, 430) for i in range(1, 431)]
    assert sleeps == [25, 120, 50, 500]


def test_short_delay_starts_at_zero():
    t = FakeTransport()
    run(t, delay=180)
    assert t.sent[0][11:13] == b"\0\0"
    assert t.sent[-1][11:13].hex(" ") == "b4 00"


@pytest.mark.parametrize("frames, delay", [(0, 1000), (61, 1000), (1, 179), (1, 65536)])
def test_out_of_range_sends_nothing(frames, delay):
    t = FakeTransport()
    with pytest.raises(ValueError):
        run(t, frames=frames, delay=delay)
    assert t.sent == []


def test_bad_second_frame_sends_nothing():
    t = FakeTransport()
    with pytest.raises(ValueError):
        UploadSession(t, sleep=lambda s: None).run([FRAME, b"x"], 1000, lambda a, b: None, lambda: False)
    assert t.sent == []


def test_cancel_midway():
    t = FakeTransport()
    result, sleeps = run(t, cancelled=lambda: len(t.sent) == 100)
    assert result == "cancelled"
    assert len(t.sent) == 101
    assert states(t) == [START, CANCEL]
    assert sleeps[-2:] == [50, 500]


def test_cancel_after_last_packet_does_not_commit():
    t = FakeTransport()
    assert run(t, cancelled=lambda: len(t.sent) == 216)[0] == "cancelled"
    assert states(t) == [START, CANCEL]


def test_cancel_before_start_sends_nothing():
    t = FakeTransport()
    assert run(t, cancelled=lambda: True)[0] == "cancelled"
    assert t.sent == []


def test_rejected_packet_retried_three_times():
    t = FakeTransport(lambda i, r: (reject if r[1] == 0x0C and r[4] == 5 else accept)(i, r))
    with pytest.raises(UploadFailed) as e:
        run(t)
    assert e.value.reason == "rejected"
    assert [r[4] for r in data_packets(t)] == [0, 1, 2, 3, 4, 5, 5, 5, 5]
    assert states(t) == [START, CANCEL]


def test_packet_accepted_on_last_retry_continues():
    t = FakeTransport(lambda i, r: (reject if 1 <= i <= 3 else accept)(i, r))
    assert run(t)[0] == "done"
    assert len(t.sent) == 217 + 3


def test_wrong_index_is_a_rejection():
    def wrong(i, r):
        return [bytes([9, 0x0A, 6, 1, 77, 0, 0, 0])]

    t = FakeTransport(lambda i, r: (wrong if r[1] == 0x0C else accept)(i, r))
    with pytest.raises(UploadFailed) as e:
        run(t)
    assert e.value.reason == "rejected"
    assert len(data_packets(t)) == 4
    assert states(t) == [START, CANCEL]


def control_byte4(value, accepted=1):
    """Le clavier met une valeur quelconque dans l'octet 4 des accusés de contrôle."""

    def odd(i, r):
        return [bytes([9, 0x0A, 6, accepted, value, 0, 0, 0])]

    return lambda i, r: (odd if r[1] == 0x0D else accept)(i, r)


@pytest.mark.parametrize("value", [1, 214, 255])
def test_control_ack_index_is_not_checked(value):
    t = FakeTransport(control_byte4(value))
    assert run(t)[0] == "done"
    assert states(t) == [START, END_OK]


def test_cancel_ack_index_is_not_checked():
    t = FakeTransport(control_byte4(77))
    assert run(t, cancelled=lambda: len(t.sent) == 100)[0] == "cancelled"
    assert states(t) == [START, CANCEL]


def test_refused_control_ack_is_still_a_rejection():
    t = FakeTransport(control_byte4(77, accepted=0))
    with pytest.raises(UploadFailed) as e:
        run(t)
    assert e.value.reason == "rejected"
    assert data_packets(t) == []


def test_silence_times_out():
    t = FakeTransport(lambda i, r: (silent if r[1] == 0x0C else accept)(i, r))
    with pytest.raises(UploadFailed) as e:
        run(t)
    assert e.value.reason == "timeout"
    assert len(data_packets(t)) == 1
    assert states(t) == [START, CANCEL]
    assert 7900 <= t.timeouts[1] <= 8000


def test_unrelated_reports_are_skipped_but_do_not_extend_the_wait():
    now = [0.0]

    class Chatty(FakeTransport):
        def read(self, timeout_ms):
            now[0] += 1
            return bytes([9, 1, 0, 0, 0, 0, 0, 0])

    t = Chatty()
    with pytest.raises(UploadFailed) as e:
        UploadSession(t, sleep=lambda s: None, clock=lambda: now[0]).run(
            [FRAME], 1000, lambda a, b: None, lambda: False
        )
    assert e.value.reason == "timeout"


def test_unplug_mid_frame():
    t = FakeTransport(at(50, unplug))
    with pytest.raises(UploadFailed) as e:
        run(t)
    assert e.value.reason == "unplugged"
    assert len(t.sent) == 51
    assert states(t) == [START]


def test_unplug_while_waiting_for_the_ack():
    class Gone(FakeTransport):
        def read(self, timeout_ms):
            if len(self.sent) == 50:
                raise DeviceGone()
            return super().read(timeout_ms)

    t = Gone()
    with pytest.raises(UploadFailed) as e:
        run(t)
    assert e.value.reason == "unplugged"
    assert len(t.sent) == 50


def test_stale_ack_ignored():
    # Un ancien accusé, valable en apparence pour START, attend déjà dans la file.
    t = FakeTransport(silent)
    t.queue.append(bytes([9, 0x0A, 6, 1, 0, 0, 0, 0]))
    with pytest.raises(UploadFailed) as e:
        run(t)
    assert e.value.reason == "timeout"
    assert data_packets(t) == []


def test_duplicate_ack_does_not_disturb_the_next_packet():
    t = FakeTransport(lambda i, r: accept(i, r) * 2)
    assert run(t)[0] == "done"
    assert len(t.sent) == 217


@pytest.mark.parametrize("reply, reason", [(reject, "rejected"), (silent, "timeout")])
def test_start_refused_sends_no_frame(reply, reason):
    t = FakeTransport(reply)
    with pytest.raises(UploadFailed) as e:
        run(t)
    assert e.value.reason == reason
    assert data_packets(t) == []
    assert states(t)[:4] == [START] * 4
    assert set(states(t)[4:]) == {CANCEL}
    assert t.sleeps[:4] == [25, 200, 200, 200]


def test_unconfirmed_end_is_a_failure_without_cancel():
    t = FakeTransport(at(216, silent))
    with pytest.raises(UploadFailed) as e:
        run(t)
    assert e.value.reason == "timeout"
    assert states(t) == [START, END_OK]


def test_callback_crash_cancels_the_upload():
    def boom(done, total):
        raise RuntimeError("bug")

    t = FakeTransport()
    with pytest.raises(RuntimeError):
        run(t, on_progress=boom)
    assert states(t) == [START, CANCEL]


def report(report_id=9, command=0x0C, size=520):
    return bytes([report_id, command]).ljust(size, b"\0")


@pytest.mark.parametrize(
    "bad", [report(report_id=5), report(command=0x82), report(command=0), report(size=519), report(size=521), b""]
)
def test_forbidden_reports(bad):
    with pytest.raises(ForbiddenReport):
        check_report(bad)
    t = FakeTransport()
    with pytest.raises(ForbiddenReport):
        t.send(bad)
    assert t.sent == []


@pytest.mark.parametrize("command", [0x0B, 0x0C, 0x0D])
def test_allowed_reports(command):
    check_report(report(command=command))
