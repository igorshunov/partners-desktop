"""Единственное место, где заданы шрифты, цвета и пути к ресурсам оформления.

Чтобы привести внешний вид к руководству по стилю, достаточно изменить константы ниже
и заменить файлы в каталоге app/resources (логотип и значок приложения).
"""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QIcon, QPixmap
from PySide6.QtWidgets import QApplication

# --- Ресурсы -------------------------------------------------------------------------------
RESOURCES_DIR = Path(__file__).resolve().parent.parent / "resources"
ICON_PATH = RESOURCES_DIR / "app_icon.png"
LOGO_PATH = RESOURCES_DIR / "logo.png"
LOGO_HEIGHT = 44

# --- Шрифты (первое найденное в системе семейство будет использовано) -----------------------
FONT_FAMILIES = ("Segoe UI", "Helvetica Neue", "Arial")
FONT_SIZE_BASE = 10
FONT_SIZE_TITLE = 17
FONT_SIZE_SUBTITLE = 10
FONT_SIZE_TABLE_HEADER = 10

# --- Цвета ---------------------------------------------------------------------------------
COLOR_BACKGROUND = "#F4F6FA"
COLOR_SURFACE = "#FFFFFF"
COLOR_HEADER_BACKGROUND = "#FFFFFF"
COLOR_ACCENT = "#2F4B7C"
COLOR_BUTTON_BACKGROUND = "#2F4B7C"
COLOR_BUTTON_TEXT = "#FFFFFF"
COLOR_BUTTON_HOVER = "#3C5E99"
COLOR_BUTTON_DISABLED = "#B8C0CF"
COLOR_SECONDARY_BUTTON_BACKGROUND = "#E3E8F1"
COLOR_SECONDARY_BUTTON_TEXT = "#2F4B7C"
COLOR_SECONDARY_BUTTON_HOVER = "#D3DBEA"
COLOR_TEXT = "#1F2937"
COLOR_TEXT_MUTED = "#6B7280"
COLOR_BORDER = "#CBD2DE"
COLOR_TABLE_ALTERNATE_ROW = "#F2F5FA"
COLOR_TABLE_HEADER_BACKGROUND = "#2F4B7C"
COLOR_TABLE_HEADER_TEXT = "#FFFFFF"
COLOR_TABLE_SELECTION = "#CFE0FA"
COLOR_FIELD_ERROR = "#B42318"

BORDER_RADIUS = 6


def build_stylesheet() -> str:
    """Таблица стилей Qt для всего приложения."""
    return f"""
    QWidget {{
        color: {COLOR_TEXT};
        font-size: {FONT_SIZE_BASE}pt;
    }}
    QMainWindow, QDialog {{
        background: {COLOR_BACKGROUND};
    }}
    QFrame#headerBar {{
        background: {COLOR_HEADER_BACKGROUND};
        border-bottom: 2px solid {COLOR_ACCENT};
    }}
    QLabel#headerTitle {{
        font-size: {FONT_SIZE_TITLE}pt;
        font-weight: bold;
        color: {COLOR_ACCENT};
    }}
    QLabel#headerSubtitle, QLabel#hintLabel {{
        font-size: {FONT_SIZE_SUBTITLE}pt;
        color: {COLOR_TEXT_MUTED};
    }}
    QLabel#resultLabel {{
        font-size: {FONT_SIZE_TITLE}pt;
        font-weight: bold;
        color: {COLOR_ACCENT};
    }}
    QPushButton {{
        background: {COLOR_BUTTON_BACKGROUND};
        color: {COLOR_BUTTON_TEXT};
        border: none;
        border-radius: {BORDER_RADIUS}px;
        padding: 7px 16px;
    }}
    QPushButton:hover {{
        background: {COLOR_BUTTON_HOVER};
    }}
    QPushButton:disabled {{
        background: {COLOR_BUTTON_DISABLED};
    }}
    QPushButton[secondary="true"] {{
        background: {COLOR_SECONDARY_BUTTON_BACKGROUND};
        color: {COLOR_SECONDARY_BUTTON_TEXT};
    }}
    QPushButton[secondary="true"]:hover {{
        background: {COLOR_SECONDARY_BUTTON_HOVER};
    }}
    QPushButton[secondary="true"]:disabled {{
        background: {COLOR_TABLE_ALTERNATE_ROW};
        color: {COLOR_BUTTON_DISABLED};
    }}
    QLineEdit, QComboBox, QDateEdit {{
        background: {COLOR_SURFACE};
        border: 1px solid {COLOR_BORDER};
        border-radius: {BORDER_RADIUS}px;
        padding: 5px 8px;
        min-height: 20px;
    }}
    QLineEdit:focus, QComboBox:focus, QDateEdit:focus {{
        border: 1px solid {COLOR_ACCENT};
    }}
    QLineEdit[invalid="true"] {{
        border: 1px solid {COLOR_FIELD_ERROR};
    }}
    QTableWidget {{
        background: {COLOR_SURFACE};
        alternate-background-color: {COLOR_TABLE_ALTERNATE_ROW};
        border: 1px solid {COLOR_BORDER};
        gridline-color: {COLOR_BORDER};
        selection-background-color: {COLOR_TABLE_SELECTION};
        selection-color: {COLOR_TEXT};
    }}
    QHeaderView::section {{
        background: {COLOR_TABLE_HEADER_BACKGROUND};
        color: {COLOR_TABLE_HEADER_TEXT};
        font-size: {FONT_SIZE_TABLE_HEADER}pt;
        font-weight: bold;
        padding: 6px;
        border: none;
        border-right: 1px solid {COLOR_BACKGROUND};
    }}
    QStatusBar {{
        color: {COLOR_TEXT_MUTED};
    }}
    QToolTip {{
        color: {COLOR_TEXT};
        background: {COLOR_SURFACE};
        border: 1px solid {COLOR_BORDER};
    }}
    """


def make_font() -> QFont:
    font = QFont()
    font.setFamilies(list(FONT_FAMILIES))
    font.setPointSize(FONT_SIZE_BASE)
    return font


def load_app_icon() -> QIcon:
    return QIcon(str(ICON_PATH))


def load_logo(height: int = LOGO_HEIGHT) -> QPixmap:
    """Логотип компании, уменьшенный до заданной высоты с сохранением пропорций."""
    pixmap = QPixmap(str(LOGO_PATH))
    if pixmap.isNull():
        return pixmap
    return pixmap.scaledToHeight(height, Qt.TransformationMode.SmoothTransformation)


def apply_style(application: QApplication) -> None:
    """Применить шрифт, значок и таблицу стилей ко всему приложению."""
    application.setFont(make_font())
    application.setWindowIcon(load_app_icon())
    application.setStyleSheet(build_stylesheet())
