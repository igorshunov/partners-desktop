"""Карточка партнёра в списке главного окна — вид задан снимком «Screenshot_2.png».

Первая строка «Тип | Наименование» и скидка справа — крупным шрифтом; ниже мелким шрифтом
директор, телефон и «Рейтинг: N». Чего нет в данных (директор, телефон), в карточке названо
прямо — «Директор не указан», «Телефон не указан» — и ничего не выдумывается.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from app.ui import style
from app.ui.formatting import format_discount

NO_DIRECTOR_TEXT = "Директор не указан"
NO_PHONE_TEXT = "Телефон не указан"


class PartnerCard(QFrame):
    """Одна карточка списка: рамка, четыре строки текста и скидка у правого края."""

    def __init__(self, partner: dict, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("partnerCard")
        self.partner_id = partner["partner_id"]
        self.partner_name = partner["name"]
        self.title_label = self.make_label(
            f"{partner['partner_type']} | {partner['name']}", "cardTitle"
        )
        self.director_label = self.make_line(partner["director_name"], NO_DIRECTOR_TEXT)
        self.phone_label = self.make_line(partner["phone"], NO_PHONE_TEXT)
        self.rating_label = self.make_label(f"Рейтинг: {partner['rating']}", "cardLine")
        self.discount_label = self.make_label(
            format_discount(partner["discount_percent"]), "cardDiscount"
        )
        self.discount_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        left, top, right, bottom = style.CARD_PADDING
        layout = QHBoxLayout(self)
        layout.setContentsMargins(left, top, right, bottom)
        texts = QVBoxLayout()
        texts.setSpacing(style.CARD_LINE_SPACING)
        for label in (self.title_label, self.director_label, self.phone_label, self.rating_label):
            texts.addWidget(label)
        layout.addLayout(texts, 1)
        layout.addWidget(self.discount_label, 0, Qt.AlignmentFlag.AlignTop)

    @staticmethod
    def make_label(text: str, name: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName(name)
        label.setTextFormat(Qt.TextFormat.PlainText)
        # Длинный текст обрезается по ширине карточки, а не растягивает список.
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        return label

    def make_line(self, value: str | None, empty_text: str) -> QLabel:
        label = self.make_label(value or empty_text, "cardLine")
        label.setProperty("muted", not value)
        return label

    def set_selected(self, selected: bool) -> None:
        """Выделение карточки: чёрная рамка и светлая заливка (см. style.py)."""
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)
