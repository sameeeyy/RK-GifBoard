from datetime import datetime

import pytest

from rk_gifboard.protocol.packets import (
    Ack,
    AnimState,
    animation_packet,
    frame_packets,
    lighting_packet,
    parse_ack,
    time_packet,
)

FRAME = bytes(110080)


def test_start_packet():
    p = animation_packet(AnimState.START, 1, 820)
    assert len(p) == 520
    assert p[:13].hex(" ") == "09 0d 00 00 01 00 05 00 40 01 00 34 03"
    assert not any(p[13:])


def test_end_and_cancel_state_bits():
    assert animation_packet(AnimState.END_OK, 1, 1000)[8:13].hex(" ") == "00 01 00 e8 03"
    assert animation_packet(AnimState.CANCEL, 1, 1000)[8] == 0x80


def test_frame_packets():
    ps = frame_packets(3, bytes(range(256)) * 430)  # 110080 bytes
    assert len(ps) == 215 and all(len(p) == 520 for p in ps)
    assert ps[214][:8].hex(" ") == "09 0c 00 03 d6 00 00 02"
    assert ps[0][8:] == bytes(range(256)) * 2


def test_frame_packets_keep_every_byte_in_order():
    data = b"".join(i.to_bytes(2, "big") for i in range(55040))
    assert b"".join(p[8:] for p in frame_packets(0, data)) == data


def test_time_packet():
    p = time_packet(datetime(2026, 12, 23, 14, 5, 9), volume=40)
    assert len(p) == 520
    assert p[:22].hex(" ") == "09 0b 00 00 01 00 0e 00 28 00 00 ea 07 0c 17 0e 05 09 03 00 00 00"
    assert not any(p[22:])


@pytest.mark.parametrize("day, weekday", [(20, 0), (21, 1), (26, 6)])
def test_time_packet_weekday_starts_on_sunday(day, weekday):
    assert time_packet(datetime(2026, 12, day), volume=0)[18] == weekday


def test_ack():
    assert parse_ack(bytes([9, 0x0A, 6, 1, 214, 0, 0, 0])) == Ack(True, 214)
    assert parse_ack(bytes([9, 0x0A, 6, 0, 5, 0, 0, 0])) == Ack(False, 5)
    assert parse_ack(bytes([9, 0x0A, 2, 1, 5, 0, 0, 0])) is None


@pytest.mark.parametrize(
    "report", [b"", bytes([9, 0x0A, 6, 1]), bytes([5, 0x0A, 6, 1, 0, 0, 0, 0]), bytes([9, 1, 6, 1, 0, 0, 0, 0])]
)
def test_other_reports_are_not_acks(report):
    assert parse_ack(report) is None


@pytest.mark.parametrize("count, delay", [(0, 180), (61, 180), (1, -1), (1, 65536)])
def test_animation_packet_rejects_out_of_range(count, delay):
    with pytest.raises(ValueError):
        animation_packet(AnimState.START, count, delay)


def test_animation_packet_accepts_the_limits():
    assert animation_packet(AnimState.START, 60, 65535)[8:13].hex(" ") == "40 3c 00 ff ff"
    assert animation_packet(AnimState.START, 1, 0)[11:13] == b"\0\0"


@pytest.mark.parametrize("index", [-1, 60])
def test_frame_packets_reject_bad_index(index):
    with pytest.raises(ValueError):
        frame_packets(index, FRAME)


@pytest.mark.parametrize("size", [0, 110079, 110081])
def test_frame_packets_reject_bad_size(size):
    with pytest.raises(ValueError):
        frame_packets(0, bytes(size))


@pytest.mark.parametrize("volume", [-1, 101])
def test_time_packet_rejects_bad_volume(volume):
    with pytest.raises(ValueError):
        time_packet(datetime(2026, 12, 23), volume=volume)


def test_lighting_packet_matches_the_real_trial():
    report = lighting_packet({0: (1, 2, 3), 112: (4, 5, 6)})
    assert len(report) == 520
    assert report[:11] == bytes.fromhex("0908000001007a01020103")
    assert report[8 + 336 : 8 + 339] == bytes([5, 4, 6])
    assert not any(report[386:])


@pytest.mark.parametrize("colors", [{126: (0, 0, 0)}, {-1: (0, 0, 0)}, {0: (256, 0, 0)}])
def test_lighting_packet_refuses_bad_values(colors):
    with pytest.raises(ValueError):
        lighting_packet(colors)
