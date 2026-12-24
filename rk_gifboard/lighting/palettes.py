"""Couleurs qui vont bien ensemble, toutes prêtes pour les effets."""

from dataclasses import dataclass

from ..media.animation import Color


@dataclass(frozen=True)
class Palette:
    name: str
    colors: tuple[Color, ...]


# Des couleurs vives : des LED rendent mal les teintes pâles ou sombres.
PALETTES: tuple[Palette, ...] = (
    Palette("Arc-en-ciel", ((255, 0, 0), (255, 200, 0), (0, 230, 110), (60, 60, 255))),
    Palette("Coucher de soleil", ((255, 120, 0), (255, 0, 90), (110, 0, 255))),
    Palette("Braise", ((255, 20, 0), (255, 90, 0), (255, 190, 0))),
    Palette("Forêt", ((0, 130, 40), (60, 255, 0), (210, 255, 60))),
    Palette("Océan", ((0, 40, 255), (0, 170, 255), (0, 255, 190))),
    Palette("Banquise", ((255, 255, 255), (130, 220, 255), (0, 110, 255))),
    Palette("Néon", ((255, 0, 200), (120, 0, 255), (0, 240, 255), (180, 255, 0))),
    Palette("Bonbon", ((255, 60, 160), (255, 170, 210), (120, 200, 255))),
)
