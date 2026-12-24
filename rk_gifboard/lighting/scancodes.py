"""Code envoyé par une touche du S98 -> position de cette touche dans `KEYS`."""

from .layout import KEYS

# code:LED. La touche Fn (LED 59) n'envoie rien.
_PLAIN = """
01:0 3B:12 3C:18 3D:24 3E:30 3F:36 40:42 41:48 42:54 43:60 44:66 57:72 58:78
29:1 02:7 03:13 04:19 05:25 06:31 07:37 08:43 09:49 0A:55 0B:61 0C:67 0D:73 0E:79 45:91 37:103 4A:109
0F:2 10:8 11:14 12:20 13:26 14:32 15:38 16:44 17:50 18:56 19:62 1A:68 1B:74 1C:81 47:92 48:98 49:104 4E:110
3A:3 1E:9 1F:15 20:21 21:27 22:33 23:39 24:45 25:51 26:57 27:63 28:69 2B:75 4B:93 4C:99 4D:105
2A:4 56:76 2C:10 2D:16 2E:22 2F:28 30:34 31:40 32:46 33:52 34:58 35:64 36:82 4F:94 50:100 51:106
1D:5 38:17 39:35 52:101 53:107
"""
# Les mêmes codes, précédés de E0
_EXTENDED = "35:97 1C:112 1D:65 38:53 5B:11 47:85 48:88 49:86 4B:83 4D:95 50:89 51:87 53:84"

_INDEX = {key.led: index for index, key in enumerate(KEYS)}


def _positions(table: str) -> dict[int, int]:
    pairs = (pair.split(":") for pair in table.split())
    return {int(code, 16): _INDEX[int(led)] for code, led in pairs}


_POSITIONS = {False: _positions(_PLAIN), True: _positions(_EXTENDED)}


def key_index(make_code: int, extended: bool) -> int | None:
    return _POSITIONS[extended].get(make_code)
