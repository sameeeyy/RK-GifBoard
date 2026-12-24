"""Outils de « Mes touches » : zones, gomme et annulation."""

from PySide6.QtCore import Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QWidget

from ..lighting.layout import ZONES
from .widgets import LABEL_WIDTH

_ZONES_PER_LINE = 4


class PaintTools(QWidget):
    """Dit ce que l'utilisateur demande ; la page garde le dessin et ses étapes."""

    zone_wanted = Signal(str)  # identifiant dans ZONES
    undo_wanted = Signal()

    def __init__(self):
        super().__init__()
        self.zone_buttons = {}
        lines = [QHBoxLayout() for _ in range(0, len(ZONES), _ZONES_PER_LINE)]
        for i, (zone, (name, _)) in enumerate(ZONES.items()):
            button = QPushButton(name)
            button.clicked.connect(lambda _=False, z=zone: self.zone_wanted.emit(z))
            lines[i // _ZONES_PER_LINE].addWidget(button)
            self.zone_buttons[zone] = button

        self.eraser_button = QPushButton("Gomme", objectName="tool", checkable=True)
        self.eraser_button.setToolTip("Éteint les touches au lieu de les colorier")
        self.undo_button = QPushButton("Annuler")
        self.undo_button.setToolTip("Défait le dernier geste (Ctrl+Z)")
        self.undo_button.clicked.connect(self.undo_wanted)
        # Sans effet quand le bouton est grisé ou caché. Un champ de texte garde son propre Ctrl+Z.
        QShortcut(QKeySequence(QKeySequence.StandardKey.Undo), self).activated.connect(self.undo_button.click)
        actions = QHBoxLayout()
        actions.addWidget(self.eraser_button)
        actions.addWidget(self.undo_button)

        page = QGridLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.setHorizontalSpacing(12)
        page.setVerticalSpacing(8)
        page.setColumnMinimumWidth(0, LABEL_WIDTH)
        page.setColumnStretch(1, 1)
        hint = QLabel("Cliquez ou glissez sur les touches pour les colorier", objectName="muted")
        page.addWidget(hint, 0, 0, 1, 2)
        page.addWidget(QLabel("Zones", objectName="muted"), 1, 0)
        page.addWidget(QLabel("Outils", objectName="muted"), len(lines) + 1, 0)
        for row, line in enumerate((*lines, actions), 1):
            line.setSpacing(6)
            line.addStretch()
            page.addLayout(line, row, 1)
        self.set_can_undo(False)

    @property
    def erasing(self) -> bool:
        return self.eraser_button.isChecked()

    def stop_erasing(self) -> None:
        self.eraser_button.setChecked(False)

    def set_can_undo(self, possible: bool) -> None:
        self.undo_button.setEnabled(possible)
