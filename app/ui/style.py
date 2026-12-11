"""Единственное место, где заданы шрифты, цвета, отступы и пути к ресурсам оформления.

Оформление следует руководству по стилю курса — снимку «Screenshot_2.png»: белый фон,
чёрный текст, тонкие серые рамки без заливки и скруглений; в карточке партнёра первая строка
«Тип | Наименование» и скидка крупнее, остальные строки мельче. Значения ниже измерены по
этому снимку (цвет рамки, размеры шрифта в пикселях, отступы карточки и расстояние между ними).
Чтобы изменить внешний вид, достаточно поправить константы и заменить файлы в app/resources.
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

# --- Шрифты: размеры в пикселях, чтобы вид не зависел от платформы ----------------------------
FONT_FAMILIES = ("Segoe UI", "Helvetica Neue", "Arial")
FONT_PX_BASE = 13
FONT_PX_LARGE = 17
FONT_PX_HEADER = 20

# --- Цвета ---------------------------------------------------------------------------------
COLOR_BACKGROUND = "#FFFFFF"
COLOR_TEXT = "#000000"
COLOR_TEXT_MUTED = "#6E6E6E"
COLOR_BORDER = "#8F8F8F"
COLOR_BORDER_LIGHT = "#C7C7C7"
COLOR_BORDER_STRONG = "#000000"
COLOR_BUTTON_BACKGROUND = "#FFFFFF"
COLOR_BUTTON_TEXT = "#000000"
COLOR_BUTTON_HOVER = "#F0F0F0"
COLOR_BUTTON_PRESSED = "#E3E3E3"
COLOR_BUTTON_DISABLED_TEXT = "#9E9E9E"
COLOR_CARD_BACKGROUND = "#FFFFFF"
COLOR_CARD_SELECTED = "#F0F0F0"
COLOR_TABLE_HEADER = "#F0F0F0"
COLOR_TABLE_ALTERNATE_ROW = "#F7F7F7"
COLOR_TABLE_SELECTION = "#E3E3E3"
COLOR_FIELD_ERROR = "#B42318"

# --- Размеры и отступы (пиксели) --------------------------------------------------------------
PAGE_MARGIN = 20
SECTION_SPACING = 12
HEADER_PADDING = (20, 10, 20, 10)
CARD_BORDER_WIDTH = 1
# Отступы текста внутри карточки: слева, сверху, справа (место под скидку), снизу.
CARD_PADDING = (24, 12, 70, 12)
CARD_LINE_SPACING = 2
CARD_GAP = 15
FIELD_PADDING = "5px 8px"
BUTTON_PADDING = "6px 16px"


def build_stylesheet() -> str:
    """Таблица стилей Qt для всего приложения."""
    return f"""
    QWidget {{
        color: {COLOR_TEXT};
        font-size: {FONT_PX_BASE}px;
    }}
    QMainWindow, QDialog {{
        background: {COLOR_BACKGROUND};
    }}
    QFrame#headerBar {{
        background: {COLOR_BACKGROUND};
        border: none;
        border-bottom: 1px solid {COLOR_BORDER};
    }}
    QLabel#headerTitle {{
        font-size: {FONT_PX_HEADER}px;
        font-weight: bold;
    }}
    QLabel#headerSubtitle, QLabel#hintLabel {{
        color: {COLOR_TEXT_MUTED};
    }}
    QLabel#resultLabel {{
        font-size: {FONT_PX_LARGE}px;
        font-weight: bold;
    }}
    QListWidget#partnerList {{
        background: {COLOR_BACKGROUND};
        border: none;
        outline: none;
    }}
    QListWidget#partnerList::item, QListWidget#partnerList::item:selected {{
        background: transparent;
        border: none;
    }}
    QFrame#partnerCard {{
        background: {COLOR_CARD_BACKGROUND};
        border: {CARD_BORDER_WIDTH}px solid {COLOR_BORDER};
    }}
    QFrame#partnerCard[selected="true"] {{
        background: {COLOR_CARD_SELECTED};
        border: {CARD_BORDER_WIDTH}px solid {COLOR_BORDER_STRONG};
    }}
    QFrame#partnerCard QLabel {{
        background: transparent;
    }}
    QLabel#cardTitle, QLabel#cardDiscount {{
        font-size: {FONT_PX_LARGE}px;
    }}
    QLabel#cardLine[muted="true"] {{
        color: {COLOR_TEXT_MUTED};
    }}
    QPushButton {{
        background: {COLOR_BUTTON_BACKGROUND};
        color: {COLOR_BUTTON_TEXT};
        border: 1px solid {COLOR_BORDER};
        border-radius: 0;
        padding: {BUTTON_PADDING};
    }}
    QPushButton:hover {{
        background: {COLOR_BUTTON_HOVER};
    }}
    QPushButton:pressed {{
        background: {COLOR_BUTTON_PRESSED};
    }}
    QPushButton[primary="true"] {{
        border: 1px solid {COLOR_BORDER_STRONG};
        font-weight: bold;
    }}
    QPushButton:disabled {{
        color: {COLOR_BUTTON_DISABLED_TEXT};
        border: 1px solid {COLOR_BORDER_LIGHT};
        background: {COLOR_BUTTON_BACKGROUND};
    }}
    QLineEdit, QComboBox, QDateEdit {{
        background: {COLOR_BACKGROUND};
        border: 1px solid {COLOR_BORDER};
        border-radius: 0;
        padding: {FIELD_PADDING};
        min-height: 20px;
    }}
    QLineEdit:focus, QComboBox:focus, QDateEdit:focus {{
        border: 1px solid {COLOR_BORDER_STRONG};
    }}
    QLineEdit[invalid="true"] {{
        border: 1px solid {COLOR_FIELD_ERROR};
    }}
    QTableWidget {{
        background: {COLOR_BACKGROUND};
        alternate-background-color: {COLOR_TABLE_ALTERNATE_ROW};
        border: 1px solid {COLOR_BORDER};
        gridline-color: {COLOR_BORDER_LIGHT};
        selection-background-color: {COLOR_TABLE_SELECTION};
        selection-color: {COLOR_TEXT};
    }}
    QHeaderView::section {{
        background: {COLOR_TABLE_HEADER};
        color: {COLOR_TEXT};
        font-weight: bold;
        padding: 6px;
        border: none;
        border-right: 1px solid {COLOR_BORDER_LIGHT};
        border-bottom: 1px solid {COLOR_BORDER};
    }}
    QStatusBar {{
        color: {COLOR_TEXT_MUTED};
    }}
    QToolTip {{
        color: {COLOR_TEXT};
        background: {COLOR_BACKGROUND};
        border: 1px solid {COLOR_BORDER};
    }}
    """


def make_font() -> QFont:
    font = QFont()
    font.setFamilies(list(FONT_FAMILIES))
    font.setPixelSize(FONT_PX_BASE)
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
