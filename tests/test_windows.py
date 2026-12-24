import ctypes
from types import SimpleNamespace

import pytest

from rk_gifboard import windows


def at(monkeypatch, last, now, works=True):
    """Windows simulé : instants de la dernière action et de maintenant, en millisecondes sur 32 bits."""

    def last_input(info):
        info._obj.dwTime = last
        return works

    tick = ctypes.c_int32(now).value  # ctypes rend un entier signé
    dlls = SimpleNamespace(
        user32=SimpleNamespace(GetLastInputInfo=last_input), kernel32=SimpleNamespace(GetTickCount=lambda: tick)
    )
    monkeypatch.setattr(ctypes, "windll", dlls)
    return windows.idle_seconds()


@pytest.mark.parametrize(
    "last, now, seconds",
    [
        (1000, 1000, 0),
        (1000, 301_000, 300),
        (0x7FFFFF00, 0x80000100, 0.512),  # l'entier signé devient négatif
        (0xFFFFFF00, 0x00000100, 0.512),  # le compteur repart de zéro tous les 49,7 jours
        (0xFFFFFFFF, 0, 0.001),
        (1016, 1000, 0),  # une action notée juste après la lecture de l'heure
        (0x00000010, 0xFFFFFFF0, 0),
        (0, 0x7FFFFFFF, 2147483.647),
        (0, 0x80000000, 0),
    ],
)
def test_idle_time(monkeypatch, last, now, seconds):
    assert at(monkeypatch, last, now) == seconds


def test_unknown_idle_time_never_pauses_the_light(monkeypatch):
    assert at(monkeypatch, 1000, 900_000, works=False) == 0
