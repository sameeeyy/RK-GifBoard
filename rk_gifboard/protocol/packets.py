"""Construction des paquets de l'écran et de l'éclairage du S98. Fonctions pures, sans accès au clavier."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum

REPORT_ID = 0x09
REPORT_SIZE = 520
PAYLOAD_SIZE = 512

CMD_LIGHT = 0x08
CMD_TIME = 0x0B
CMD_FRAME = 0x0C
CMD_ANIMATION = 0x0D
ALLOWED_COMMANDS = frozenset({CMD_LIGHT, CMD_TIME, CMD_FRAME, CMD_ANIMATION})

MAX_FRAMES = 60
MAX_DELAY_MS = 0xFFFF
FRAME_SIZE = 320 * 172 * 2
PACKETS_PER_FRAME = FRAME_SIZE // PAYLOAD_SIZE

LED_COUNT = 126
LIGHT_SIZE = LED_COUNT * 3
# En-tête invariable d'un paquet d'éclairage : le garde-fou n'en accepte pas d'autre.
LIGHT_HEADER = bytes([REPORT_ID, CMD_LIGHT, 0, 0, 1, 0]) + LIGHT_SIZE.to_bytes(2, "little")

_REPLY = 0x0A
_REPLY_UPLOAD = 0x06


class AnimState(IntEnum):
    END_OK = 0
    START = 1
    CANCEL = 2


@dataclass(frozen=True)
class Ack:
    accepted: bool
    packet_index: int


def _report(command: int, frame: int, byte4: int, payload: bytes) -> bytes:
    header = bytes([REPORT_ID, command, 0, frame, byte4, 0]) + len(payload).to_bytes(2, "little")
    return (header + payload).ljust(REPORT_SIZE, b"\0")


def animation_packet(state: AnimState, frame_count: int, delay_ms: int) -> bytes:
    if not 1 <= frame_count <= MAX_FRAMES:
        raise ValueError(f"nombre d'images hors limites : {frame_count}")
    if not 0 <= delay_ms <= MAX_DELAY_MS:
        raise ValueError(f"délai hors limites : {delay_ms} ms")
    payload = bytes([state << 6]) + frame_count.to_bytes(2, "little") + delay_ms.to_bytes(2, "little")
    return _report(CMD_ANIMATION, 0, 1, payload)


def frame_packets(frame_index: int, rgb565: bytes) -> list[bytes]:
    if not 0 <= frame_index < MAX_FRAMES:
        raise ValueError(f"numéro d'image hors limites : {frame_index}")
    if len(rgb565) != FRAME_SIZE:
        raise ValueError(f"une image fait {FRAME_SIZE} octets, reçu {len(rgb565)}")
    return [
        _report(CMD_FRAME, frame_index, i, rgb565[i * PAYLOAD_SIZE : (i + 1) * PAYLOAD_SIZE])
        for i in range(PACKETS_PER_FRAME)
    ]


def time_packet(now: datetime, volume: int) -> bytes:
    if not 0 <= volume <= 100:
        raise ValueError(f"volume hors limites : {volume}")
    payload = (
        bytes([volume, 0, 0])  # processeur et mémoire : inutilisés par ce modèle
        + now.year.to_bytes(2, "little")
        + bytes([now.month, now.day, now.hour, now.minute, now.second, now.isoweekday() % 7])
        + bytes(3)
    )
    return _report(CMD_TIME, 0, 1, payload)


def lighting_packet(colors: Mapping[int, tuple[int, int, int]]) -> bytes:
    """Couleurs (rouge, vert, bleu) par numéro de LED. Les LED absentes sont éteintes."""
    payload = bytearray(LIGHT_SIZE)
    for led, (red, green, blue) in colors.items():
        if not 0 <= led < LED_COUNT:
            raise ValueError(f"numéro de LED hors limites : {led}")
        payload[led * 3 : led * 3 + 3] = bytes([green, red, blue])  # ordre attendu par le clavier
    return _report(CMD_LIGHT, 0, 1, bytes(payload))


def parse_ack(report: bytes) -> Ack | None:
    if len(report) < 5 or report[:3] != bytes([REPORT_ID, _REPLY, _REPLY_UPLOAD]):
        return None
    return Ack(report[3] != 0, report[4])
