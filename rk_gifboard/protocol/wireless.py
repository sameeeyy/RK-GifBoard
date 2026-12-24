"""Éclairage en direct par le récepteur 2,4 GHz : paquets, garde-fou et accès au récepteur."""

import contextlib
import math
import time
from collections import Counter
from collections.abc import Callable, Iterable, Mapping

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
_NOTICE = 0x0A  # annonce envoyée d'elle-même par le récepteur, jamais demandée
ALLOWED_COMMANDS = frozenset({CMD_LIVE, CMD_IDENTITY, CMD_ONLINE})

_PIECE = 14  # octets de données par paquet
_MAX_DATA = 200  # par image
_DARK = 12  # sur 255, par rapport à la touche la plus vive de l'image : une touche moins vive reste éteinte
_PASSES = 4  # ajustements des couleurs réduites : au-delà, le gain ne se voit plus

_S98 = bytes([6, 0, 0, 0, 0, 0x79])
_PAUSE_S = 0.012  # pause laissée après chaque paquet, comme le logiciel RK
_ANSWER_S = 1.0  # attente d'une réponse avant de reposer la question
_OPENING_S = 3.0  # pour les deux questions ensemble
_POLL_MS = 100  # au plus entre deux regards sur `cancelled`
_STALE = 64  # rapports en attente lus d'affilée, au plus


class KeyboardAsleep(DeviceGone):
    """Le récepteur est là, mais le clavier ne répond pas : éteint, en veille ou hors de portée."""


class NotAnS98(DeviceGone):
    """Le clavier relié au récepteur n'est pas un S98."""


def _report(command: int, count: int, index: int, fifth: int, data: bytes = b"") -> bytes:
    body = (bytes([REPORT_ID, command, count, index, fifth]) + data).ljust(REPORT_SIZE - 1, b"\0")
    return body + bytes([sum(body) & 0xFF])


# Les deux seules questions permises. La longueur est celle que le logiciel RK annonce pour chacune.
_ASK_ONLINE = _report(CMD_ONLINE, 1, 0, 0)
_ASK_IDENTITY = _report(CMD_IDENTITY, 1, 0, len(_S98))
_GONE = bytes([2, 0])  # données de l'annonce : le clavier n'est plus en ligne
_MAX_PACKETS = math.ceil(_MAX_DATA / _PIECE)


def _data(report: bytes, command: int) -> bytes:
    """Données d'un rapport reçu pour `command`, vides s'il s'agit d'autre chose ou d'un refus."""
    # La somme de contrôle des réponses n'est pas fiable : le clavier en envoie de fausses.
    if len(report) > 5 and report[:2] == bytes([REPORT_ID, command]) and not report[2] & 0x80:
        return report[5 : 5 + min(report[4] & 15, _PIECE)]
    return b""


def check_wireless_report(report: bytes) -> None:
    if len(report) != REPORT_SIZE:
        raise ForbiddenReport(f"taille {len(report)}, attendu {REPORT_SIZE}")
    if report[0] != REPORT_ID:
        raise ForbiddenReport(f"identifiant de rapport {report[0]:#04x}")
    if report[1] not in ALLOWED_COMMANDS:
        raise ForbiddenReport(f"commande {report[1]:#04x}")
    if report[-1] != sum(report[:-1]) & 0xFF:
        raise ForbiddenReport("somme de contrôle fausse")
    if report[1] != CMD_LIVE:
        if report not in (_ASK_ONLINE, _ASK_IDENTITY):
            raise ForbiddenReport("question inattendue")
        return
    count, index, fifth = report[2:5]
    if not (1 <= count <= _MAX_PACKETS and index < count):
        raise ForbiddenReport(f"paquet {index} sur {count}")
    if fifth == 0x23:  # tout éteindre
        used, alone = 0, count == 1
    else:
        used, alone = fifth - 0x10, True
        if not 1 <= used <= _PIECE:
            raise ForbiddenReport(f"longueur {fifth:#04x}")
    if not alone or any(report[5 + used : -1]):
        raise ForbiddenReport("données inattendues")


def _least_lit(colors: Iterable[Color]) -> int:
    """Plus petite composante la plus vive d'une touche allumée. Au moins 1 : le noir est toujours éteint."""
    brightest = max(map(max, colors), default=0)
    return max(1, math.ceil(_DARK * brightest / 255))


