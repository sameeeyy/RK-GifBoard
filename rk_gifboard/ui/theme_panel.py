"""Page « Thèmes »."""

from PySide6.QtCore import QSize, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QButtonGroup,
    QColorDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..media.animation import Animation
from ..themes import THEMES
from .cards import PictureButton
from .tasks import LatestTask


class ThemePanel(QWidget):
    chosen = Signal(object)  # Animation

    def __init__(self):
        super().__init__()
        self._colors = {theme.id: theme.colors for theme in THEMES}
        self._results: dict[str, Animation] = {}
        self._current = THEMES[0]
        self._ready = False
        self.cards: list[PictureButton] = []
        self._tasks: dict[str, LatestTask] = {}

        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(4)
        grid.setColumnStretch(2, 1)
        group = QButtonGroup(self)
        for i, theme in enumerate(THEMES):
            card = PictureButton(QSize(324, 176), theme.name)
            card.setCheckable(True)
            card.clicked.connect(lambda _=False, t=theme: self._select(t))
            group.addButton(card)
            self.cards.append(card)
            grid.addWidget(card, i // 2 * 2, i % 2)
            grid.addWidget(QLabel(theme.name), i // 2 * 2 + 1, i % 2)
            task = LatestTask(self)
            task.done.connect(lambda animation, t=theme, c=card: self._on_rendered(t, c, animation))
            self._tasks[theme.id] = task
        self.cards[0].setChecked(True)

        self.text = QLineEdit()
        self.text.setMaxLength(60)
        self.text.setPlaceholderText("Texte au centre (facultatif)")
        self.text.textChanged.connect(self._render_current)
        self.color_buttons = [QPushButton("Couleur 1…"), QPushButton("Couleur 2…")]
        for i, button in enumerate(self.color_buttons):
            button.clicked.connect(lambda _=False, n=i: self._choose_color(n))
        reset = QPushButton("Couleurs d'origine")
        reset.clicked.connect(self._reset_colors)
        self.open_button = QPushButton("Ouvrir dans l'éditeur")
        self.open_button.setEnabled(False)
        self.open_button.clicked.connect(lambda: self.chosen.emit(self._results[self._current.id]))
        options = QHBoxLayout()
        options.addWidget(self.text, 1)
        for button in (*self.color_buttons, reset, self.open_button):
            options.addWidget(button)

        page = QVBoxLayout(self)
        page.setContentsMargins(24, 4, 24, 16)
        page.setSpacing(16)
        page.addLayout(options)
        page.addLayout(grid)
        page.addStretch()

    def activate(self) -> None:
        if not self._ready:
            self._ready = True
            for theme in THEMES:
                self._render(theme)

    def _select(self, theme) -> None:
        self._current = theme
        # Le texte est commun : la carte choisie doit le montrer.
        self._render(theme)

    def _render_current(self) -> None:
        self._render(self._current)

    def _render(self, theme) -> None:
        colors = self._colors[theme.id]
        text = self.text.text().strip() if theme is self._current else ""
        if theme is self._current:
            self.open_button.setEnabled(False)
        self._tasks[theme.id].submit(lambda: theme.render(colors, text))

    def _on_rendered(self, theme, card: PictureButton, animation: Animation) -> None:
        self._results[theme.id] = animation
        card.show_images([f.image for f in animation.frames], animation.frames[0].duration_ms)
        if theme is self._current:
            self.open_button.setEnabled(True)

    def _choose_color(self, number: int) -> None:
        colors = list(self._colors[self._current.id])
        color = QColorDialog.getColor(QColor(*colors[number]), self, f"Couleur {number + 1}")
        if color.isValid():
            colors[number] = (color.red(), color.green(), color.blue())
            self._colors[self._current.id] = tuple(colors)
            self._render_current()

    def _reset_colors(self) -> None:
        self._colors[self._current.id] = self._current.colors
        self._render_current()
