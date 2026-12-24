"""Éclairage en direct par le récepteur 2,4 GHz : paquets, garde-fou et accès au récepteur."""

import contextlib
import time
from collections import Counter
from collections.abc import Callable, Mapping

import hid

from ..media.animation import Color
from .discovery import DeviceInfo
from .packets import LED_COUNT
from .transport import DeviceGone, ForbiddenReport, release, reserve

REPORT_ID = 0x13
REPORT_SIZE = 20

CMD_LIVE = 0x88
CMD_IDENTITY = 0x05  # ne fait que lire
CMD_ONLINE = 0x07  # ne fait que lire
ALLOWED_COMMANDS = frozenset({CMD_LIVE, CMD_IDENTITY, CMD_ONLINE})

_PIECE = 14  # octets de données par paquet
_MAX_DATA = 200  # par image
_DARK = 12  # une touche dont aucune composante n'atteint ce niveau reste éteinte
_PASSES = 4  # ajustements des couleurs réduites : au-delà, le gain ne se voit plus

_S98 = bytes([6, 0, 0, 0, 0, 0x79])
_PAUSE_S = 0.012  # pause laissée après chaque paquet, comme le logiciel RK
_TRIES = 3
_ANSWER_S = 1.0


class KeyboardAsleep(DeviceGone):
    """Le récepteur est là, mais le clavier ne répond pas : éteint, en veille ou hors de portée."""


class NotAnS98(DeviceGone):
    """Le clavier relié au récepteur n'est pas un S98."""


def _report(command: int, count: int, index: int, fifth: int, data: bytes = b"") -> bytes:
    body = (bytes([REPORT_ID, command, count, index, fifth]) + data).ljust(REPORT_SIZE - 1, b"\0")
    return body + bytes([sum(body) & 0xFF])


def check_wireless_report(report: bytes) -> None:
    if len(report) != REPORT_SIZE:
        raise ForbiddenReport(f"taille {len(report)}, attendu {REPORT_SIZE}")
    if report[0] != REPORT_ID:
        raise ForbiddenReport(f"identifiant de rapport {report[0]:#04x}")
    if report[1] not in ALLOWED_COMMANDS:
        raise ForbiddenReport(f"commande {report[1]:#04x}")
    if report[-1] != sum(report[:-1]) & 0xFF:
        raise ForbiddenReport("somme de contrôle fausse")


def _lit(color: Color) -> bool:
    return max(color) >= _DARK


def _nearest(color: Color, centres: list[Color]) -> int:
    red, green, blue = color
    best, shortest = 0, 1 << 30
    for index, (r, g, b) in enumerate(centres):
        distance = (red - r) * (red - r) + (green - g) * (green - g) + (blue - b) * (blue - b)
        if distance < shortest:
            best, shortest = index, distance
    return best


def _average(colors: list[Color], counts: Mapping[Color, int]) -> Color:
    total = sum(counts[color] for color in colors)
    mean = tuple(round(sum(color[i] * counts[color] for color in colors) / total) for i in range(3))
    if _lit(mean):
        return mean
    # Deux couleurs tout juste allumées peuvent donner une moyenne éteinte.
    return tuple(round(value * _DARK / max(mean)) for value in mean)


def reduce_colors(colors: Mapping[int, Color], max_colors: int) -> dict[int, Color]:
    """Ramène les touches allumées à `max_colors` couleurs au plus. Les touches éteintes ne changent pas.

    Les couleurs de départ sont les plus éloignées les unes des autres, puis chacune devient la moyenne des
    couleurs les plus proches d'elle. Le résultat ne dépend pas de l'ordre des touches.
    """
    if max_colors < 1:
        raise ValueError(f"il faut au moins une couleur : {max_colors}")
    counts = Counter(color for color in colors.values() if _lit(color))
    if len(counts) <= max_colors:
        return dict(colors)
    found = sorted(counts)

    centres = [max(found, key=lambda color: (counts[color], sum(color)))]
    distances = [1 << 30] * len(found)
    while len(centres) < max_colors:
        red, green, blue = centres[-1]
        distances = [
            min(known, (r - red) * (r - red) + (g - green) * (g - green) + (b - blue) * (b - blue))
            for known, (r, g, b) in zip(distances, found, strict=True)
        ]
        centres.append(found[distances.index(max(distances))])

    groups: list[list[Color]] = []
    for _ in range(_PASSES):
        previous, groups = groups, [[] for _ in centres]
        for color in found:
            groups[_nearest(color, centres)].append(color)
        if groups == previous:
            break
        centres = [_average(group, counts) if group else centre for group, centre in zip(groups, centres, strict=True)]

    merged = {color: centre for group, centre in zip(groups, centres, strict=True) for color in group}
    return {led: merged.get(color, color) for led, color in colors.items()}


