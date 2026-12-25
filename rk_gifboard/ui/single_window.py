"""Une seule fenêtre à la fois : un second lancement montre la première et lui confie son fichier."""

import logging
import os
import re
import time
from functools import partial
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from ..windows import SingleUse, allow_foreground, user_key

log = logging.getLogger(__name__)

_ANSWER_S = 2.0
_RETRY_S = 0.05
_LIMIT = 100_000  # octets : plus que le plus long chemin permis par Windows
_ANSWER = b"ok\n"


class SingleWindow(QObject):
    show_wanted = Signal(str)  # fichier à ouvrir, ou texte vide
    network_file_refused = Signal()  # juste après `show_wanted`

    def __init__(self, name: str, parent: QObject | None = None):
        super().__init__(parent)
        self._name = f"{name} {user_key()}"  # deux utilisateurs connectés ont chacun leur fenêtre
        self._lock: SingleUse | None = None
        self._server: QLocalServer | None = None

    def claim(self, file: str | None, quiet: bool = False) -> bool:
        """Faux si une autre fenêtre a répondu qu'elle se montre. Sans réponse en 2 secondes, on démarre quand même.

        `quiet` : faux aussitôt si une autre est là, sans lui demander de se montrer.
        """
        if quiet:
            if not self._reserve():
                return False
            self._listen()
            return True
        # Le dossier courant de l'autre programme n'est pas le nôtre.
        message = (os.path.abspath(file) if file else "").encode("utf-8", "replace") + b"\n"
        deadline = time.monotonic() + _ANSWER_S
        while not self._reserve():
            if _ask(self._name, message, deadline):
                return False
            if time.monotonic() >= deadline:
                log.warning("L'autre fenêtre ne répond pas : démarrage normal")
                break
            time.sleep(_RETRY_S)  # elle démarre ou se ferme peut-être
        self._listen()
        return True

    def stop_answering(self) -> None:
        """La fenêtre va se fermer : le prochain lancement attend son tour au lieu de lui confier un fichier perdu."""
        if self._server:
            self._server.close()

    def close(self) -> None:
        self.stop_answering()
        if self._lock:
            self._lock.release()
            self._lock = None

    def _reserve(self) -> bool:
        """Windows libère ce nom même après un plantage."""
        try:
            self._lock = SingleUse(f"{self._name} (fenêtre)")
        except OSError:
            return False
        return True

    def _listen(self) -> None:
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)  # même utilisateur seulement
        self._server.newConnection.connect(self._on_connection)
        if not self._server.listen(self._name):
            log.warning("Fenêtre unique impossible : %s", self._server.errorString())

    def _on_connection(self) -> None:
        while socket := self._server.nextPendingConnection():
            socket.setReadBufferSize(_LIMIT)
            socket.disconnected.connect(socket.deleteLater)
            # Personne ne garde la connexion ouverte sans rien dire.
            QTimer(socket, singleShot=True, interval=round(_ANSWER_S * 1000), timeout=socket.abort).start()
            socket.readyRead.connect(partial(self._read, socket))
            self._read(socket)  # le message est peut-être déjà là

    def _read(self, socket: QLocalSocket) -> None:
        if not self._server.isListening():
            socket.abort()  # connecté juste avant `stop_answering`
            return
        if not socket.canReadLine():
            if socket.bytesAvailable() >= _LIMIT:
                socket.abort()
            return
        path = _path(bytes(socket.readLine()))
        socket.readyRead.disconnect()  # un seul message par connexion
        socket.write(_ANSWER)
        socket.flush()
        self.show_wanted.emit(_checked_file(path))
        if _on_network(path):
            self.network_file_refused.emit()


def _ask(name: str, message: bytes, deadline: float) -> bool:
    """Vrai si l'autre fenêtre a bien reçu le message."""

    def left() -> int:
        return max(1, round((deadline - time.monotonic()) * 1000))

    socket = QLocalSocket()
    try:
        socket.connectToServer(name)
        if not socket.waitForConnected(left()):
            return False
        allow_foreground()
        socket.write(message)
        while not socket.canReadLine():
            if time.monotonic() >= deadline or not socket.waitForReadyRead(left()):
                return False
        return bytes(socket.readLine()) == _ANSWER
    finally:
        socket.abort()


def _path(message: bytes) -> str:
    """Le chemin reçu, ou un texte vide s'il est illisible."""
    try:
        return message.decode("utf-8").removesuffix("\n")
    except UnicodeDecodeError:
        return ""


def _on_network(text: str) -> bool:
    """D'après son écriture seulement : \\\\serveur\\… ou \\\\?\\UNC\\serveur\\…"""
    return re.match(r"\\\\([^\\?.]|\?\\UNC\\)", text.replace("/", "\\"), re.IGNORECASE) is not None


def _checked_file(text: str) -> str:
    """Le chemin reçu s'il désigne un fichier existant d'un disque du PC, sinon un texte vide."""
    if not text:
        return ""
    # Une lettre de lecteur est exigée : ouvrir un chemin réseau enverrait l'identité de l'utilisateur à un serveur.
    if re.match(r"[A-Za-z]:[\\/]", text) and Path(text).is_file():
        return text
    log.warning("Fichier transmis refusé")
    return ""
