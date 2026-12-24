"""Couleurs et polices. L'interface reste discrète ; le clavier clair dessiné au centre porte l'identité."""

from PySide6.QtGui import QColor, QPen

INK = "#221F2E"  # fond
PANEL = "#2B2739"
RAISED = "#3B3550"
LINE = "#4A4363"
TEXT = "#EFECF6"
MUTED = "#B0A9C4"
AMBER = "#FFB454"  # action principale
GOOD = "#7FD6A4"
BAD = "#FF8A80"

CASE = "#DAD5E3"  # coque du clavier
CASE_EDGE = "#B9B2C6"
KEY = "#F4F1F8"
BEZEL = "#15131C"

DISPLAY = "Bahnschrift"
BODY = "Segoe UI"


def color(value: str) -> QColor:
    return QColor(value)


def pen(value: str, width: float) -> QPen:
    return QPen(QColor(value), width)


SHEET = f"""
* {{ font-family: "{BODY}"; font-size: 14px; color: {TEXT}; }}
QMainWindow, QDialog, QMessageBox {{ background: {INK}; }}
QLabel {{ background: transparent; }}
#title {{ font-family: "{DISPLAY}"; font-size: 24px; }}
#summary {{ font-family: "{DISPLAY}"; font-size: 18px; }}
#muted {{ color: {MUTED}; }}
#message[tone="good"] {{ color: {GOOD}; }}
#message[tone="bad"] {{ color: {BAD}; }}
#footer {{ background: {PANEL}; }}

QPushButton {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 6px; padding: 7px 14px; }}
QPushButton:hover {{ border-color: {MUTED}; }}
QPushButton:focus {{ border-color: {AMBER}; }}
QPushButton:disabled {{ color: #857E9A; background: {PANEL}; border-color: {PANEL}; }}
#send {{ background: {AMBER}; border-color: {AMBER}; color: #2A1B00; font-size: 16px; font-weight: 600; padding: 11px 22px; }}
#send:hover {{ background: #FFC477; }}
#send:focus {{ border-color: {TEXT}; }}
#send:disabled {{ background: {RAISED}; border-color: {RAISED}; color: {MUTED}; }}

QPushButton#nav {{ background: transparent; border: 1px solid transparent; text-align: left; padding: 10px 12px; }}
QPushButton#nav:hover {{ background: {PANEL}; }}
QPushButton#nav:checked {{ background: {RAISED}; }}
QPushButton#nav:focus {{ border-color: {AMBER}; }}

QPushButton#choice {{ background: {PANEL}; border: 2px solid {PANEL}; padding: 6px 12px; }}
QPushButton#choice:hover {{ border-color: {LINE}; }}
QPushButton#choice:checked {{ background: {TEXT}; border-color: {TEXT}; color: {INK}; }}
QPushButton#choice:focus {{ border-color: {AMBER}; }}
QPushButton#choice:disabled {{ background: {INK}; border-color: {PANEL}; color: #857E9A; }}
QPushButton#choice:checked:disabled {{ background: {PANEL}; }}
QPushButton#tool:checked {{ background: {TEXT}; border-color: {TEXT}; color: {INK}; }}
QPushButton#tool:checked:focus {{ border: 2px solid {AMBER}; padding: 6px 13px; }}
QPushButton#small {{ padding: 0; font-size: 18px; }}
QLabel#muted:disabled {{ color: #857E9A; }}

QTabWidget::pane {{ border: none; background: {PANEL}; border-radius: 6px; border-top-left-radius: 0; }}
QTabWidget > QWidget {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {MUTED}; padding: 9px 16px; border-radius: 6px 6px 0 0; }}
QTabBar::tab:selected {{ background: {PANEL}; color: {TEXT}; }}
QTabBar::tab:focus {{ color: {AMBER}; }}

QSlider {{ min-height: 24px; }}
QSlider::groove:horizontal {{ height: 4px; background: {LINE}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {MUTED}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; background: {TEXT}; }}
QSlider::handle:horizontal:focus {{ background: {AMBER}; }}
QSlider::handle:horizontal:disabled, QSlider::sub-page:horizontal:disabled {{ background: {LINE}; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; background: {INK}; border: 1px solid {MUTED}; border-radius: 4px; }}
QCheckBox::indicator:checked {{ background: {TEXT}; border-color: {TEXT}; }}
QCheckBox::indicator:focus {{ border: 2px solid {AMBER}; width: 14px; height: 14px; }}

QLineEdit, QComboBox, QSpinBox {{ background: {INK}; border: 1px solid {LINE}; border-radius: 6px; padding: 6px 10px; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {AMBER}; }}
QComboBox QAbstractItemView {{ background: {PANEL}; selection-background-color: {RAISED}; }}
QProgressBar {{ background: {RAISED}; border: none; border-radius: 4px; max-height: 8px; }}
QProgressBar::chunk {{ background: {AMBER}; border-radius: 4px; }}
QScrollArea, #plain {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
QToolTip {{ background: {PANEL}; color: {TEXT}; border: 1px solid {LINE}; padding: 4px; }}
"""
