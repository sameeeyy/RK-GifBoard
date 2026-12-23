"""Mise à l'heure du clavier."""

import time
from collections.abc import Callable
from datetime import datetime

from .packets import time_packet
from .transport import Transport


def send_time(transport: Transport, now: datetime, volume: int, sleep: Callable[[float], None] = time.sleep) -> None:
    transport.drain()
    transport.send(time_packet(now, volume))
    # Laisser le clavier traiter la commande avant de fermer la liaison.
    sleep(0.5)