def _nearest(color: Color, centres: list[Color]) -> int:
    red, green, blue = color
    best, shortest = 0, 1 << 30
    for index, (r, g, b) in enumerate(centres):
        distance = (red - r) * (red - r) + (green - g) * (green - g) + (blue - b) * (blue - b)
        if distance < shortest:
            best, shortest = index, distance
    return best


def _average(colors: list[Color], counts: Mapping[Color, int], least: int) -> Color:
    total = sum(counts[color] for color in colors)
    mean = [sum(color[i] * counts[color] for color in colors) / total for i in range(3)]
    # Deux couleurs tout juste allumées peuvent donner une moyenne éteinte.
    gain = max(1, least / max(mean))
    return tuple(round(value * gain) for value in mean)


def reduce_colors(colors: Mapping[int, Color], max_colors: int, faint: int = 255) -> dict[int, Color]:
    """Ramène les touches allumées à `max_colors` couleurs au plus. Les touches éteintes ne changent pas.

    Les couleurs de départ sont les plus éloignées les unes des autres, puis chacune devient la moyenne des
    couleurs les plus proches d'elle. Le résultat ne dépend pas de l'ordre des touches. `faint` : voir `live_packets`.
    """
    if max_colors < 1:
        raise ValueError(f"il faut au moins une couleur : {max_colors}")
    least = min(_least_lit(colors.values()), faint)
    counts = Counter(color for color in colors.values() if max(color) >= least)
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
        centres = [
            _average(group, counts, least) if group else centre for group, centre in zip(groups, centres, strict=True)
        ]

    merged = {color: centre for group, centre in zip(groups, centres, strict=True) for color in group}
    return {led: merged.get(color, color) for led, color in colors.items()}


def _apart(one: Color, other: Color) -> int:
    return sum((a - b) * (a - b) for a, b in zip(one, other, strict=True))


def _over_ground(
    colors: Mapping[int, Color], ground: Mapping[int, Color], max_colors: int, faint: int
) -> dict[int, Color]:
    """Touches allumées d'une image où des ondes passent sur un fond, chacun ayant ses propres couleurs réduites.

    Le fond est réduit comme s'il était seul : une touche que les ondes n'ont pas atteinte garde donc sa couleur. Une
    touche à peine atteinte la garde aussi, tant qu'elle ressemble plus au fond qu'à une couleur des ondes.
    """
    dark: Color = (0, 0, 0)
    least = min(_least_lit(ground.values()), max(1, faint))
    room = (_MAX_DATA - len(colors)) // 4  # toutes les touches peuvent être allumées
    lit = {led: color for led, color in ground.items() if max(color) >= least}
    lit = reduce_colors(lit, min(max_colors, room - 1), least)
    max_waves = min(max_colors, room - len(set(lit.values())))

    # Pour chaque touche atteinte et allumée : sa couleur et l'écart avec le fond
    reached: dict[int, tuple[Color, int]] = {}
    for led, color in sorted(colors.items()):
        under = ground.get(led, dark)
        if color == under:
            continue
        change = _apart(color, under)
        if max(color) >= least:
            reached[led] = color, change
        elif _apart(color, dark) <= change:
            lit.pop(led, None)  # éteinte par une onde sombre

    # Les couleurs des ondes : d'abord les plus éloignées du fond et entre elles, puis des moyennes
    centres: list[Color] = []
    lacks = {led: change for led, (_, change) in reached.items()}
    while lacks and len(centres) < max_waves:
        farthest = max(lacks, key=lacks.__getitem__)
        if not lacks[farthest]:
            break
        centre = reached[farthest][0]
        centres.append(centre)
        lacks = {led: min(lack, _apart(reached[led][0], centre)) for led, lack in lacks.items()}
    groups: list[list[int]] = []
    for _ in range(_PASSES):
        previous, groups = groups, [[] for _ in centres]
        for led, (color, change) in reached.items():
            if centres and _apart(color, centres[nearest := _nearest(color, centres)]) < change:
                groups[nearest].append(led)
        if groups == previous:
            break
        for index, group in enumerate(groups):
            if group:
                counts = Counter(reached[led][0] for led in group)
                centres[index] = _average(list(counts), counts, least)
    for group, centre in zip(groups, centres, strict=True):
        lit |= dict.fromkeys(group, centre)
    return dict(sorted(lit.items()))


