from math import floor

from .base import BLACK, POINTS, blend, chance, smooth


def _columns(scale: float, start: int = 0) -> tuple[tuple[int, float], ...]:
    """Pour chaque touche, sa colonne de hasard et la part de la colonne suivante."""
    return tuple((floor(x * scale) + start, smooth(x * scale % 1)) for x, _ in POINTS)


_WIDE, _THIN = _columns(3.2), _columns(5.5, start=40)


class Fire:
    """Flammes qui montent de la rangée du bas ; les couleurs vont de la pointe au foyer."""

    id = "fire"
    name = "Feu"
    colors = ((255, 20, 0), (255, 100, 0), (255, 210, 30))
    uses_direction = False

    def draw(self, phase, colors, direction):
        ramp = (BLACK, *colors)
        image = []
        for (_, y), wide, thin in zip(POINTS, _WIDE, _THIN, strict=True):
            flames = 0.65 * _noise(*wide, 2.2 * y + 2.2 * phase) + 0.35 * _noise(*thin, 4 * y + 5 * phase)
            heat = smooth(1.05 * y + 1.5 * flames - 0.85)
            image.append(blend(ramp, heat * len(colors)))
        return image


def _noise(column: int, right: float, y: float) -> float:
    """Hasard adouci entre les cases voisines."""
    step = floor(y)
    down = smooth(y - step)
    top = chance(column, step) * (1 - right) + chance(column + 1, step) * right
    bottom = chance(column, step + 1) * (1 - right) + chance(column + 1, step + 1) * right
    return top * (1 - down) + bottom * down
