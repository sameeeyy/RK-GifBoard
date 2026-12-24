from dataclasses import replace

import pytest

from rk_gifboard.protocol.discovery import DeviceInfo, select_device, select_light_device

S98 = DeviceInfo(b"s98", 0x0241, 0x7017, 0xFF02, 0x0002, 520, 8)
DONGLE = replace(S98, path=b"dongle", pid=0x0150, feature_len=0)
RECEIVER = replace(DONGLE, path=b"receiver", input_len=64)


def test_exact_match_is_ready_among_other_collections():
    others = [replace(S98, path=b"a", usage_page=0xFF00), replace(S98, path=b"b", usage=1), DONGLE]
    found = select_device([*others, S98])
    assert (found.status, found.device) == ("ready", S98)


def test_other_firmware_is_unknown_version():
    newer = replace(S98, version=0x7018)
    found = select_device([newer])
    assert (found.status, found.device) == ("unknown_version", newer)


@pytest.mark.parametrize(
    "devices, status",
    [
        ([], "absent"),
        ([DONGLE], "wireless_only"),
        ([replace(S98, pid=0x01AF)], "unsupported"),
        ([replace(S98, feature_len=1032)], "unsupported"),
        ([replace(S98, input_len=64)], "unsupported"),
        ([replace(S98, usage_page=0xFF00)], "unsupported"),
        ([replace(S98, feature_len=1032), DONGLE], "unsupported"),
    ],
)
def test_nothing_usable(devices, status):
    found = select_device(devices)
    assert (found.status, found.device) == (status, None)


def test_light_prefers_the_cable():
    found = select_light_device([RECEIVER, S98])
    assert (found.status, found.device) == ("ready", S98)


def test_light_goes_through_the_receiver_without_cable():
    others = [replace(RECEIVER, path=b"a", usage_page=0xFF00), replace(RECEIVER, path=b"b", usage=1)]
    found = select_light_device([*others, RECEIVER])
    assert (found.status, found.device) == ("ready", RECEIVER)
    assert select_device([*others, RECEIVER]).status == "wireless_only"


@pytest.mark.parametrize(
    "devices",
    [
        [],
        [replace(RECEIVER, usage_page=0xFF00)],
        [replace(RECEIVER, usage=1)],
        [replace(S98, version=0x7018), RECEIVER],
        [replace(S98, feature_len=1032), RECEIVER],
    ],
    ids=["rien", "autre page", "autre usage", "câble, autre version", "câble non géré"],
)
def test_light_otherwise_says_the_same_as_the_screen(devices):
    assert select_light_device(devices) == select_device(devices)
