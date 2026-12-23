"""Réglages de la recherche en ligne."""

from keyring.errors import KeyringError
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from ..providers import PROVIDERS, ContentFilter
from ..settings import Settings

_LEVELS = {
    "Tout public": ContentFilter.FAMILY,
    "Adolescents et adultes": ContentFilter.TEEN,
    "Sans filtre": ContentFilter.OFF,
}


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self._settings = settings
        self.changed = False
        self.setWindowTitle("Réglages de la recherche de GIF")
        self.setMinimumWidth(520)

        self.provider = QComboBox()
        for name, provider in PROVIDERS.items():
            self.provider.addItem(provider.name, name)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.link = QPushButton()
        self.link.clicked.connect(self._open_key_page)
        self.forget = QPushButton("Effacer la clé")
        self.forget.clicked.connect(self._forget)
        self.content = QComboBox()
        self.content.addItems(_LEVELS)
        self.content.setCurrentText(next(text for text, level in _LEVELS.items() if level == settings.content))

        keys = QHBoxLayout()
        keys.addWidget(self.link)
        keys.addWidget(self.forget)
        keys.addStretch()
        form = QFormLayout()
        form.setVerticalSpacing(12)
        form.addRow("Service", self.provider)
        form.addRow("Clé", self.key)
        form.addRow("", keys)
        form.addRow("Contenu", self.content)
        self.note = QLabel(
            "La clé est gardée dans le Gestionnaire d'identification de Windows. "
            "Le service reçoit seulement cette clé et vos recherches.",
            objectName="muted",
        )
        self.note.setWordWrap(True)

        cancel = QPushButton("Fermer sans enregistrer")
        cancel.clicked.connect(self.reject)
        self.save_button = QPushButton("Enregistrer")
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self._save)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(self.save_button)

        page = QVBoxLayout(self)
        page.setContentsMargins(24, 20, 24, 20)
        page.setSpacing(16)
        page.addLayout(form)
        page.addWidget(self.note)
        page.addLayout(buttons)

        self.provider.currentIndexChanged.connect(self._show_provider)
        self.provider.setCurrentIndex(self.provider.findData(settings.provider))
        self._show_provider()

    def _show_provider(self) -> None:
        name = self.provider.currentData()
        saved = self._settings.keys.get(name) is not None
        self.key.clear()
        self.key.setPlaceholderText("Clé déjà enregistrée" if saved else "Collez votre clé ici")
        self.forget.setEnabled(saved)
        self.link.setText(f"Obtenir une clé {PROVIDERS[name].name}")

    def _open_key_page(self) -> None:
        QDesktopServices.openUrl(QUrl(PROVIDERS[self.provider.currentData()].key_page))

    def _forget(self) -> None:
        self._settings.keys.forget(self.provider.currentData())
        self.changed = True
        self._show_provider()

    def _save(self) -> None:
        try:
            self._settings.save(self.provider.currentData(), _LEVELS[self.content.currentText()], self.key.text())
        except (KeyringError, OSError):
            self.note.setText("Enregistrement refusé par Windows. Redémarrez RK GifBoard et réessayez.")
            return
        self.key.clear()
        self.changed = True
        self.accept()
