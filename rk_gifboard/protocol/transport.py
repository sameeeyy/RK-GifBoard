"""Accès au clavier : interface commune, garde-fou et clavier simulé."""

import hashlib
from collections.abc import Callable
from typing import Protocol

import hid

from ..windows import SingleUse, in_services_session
from .discovery import DeviceInfo
from .packets import (
    ALLOWED_COMMANDS,
    CMD_FRAME,
    CMD_LIGHT,
    LIGHT_HEADER,
    LIGHT_SIZE,
    REPORT_ID,
    REPORT_SIZE,
)


class DeviceGone(Exception):
    """Le clavier ne répond plus au niveau USB, le plus souvent parce qu'il est débranché."""


class ForbiddenReport(Exception):
    """Rapport hors de la liste autorisée : il ne doit jamais atteindre le clavier."""


class Transport(Protocol):
    def send(self, report: bytes) -> None: ...
    def read(self, timeout_ms: int) -> bytes | None: ...
    def drain(self) -> None: ...
    def close(self) -> None: ...


def check_report(report: bytes) -> None:
    if len(report) != REPORT_SIZE:
        raise ForbiddenReport(f"taille {len(report)}, attendu {REPORT_SIZE}")
    if report[0] != REPORT_ID:
        raise ForbiddenReport(f"identifiant de rapport {report[0]:#04x}")
    if report[1] not in ALLOWED_COMMANDS:
        raise ForbiddenReport(f"commande {report[1]:#04x}")
    if report[1] == CMD_LIGHT:
        if not report.startswith(LIGHT_HEADER):
            raise ForbiddenReport("en-tête d'éclairage inattendu")
        if any(report[len(LIGHT_HEADER) + LIGHT_SIZE :]):
            raise ForbiddenReport("octets après les couleurs")


def _reserve(path: bytes) -> list[SingleUse]:
    """Un second RK GifBoard ne doit pas écrire en même temps, même ouvert par un autre utilisateur connecté."""
    old = f"RK Studio {hashlib.sha256(path).hexdigest()}"  # propre à une session, pour exclure aussi la version 1.0.0
    names = [f"Global\\{old}"] if in_services_session() else [f"Global\\{old}", old]
    locks: list[SingleUse] = []
    try:
        for name in names:
            locks.append(SingleUse(name))
    except OSError as error:
        _release(locks)
        raise DeviceGone("clavier déjà utilisé") from error
    return locks


def _release(locks: list[SingleUse]) -> None:
    for lock in locks:
        lock.release()


class HidTransport:
    """Le vrai clavier, par hidapi, avec des lectures toujours limitées dans le temps."""

    _INPUT_SIZE = 8

    def __init__(self, device: DeviceInfo, open_handle: Callable[[], "hid.device"] | None = None):
        self._locks = _reserve(device.path)
        try:
            self._handle = (open_handle or hid.device)()
            self._handle.open_path(device.path)
            self._handle.set_nonblocking(1)
        except Exception as error:
            _release(self._locks)
            if isinstance(error, OSError):
                raise DeviceGone("ouverture impossible") from error
            raise

    def send(self, report: bytes) -> None:
        check_report(report)
        if self._handle.send_feature_report(report) < 0:
            raise DeviceGone("envoi impossible")

    def read(self, timeout_ms: int) -> bytes | None:
        try:
            return bytes(self._handle.read(self._INPUT_SIZE, timeout_ms)) or None
        except OSError as error:
            raise DeviceGone("lecture impossible") from error

    def drain(self) -> None:
        while self.read(0) is not None:
            pass

    def close(self) -> None:
        try:
            self._handle.close()
        finally:
            _release(self._locks)


# Une réponse simulée reçoit le numéro d'envoi et le rapport, et rend les rapports
# que le clavier renverrait. Elle peut aussi lever DeviceGone.
Reply = Callable[[int, bytes], list[bytes]]


def _ack(report: bytes, accepted: bool) -> bytes:
    index = report[4] if report[1] == CMD_FRAME else 0
    return bytes([REPORT_ID, 0x0A, 6, accepted, index, 0, 0, 0])


def accept(n: int, report: bytes) -> list[bytes]:
    return [_ack(report, True)]


def reject(n: int, report: bytes) -> list[bytes]:
    return [_ack(report, False)]


def silent(n: int, report: bytes) -> list[bytes]:
    return []


class FakeTransport:
    """Clavier simulé, pour les tests et le mode simulation."""

    def __init__(self, script: Reply | None = None):
        self._script = script or accept
        self.sent: list[bytes] = []
        self.queue: list[bytes] = []
        self.timeouts: list[int] = []
        self.closed = False

    def send(self, report: bytes) -> None:
        check_report(report)
        self.sent.append(report)
        self.queue += self._script(len(self.sent) - 1, report)

    def read(self, timeout_ms: int) -> bytes | None:
        self.timeouts.append(timeout_ms)
        return self.queue.pop(0) if self.queue else None

    def drain(self) -> None:
        self.queue.clear()

    def close(self) -> None:
        self.closed = True


class LatestTransport:
    """Clavier simulé pour l'éclairage : à 25 images/s, il ne garde que le dernier rapport."""

    def __init__(self):
        self.last: bytes | None = None
        self.count = 0
        self.closed = False

    def send(self, report: bytes) -> None:
        check_report(report)
        self.last = report
        self.count += 1

    def read(self, timeout_ms: int) -> bytes | None:
        return None

    def drain(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True