def live_packets(colors: Mapping[int, Color], max_colors: int) -> list[bytes]:
    """Paquets d'une image : couleurs (rouge, vert, bleu) par numéro de LED. Les LED absentes sont éteintes."""
    for led, color in colors.items():
        if not 0 <= led < LED_COUNT:
            raise ValueError(f"numéro de LED hors limites : {led}")
        if len(color) != 3 or not all(isinstance(value, int) and 0 <= value <= 255 for value in color):
            raise ValueError(f"couleur incorrecte : {color!r}")
    lit = {led: tuple(color) for led, color in sorted(colors.items()) if _lit(color)}
    # Chaque couleur coûte 4 octets et chaque touche 1 : au-delà de 100 touches, la place limite les couleurs.
    lit = reduce_colors(lit, min(max_colors, (_MAX_DATA - len(lit)) // 4))
    if not lit:
        return [_report(CMD_LIVE, 1, 0, 0x23, bytes(3))]  # tout éteindre, comme le logiciel RK

    groups: dict[Color, list[int]] = {}
    for led, color in lit.items():
        groups.setdefault(color, []).append(led)
    data = b"".join(bytes([g, r, b, len(leds), *leds]) for (r, g, b), leds in groups.items())
    pieces = [data[start : start + _PIECE] for start in range(0, len(data), _PIECE)]
    return [_report(CMD_LIVE, len(pieces), index, 0x10 | len(piece), piece) for index, piece in enumerate(pieces)]


class WirelessTransport:
    """Le récepteur 2,4 GHz, ouvert seulement s'il est relié à un S98 qui répond.

    `send` écrit un paquet sans attendre : la pause entre les paquets d'une image revient à l'appelant.
    """

    _INPUT_SIZE = 64

    def __init__(
        self,
        device: DeviceInfo,
        open_handle: Callable[[], "hid.device"] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._sleep = sleep
        self._locks = reserve(device.path)
        handle = None
        try:
            handle = self._handle = (open_handle or hid.device)()
            handle.open_path(device.path)
            handle.set_nonblocking(1)
            # La longueur demandée est celle que le logiciel RK annonce pour chaque question.
            if self._ask(CMD_ONLINE, 0)[0] != 1:
                raise KeyboardAsleep("clavier hors ligne")
            if self._ask(CMD_IDENTITY, len(_S98)) != _S98:
                raise NotAnS98("identité inattendue")
        except BaseException as error:
            try:
                if handle is not None:
                    with contextlib.suppress(OSError):
                        handle.close()
            finally:
                release(self._locks)
            if isinstance(error, OSError):
                raise DeviceGone("récepteur injoignable") from error
            raise

    def send(self, report: bytes) -> None:
        check_wireless_report(report)
        try:
            written = self._handle.write(report)
        except OSError as error:
            raise DeviceGone("envoi impossible") from error
        if written < 0:
            raise DeviceGone("envoi impossible")

    def close(self) -> None:
        try:
            self._handle.close()
        finally:
            release(self._locks)

    def _ask(self, command: int, length: int) -> bytes:
        """Données de la réponse à une question de lecture."""
        for _ in range(_TRIES):
            while self._handle.read(self._INPUT_SIZE, 0):
                pass  # une réponse arrivée trop tard ne doit pas passer pour la nouvelle
            self.send(_report(command, 1, 0, length))
            self._sleep(_PAUSE_S)
            end = time.monotonic() + _ANSWER_S
            while time.monotonic() < end:
                # La somme de contrôle des réponses n'est pas fiable : le clavier en envoie de fausses.
                answer = bytes(self._handle.read(self._INPUT_SIZE, 100))
                if len(answer) > 5 and answer[:2] == bytes([REPORT_ID, command]) and not answer[2] & 0x80:
                    data = answer[5 : 5 + min(answer[4] & 15, _PIECE)]
                    if data:
                        return data
        raise KeyboardAsleep("pas de réponse")
