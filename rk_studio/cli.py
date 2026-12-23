"""Ligne de commande : état du clavier et envoi d'une image de test."""

import argparse
import signal
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

from .media.convert import to_rgb565
from .protocol import discovery
from .protocol.discovery import DeviceInfo, Selection, select_device
from .protocol.packets import MAX_FRAMES
from .protocol.transport import DeviceGone, FakeTransport, HidTransport, Transport
from .protocol.upload import UploadFailed, UploadSession
from .testcard import test_card

CONFIRMATION = "ENVOYER"
TEST_DELAY_MS = 1000

_FAILURES = {
    "timeout": "Le clavier n'a pas répondu à temps. L'envoi est arrêté.",
    "rejected": "Le clavier a refusé les données. L'envoi est arrêté.",
    "unplugged": "La liaison avec le clavier est coupée (câble débranché ?). L'envoi est arrêté.",
}


def describe(selection: Selection) -> str:
    match selection.status:
        case "ready":
            return f"S98 français branché en USB, version {selection.device.version:04X} : prêt."
        case "unknown_version":
            return f"S98 branché en USB, mais version inconnue ({selection.device.version:04X}, attendu 7017)."
        case "wireless_only":
            return "Clavier vu en sans fil seulement. L'écran demande le câble USB."
        case "absent":
            return "Aucun clavier Royal Kludge trouvé. Branchez le S98 avec son câble USB."
        case "unsupported":
            return "Un appareil proche a été trouvé, mais il n'est pas pris en charge."


def _frame_count(text: str) -> int:
    count = int(text)
    if not 1 <= count <= MAX_FRAMES:
        raise argparse.ArgumentTypeError(f"entre 1 et {MAX_FRAMES}")
    return count


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rk_studio", description="Outils pour l'écran du RK S98")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="affiche l'état du clavier, sans rien envoyer")
    send = commands.add_parser("send-test", help="envoie une image de test (simulation par défaut)")
    send.add_argument("--real", action="store_true", help="envoie vraiment au clavier, après confirmation")
    send.add_argument("--frames", type=_frame_count, default=1, metavar="N", help="nombre d'images (1 à 60)")
    return parser


def main(
    argv: list[str] | None = None,
    *,
    list_devices: Callable[[], list[DeviceInfo]] = discovery.list_devices,
    rk_software_running: Callable[[], bool] = discovery.rk_software_running,
    open_transport: Callable[[DeviceInfo], Transport] = HidTransport,
    stdin: TextIO | None = None,
    image_path: Path = Path("test-image.png"),
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    args = _parser().parse_args(argv)

    if args.command == "status":
        print(describe(select_device(list_devices())))
        if rk_software_running():
            print("Le logiciel RK (DeviceDriver.exe) est ouvert : fermez-le avant un envoi.")
        return 0

    images = [test_card(i, args.frames) for i in range(args.frames)]
    images[0].save(image_path)
    print(f"Image de test enregistrée : {image_path}")
    frames = [to_rgb565(image) for image in images]

    if not args.real:
        print("SIMULATION : rien n'est envoyé au clavier.")
        return _upload(FakeTransport(), frames, lambda s: None)

    def ready_device() -> DeviceInfo | None:
        if rk_software_running():
            print("Envoi refusé : fermez d'abord le logiciel RK (DeviceDriver.exe).")
            return None
        selection = select_device(list_devices())
        if selection.status != "ready":
            print(f"Envoi refusé. {describe(selection)}")
            return None
        return selection.device

    stdin = stdin or sys.stdin
    if not stdin.isatty():
        print("Envoi refusé : cette commande doit être lancée à la main dans un terminal.")
        return 2
    if ready_device() is None:
        return 2
    print(f"Images à envoyer : {len(frames)}. L'animation actuelle du clavier sera remplacée, sans retour possible.")
    print("Ne débranchez pas le câble pendant l'envoi. Ctrl+C annule proprement.")
    print(f"Tapez {CONFIRMATION} pour envoyer, ou Entrée pour abandonner : ", end="", flush=True)
    if stdin.readline().strip() != CONFIRMATION:
        print("Abandonné : rien n'a été envoyé.")
        return 1
    # La situation a pu changer pendant la question.
    device = ready_device()
    if device is None:
        return 2
    try:
        transport = open_transport(device)
    except DeviceGone:
        print("Impossible d'ouvrir le clavier (débranché, ou utilisé par un autre programme ?). Rien n'a été envoyé.")
        return 3
    try:
        return _upload(transport, frames, sleep)
    finally:
        transport.close()


class _Timed:
    """Mesure le temps passé à écrire et à attendre les réponses."""

    def __init__(self, transport: Transport):
        self._transport = transport
        self.sent = 0
        self.writing = self.waiting = 0.0
        self.drain, self.close = transport.drain, transport.close

    def send(self, report: bytes) -> None:
        started = time.perf_counter()
        self._transport.send(report)
        self.writing += time.perf_counter() - started
        self.sent += 1

    def read(self, timeout_ms: int) -> bytes | None:
        started = time.perf_counter()
        try:
            return self._transport.read(timeout_ms)
        finally:
            self.waiting += time.perf_counter() - started

    def summary(self) -> str:
        writing, waiting = (1000 * t / self.sent for t in (self.writing, self.waiting))
        return f"{self.sent} paquets ; en moyenne, écriture {writing:.1f} ms, réponse {waiting:.1f} ms."


def _upload(transport: Transport, frames: list[bytes], sleep: Callable[[float], None]) -> int:
    interrupted = False
    timed = _Timed(transport)

    def interrupt(signum, frame):
        nonlocal interrupted
        interrupted = True

    def progress(done: int, total: int) -> None:
        print(f"\rEnvoi : {done * 100 // total:3} %", end="", flush=True)

    started = time.monotonic()
    previous = signal.signal(signal.SIGINT, interrupt)
    try:
        result = UploadSession(timed, sleep=sleep).run(frames, TEST_DELAY_MS, progress, lambda: interrupted)
    except UploadFailed as error:
        print(f"\n{_FAILURES[error.reason]}")
        return 3
    finally:
        signal.signal(signal.SIGINT, previous)
    if result == "cancelled":
        print("\nEnvoi annulé.")
        return 1
    print(f"\nTerminé en {time.monotonic() - started:.1f} s.")
    print(timed.summary())
    return 0
