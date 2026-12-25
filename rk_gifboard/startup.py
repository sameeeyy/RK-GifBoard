"""Lancement avec Windows, pour l'utilisateur actuel seulement et sans droits administrateur."""

import logging
import sys
import winreg
from pathlib import Path

log = logging.getLogger(__name__)

BACKGROUND = "--background"  # s'ouvre près de l'horloge, sans fenêtre

_NAME = "RK GifBoard"
_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
# Le choix fait dans le Gestionnaire des tâches ou les Paramètres de Windows : premier octet impair, refusé.
_APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
_LIMIT = 260  # caractères : au-delà, Windows ne lance pas la commande


class Startup:
    """Rien n'est gardé ici : Windows seul sait si le programme est lancé avec lui."""

    def __init__(self, program: Path):
        self._command = f'"{program}" {BACKGROUND}'

    def enabled(self) -> bool:
        """Vrai si Windows lance ce programme-ci, et non une autre copie ou un dossier déplacé depuis."""
        try:
            command, approved = _read(_RUN), _read(_APPROVED)
        except OSError:
            log.warning("Démarrage avec Windows illisible", exc_info=True)
            return False
        refused = isinstance(approved, bytes) and bool(approved) and approved[0] % 2 == 1
        return isinstance(command, str) and command.lower() == self._command.lower() and not refused

    def set(self, enabled: bool) -> None:
        """OSError si Windows refuse."""
        if not enabled:
            _delete(_RUN)
        elif len(self._command) > _LIMIT:
            raise OSError("chemin du programme trop long pour le démarrage de Windows")
        else:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN) as key:
                winreg.SetValueEx(key, _NAME, 0, winreg.REG_SZ, self._command)
        _delete(_APPROVED)  # sinon un ancien refus l'emporterait sur la case que l'utilisateur vient de cocher


def current() -> Startup | None:
    """None depuis les sources : l'environnement Python du projet n'est pas un programme installé."""
    return Startup(Path(sys.executable)) if getattr(sys, "frozen", False) else None


def _read(path: str) -> object:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return winreg.QueryValueEx(key, _NAME)[0]
    except FileNotFoundError:
        return None


def _delete(path: str) -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, _NAME)
    except FileNotFoundError:
        pass
