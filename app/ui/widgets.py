"""Общие элементы окон: шапка с логотипом и заголовком."""

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.ui import style


class HeaderBar(QFrame):
    """Шапка окна: логотип компании, текстовый заголовок и необязательная подпись."""

    def __init__(self, title: str, subtitle: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("headerBar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(16)
        self.logo_label = QLabel()
        self.logo_label.setPixmap(style.load_logo())
        layout.addWidget(self.logo_label)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("headerTitle")
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("headerSubtitle")
        self.subtitle_label.setVisible(bool(subtitle))
        texts.addWidget(self.title_label)
        texts.addWidget(self.subtitle_label)
        layout.addLayout(texts, 1)

    def set_subtitle(self, text: str) -> None:
        self.subtitle_label.setText(text)
        self.subtitle_label.setVisible(bool(text))
