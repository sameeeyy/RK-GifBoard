"""Envoi d'une animation : une seule session, bornée, sans reprise automatique."""

import time
from collections.abc import Callable
from typing import Literal

from .packets import (
    CMD_FRAME,
    MAX_DELAY_MS,
    MAX_FRAMES,
    AnimState,
    animation_packet,
    frame_packets,
    parse_ack,
)
from .transport import DeviceGone, Transport

MIN_DELAY_MS = 180
ACK_TIMEOUT_MS = 8000
RETRIES = 3

# Mesuré sur le clavier : 13,7 s pour 1 image, 775 s pour 60.
_SECONDS_PER_FRAME = 12.9

Reason = Literal["timeout", "rejected", "unplugged"]


def estimate_seconds(frame_count: int) -> float:
    return 1 + _SECONDS_PER_FRAME * frame_count


class UploadFailed(Exception):
    def __init__(self, reason: Reason):
        super().__init__(reason)
        self.reason: Reason = reason


class UploadSession:
    def __init__(
        self,
        transport: Transport,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._transport = transport
        self._sleep = sleep
        self._clock = clock

    def run(
        self,
        frames: list[bytes],
        delay_ms: int,
        on_progress: Callable[[int, int], None],
        cancelled: Callable[[], bool],
    ) -> Literal["done", "cancelled"]:
        # Tout est construit et vérifié avant le premier envoi.
        if not 1 <= len(frames) <= MAX_FRAMES:
            raise ValueError(f"nombre d'images hors limites : {len(frames)}")
        if not MIN_DELAY_MS <= delay_ms <= MAX_DELAY_MS:
            raise ValueError(f"délai hors limites : {delay_ms} ms")
        start = animation_packet(AnimState.START, len(frames), delay_ms - MIN_DELAY_MS)
        end = animation_packet(AnimState.END_OK, len(frames), delay_ms)
        cancel = animation_packet(AnimState.CANCEL, len(frames), delay_ms)
        packets = [p for i, frame in enumerate(frames) for p in frame_packets(i, frame)]

        try:
            return self._run(start, packets, end, cancel, on_progress, cancelled)
        except DeviceGone as error:
            raise UploadFailed("unplugged") from error

    def _run(self, start, packets, end, cancel, on_progress, cancelled) -> Literal["done", "cancelled"]:
        if cancelled():
            return "cancelled"
        self._pause(25)
        try:
            self._send_start(start, cancelled)
            self._pause(120)
            for done, packet in enumerate(packets, 1):
                if cancelled():
                    raise _Cancelled
                self._send_with_retries(packet)
                on_progress(done, len(packets))
            if cancelled():
                raise _Cancelled
        except _Cancelled:
            self._close_with_cancel(cancel)
            return "cancelled"
        except DeviceGone:
            raise
        except BaseException:
            self._close_with_cancel(cancel)
            raise

        # Une fois la fin envoyée, on n'envoie plus d'annulation : l'animation est peut-être déjà validée.
        self._pause(50)
        self._send_with_retries(end)
        self._pause(500)
        return "done"

    def _send_start(self, start: bytes, cancelled: Callable[[], bool]) -> None:
        for attempt in range(RETRIES + 1):
            if attempt:
                self._pause(200)
                if cancelled():
                    raise _Cancelled
            try:
                return self._send(start)
            except UploadFailed:
                if attempt == RETRIES:
                    raise

    def _send_with_retries(self, packet: bytes) -> None:
        for attempt in range(RETRIES + 1):
            try:
                return self._send(packet)
            except UploadFailed as error:
                if error.reason != "rejected" or attempt == RETRIES:
                    raise

    def _send(self, packet: bytes) -> None:
        # Un accusé déjà en attente ne peut pas répondre au paquet qui va partir.
        self._transport.drain()
        self._transport.send(packet)
        deadline = self._clock() + ACK_TIMEOUT_MS / 1000
        while (remaining := round((deadline - self._clock()) * 1000)) > 0:
            report = self._transport.read(remaining)
            if report is None:
                break
            ack = parse_ack(report)
            if ack is None:
                continue
            # Comme le logiciel RK, le numéro n'est comparé que pour les données d'image.
            if ack.accepted and (packet[1] != CMD_FRAME or ack.packet_index == packet[4]):
                return
            raise UploadFailed("rejected")
        raise UploadFailed("timeout")

    def _close_with_cancel(self, cancel: bytes) -> None:
        self._pause(50)
        try:
            self._send_with_retries(cancel)
        except UploadFailed:
            pass  # L'envoi est déjà abandonné : rien de plus à tenter.
        self._pause(500)

    def _pause(self, ms: int) -> None:
        self._sleep(ms / 1000)


class _Cancelled(Exception):
    pass