def live_packets(
    colors: Mapping[int, Color], max_colors: int, faint: int = 255, ground: Mapping[int, Color] | None = None
) -> list[bytes]:
    """Paquets d'une image : couleurs (rouge, vert, bleu) par numéro de LED. Les LED absentes sont éteintes.

    Une touche presque noire à côté de la plus vive est éteinte, sauf si elle atteint `faint` : une onde vive ne doit
    pas éteindre un fond faible.

    `ground` : la même image sans ses ondes. Le fond et les ondes ont alors chacun `max_colors` couleurs, pour qu'une
    onde ne change pas les touches qu'elle n'a pas atteintes.
    """
    for led, color in (*colors.items(), *(ground or {}).items()):
        if not 0 <= led < LED_COUNT:
            raise ValueError(f"numéro de LED hors limites : {led}")
        if len(color) != 3 or not all(isinstance(value, int) and 0 <= value <= 255 for value in color):
            raise ValueError(f"couleur incorrecte : {color!r}")
    # Chaque couleur coûte 4 octets et chaque touche 1 : au-delà de 100 touches, la place limite les couleurs.
    if ground is None:
        least = min(_least_lit(colors.values()), max(1, faint))
        lit = {led: tuple(color) for led, color in sorted(colors.items()) if max(color) >= least}
        lit = reduce_colors(lit, min(max_colors, (_MAX_DATA - len(lit)) // 4), least)
    else:
        lit = _over_ground(colors, ground, max_colors, faint)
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

    L'ouverture dure 3 s au plus. `cancelled` est consulté au moins toutes les 100 ms pendant qu'elle attend :
    s'il répond vrai, tout est refermé et `DeviceGone` est levée.

    `send` écrit un paquet sans attendre : la pause entre les paquets d'une image revient à l'appelant.
    """

    _INPUT_SIZE = 64

    def __init__(
        self,
        device: DeviceInfo,
        open_handle: Callable[[], "hid.device"] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        cancelled: Callable[[], bool] = lambda: False,
    ):
        self._sleep = sleep
        self._cancelled = cancelled
        self._locks = reserve(device.path)
        handle = None
        try:
            handle = self._handle = (open_handle or hid.device)()
            handle.open_path(device.path)
            handle.set_nonblocking(1)
            deadline = time.monotonic() + _OPENING_S
            if self._ask(_ASK_ONLINE, deadline)[0] != 1:
                raise KeyboardAsleep("clavier hors ligne")
            if self._ask(_ASK_IDENTITY, deadline) != _S98:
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

    def ask_online(self) -> None:
        """Redemande si le clavier est là, sans attendre. `online` lira la réponse."""
        self.send(_ASK_ONLINE)

    def online(self) -> bool | None:
        """Lit sans attendre tout ce qui est arrivé. Dernière nouvelle du clavier : là, parti, ou None sans nouvelle."""
        news = None
        try:
            for _ in range(_STALE):
                report = bytes(self._handle.read(self._INPUT_SIZE, 0))
                if not report:
                    break
                if data := _data(report, CMD_ONLINE):
                    news = data[0] == 1
                elif _data(report, _NOTICE)[:2] == _GONE:
                    news = False
        except OSError as error:
            raise DeviceGone("lecture impossible") from error
        return news

    def close(self) -> None:
        try:
            self._handle.close()
        finally:
            release(self._locks)

    def _ask(self, question: bytes, deadline: float) -> bytes:
        """Données de la réponse à une question de lecture, reposée tant que `deadline` n'est pas passée."""
        command = question[1]
        while time.monotonic() < deadline:
            # Une réponse arrivée trop tard ne doit pas passer pour la nouvelle. Le nombre est limité : un
            # récepteur bavard ne doit pas retenir l'ouverture.
            for _ in range(_STALE):
                if not self._read(0):
                    break
            self.send(question)
            self._sleep(_PAUSE_S)
            end = min(time.monotonic() + _ANSWER_S, deadline)
            while (left := end - time.monotonic()) > 0:
                if data := _data(self._read(min(_POLL_MS, math.ceil(left * 1000))), command):
                    return data
        raise KeyboardAsleep("pas de réponse")

    def _read(self, timeout_ms: int) -> bytes:
        if self._cancelled():
            raise DeviceGone("ouverture abandonnée")
        return bytes(self._handle.read(self._INPUT_SIZE, timeout_ms))
