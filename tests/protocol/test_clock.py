from datetime import datetime

from rk_gifboard.protocol.clock import send_time
from rk_gifboard.protocol.transport import FakeTransport


def test_sends_exactly_one_time_packet():
    t = FakeTransport()
    send_time(t, datetime(2026, 12, 23, 14, 5, 9), volume=40, sleep=lambda s: None)
    assert len(t.sent) == 1
    assert t.sent[0][:19].hex(" ") == "09 0b 00 00 01 00 0e 00 28 00 00 ea 07 0c 17 0e 05 09 03"
