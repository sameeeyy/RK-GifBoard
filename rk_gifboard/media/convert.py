"""Conversion des images vers le format de l'écran."""

from PIL import Image

SCREEN_SIZE = (320, 172)


def _table(convert) -> bytes:
    return bytes(convert(value) & 0xFF for value in range(256))


_RED_HIGH = _table(lambda r: r & 0xF8)
_GREEN_HIGH = _table(lambda g: g >> 5)
_GREEN_LOW = _table(lambda g: (g & 0x1C) << 3)
_BLUE_LOW = _table(lambda b: b >> 3)

# Sens inverse : les bits forts sont recopiés en bas, pour que le blanc reste 255.
_HIGH_RED = _table(lambda h: (h & 0xF8) | (h >> 5))
_HIGH_GREEN = _table(lambda h: ((h & 0x07) << 5) | ((h & 0x07) >> 1))
_LOW_GREEN = _table(lambda low: (low & 0xE0) >> 3)
_LOW_BLUE = _table(lambda low: ((low & 0x1F) << 3) | ((low & 0x1F) >> 2))


def _merge(a: bytes, b: bytes) -> bytes:
    """OU binaire octet par octet. Passer par de grands entiers évite une boucle Python par pixel."""
    return (int.from_bytes(a) | int.from_bytes(b)).to_bytes(len(a))


def to_rgb565(image: Image.Image) -> bytes:
    """RGB565, octet fort en premier, de gauche à droite puis de haut en bas."""
    if image.size != SCREEN_SIZE:
        raise ValueError(f"image de {image.size}, attendu {SCREEN_SIZE}")
    rgb = image.convert("RGB").tobytes()
    red, green, blue = rgb[0::3], rgb[1::3], rgb[2::3]
    out = bytearray(len(red) * 2)
    out[0::2] = _merge(red.translate(_RED_HIGH), green.translate(_GREEN_HIGH))
    out[1::2] = _merge(green.translate(_GREEN_LOW), blue.translate(_BLUE_LOW))
    return bytes(out)


def from_rgb565(data: bytes) -> Image.Image:
    """Image telle que l'écran peut l'afficher, pour un aperçu fidèle."""
    high, low = data[0::2], data[1::2]
    rgb = bytearray(len(high) * 3)
    rgb[0::3] = high.translate(_HIGH_RED)
    rgb[1::3] = _merge(high.translate(_HIGH_GREEN), low.translate(_LOW_GREEN))
    rgb[2::3] = low.translate(_LOW_BLUE)
    return Image.frombytes("RGB", SCREEN_SIZE, bytes(rgb))
