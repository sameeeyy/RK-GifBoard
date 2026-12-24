"""Réglages propres à l'effet « Réactif » : taille des ondes et fond."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QSlider, QWidget

from ..lighting.effects import EFFECTS
from ..lighting.settings import PAINTED
from ..lighting.store import NO_GROUND
from .widgets import LABEL_WIDTH


class ReactiveControls(QWidget):
    """Dit ce que l'utilisateur choisit ; la page garde les réglages."""

    size_changed = Signal(int)
    ground_chosen = Signal(str)  # NO_GROUND, « Mes touches » ou une ambiance

    def __init__(self):
        super().__init__()
        label = QLabel("Taille", objectName="muted")
        label.setFixedWidth(LABEL_WIDTH)
        self.size = QSlider(Qt.Orientation.Horizontal, minimum=1, maximum=100, accessibleName="Taille des ondes")
        self.size.valueChanged.connect(self.size_changed)
        self.size_label = QLabel(alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.size_label.setFixedWidth(46)
        self.ground = QComboBox(accessibleName="Fond sous les ondes")
        for name, ground in (
            ("Noir", NO_GROUND),
            ("Mes touches", PAINTED),
            *((effect.name, effect.id) for effect in EFFECTS.values()),
        ):
            self.ground.addItem(name, ground)
        self.ground.activated.connect(lambda index: self.ground_chosen.emit(self.ground.itemData(index)))

        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(12)
        line.addWidget(label)
        line.addWidget(self.size, 1)
        line.addWidget(self.size_label)
        line.addWidget(QLabel("Fond", objectName="muted"))
        line.addWidget(self.ground)

    def show_values(self, size: int, ground: str) -> None:
        self.size.setValue(size)
        self.size_label.setText(f"{size} %")
        self.ground.setCurrentIndex(self.ground.findData(ground))
