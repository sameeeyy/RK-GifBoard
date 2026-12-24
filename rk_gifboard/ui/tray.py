"""Icône près de l'horloge, pour garder l'éclairage allumé sans la fenêtre."""

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

_Reason = QSystemTrayIcon.ActivationReason


class Tray(QObject):
    open_wanted = Signal()
    switch_wanted = Signal()
    quit_wanted = Signal()

    def __init__(self, icon: QIcon, parent: QObject | None = None):
        super().__init__(parent)
        self.menu = QMenu()
        self.menu.addAction("Ouvrir RK GifBoard", self.open_wanted.emit)
        self.switch_action = self.menu.addAction("", self.switch_wanted.emit)
        self.menu.addSeparator()
        self.menu.addAction("Quitter", self.quit_wanted.emit)
        self.set_on(False)
        self._icon = QSystemTrayIcon(icon, self)
        self._icon.setToolTip("RK GifBoard")
        self._icon.setContextMenu(self.menu)
        self._icon.activated.connect(self._on_activated)
        self._icon.messageClicked.connect(self.open_wanted)
        self._icon.show()

    def available(self) -> bool:
        """Faux si l'icône ne peut pas être vue : une fenêtre cachée serait alors perdue."""
        return self._icon.isSystemTrayAvailable() and self._icon.isVisible()

    def set_on(self, on: bool) -> None:
        self.switch_action.setText("Éteindre l'éclairage" if on else "Allumer l'éclairage")

    def explain(self) -> None:
        self._icon.showMessage(
            "L'animation continue",
            "RK GifBoard reste ouvert. Son icône est près de l'horloge, parfois derrière la petite flèche : "
            "cliquez dessus pour rouvrir la fenêtre, ou faites un clic droit pour quitter.",
            self._icon.icon(),
        )

    def report(self, text: str, failed: bool) -> None:
        """Résultat d'un envoi, quand la fenêtre n'est pas là pour le montrer."""
        self._icon.showMessage(
            "Envoi au clavier", text, QSystemTrayIcon.MessageIcon.Warning if failed else self._icon.icon()
        )

    def light_stopped(self, text: str) -> None:
        """Éclairage arrêté sans que l'utilisateur l'ait demandé, quand la fenêtre n'est pas là pour le dire."""
        self._icon.showMessage("Éclairage arrêté", text, QSystemTrayIcon.MessageIcon.Warning)

    def remove(self) -> None:
        self._icon.hide()

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (_Reason.Trigger, _Reason.DoubleClick):
            self.open_wanted.emit()
