"""Conversion des images vers le format de l'écran."""

from PIL import Image

SCREEN_SIZE = (320, 172)


def to_rgb565(image: Image.Image) -> bytes:
    """RGB565, octet fort en premier, de gauche à droite puis de haut en bas."""
    if image.size != SCREEN_SIZE:
        raise ValueError(f"image de {image.size}, attendu {SCREEN_SIZE}")
    rgb = image.convert("RGB").tobytes()
    out = bytearray(len(rgb) // 3 * 2)
    out[0::2] = bytes((r & 0xF8) | (g >> 5) for r, g in zip(rgb[0::3], rgb[1::3]))
    out[1::2] = bytes(((g & 0x1C) << 3) | (b >> 3) for g, b in zip(rgb[1::3], rgb[2::3]))
    return bytes(out)
