"""Окно калькулятора расхода материалов: вводит параметры и показывает результат расчёта."""

import logging

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app import repository
from app.db import DatabaseError
from app.materials import calculate_material_consumption, explain_material_error
from app.ui import style
from app.ui.dialogs import describe_database_error, show_error
from app.ui.formatting import format_decimal, format_quantity
from app.ui.widgets import HeaderBar

logger = logging.getLogger(__name__)

TITLE = "CRM: Калькулятор расхода материалов"
EMPTY_RESULT = "—"


def parse_whole_number(text: str) -> int | None:
    """Целое число из поля ввода; нечисловой текст даёт None (расчёт вернёт -1)."""
    try:
        return int(text.strip())
    except ValueError:
        return None


def parse_decimal_number(text: str) -> float | None:
    """Вещественное число; десятичная запятая допустима. Нечисловой текст даёт None."""
    try:
        return float(text.strip().replace(",", "."))
    except ValueError:
        return None


class MaterialCalculatorWindow(QDialog):
    """Расчёт расхода материала на партию продукции с учётом брака."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(TITLE)
        self.setWindowIcon(style.load_app_icon())
        self.resize(560, 520)
        self.product_combo = QComboBox()
        self.material_combo = QComboBox()
        self.quantity_edit = self.make_edit("Целое число больше 0, например 100")
        self.param_1_edit = self.make_edit("Положительное число, например 2,5")
        self.param_2_edit = self.make_edit("Положительное число, например 1,2")
        self.result_label = QLabel(EMPTY_RESULT)
        self.result_label.setObjectName("resultLabel")
        self.calculate_button = QPushButton("Рассчитать")
        self.back_button = QPushButton("Назад")
        self.build_layout()
        self.load_reference_lists()

    def make_edit(self, placeholder: str) -> QLineEdit:
        edit = QLineEdit()
        edit.setPlaceholderText(placeholder)
        edit.setToolTip(placeholder)
        return edit

    def build_layout(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, style.PAGE_MARGIN)
        layout.setSpacing(style.SECTION_SPACING)
        layout.addWidget(
            HeaderBar("Калькулятор расхода материалов", "Расчёт сырья на партию с учётом брака")
        )
        form = QFormLayout()
        form.setContentsMargins(style.PAGE_MARGIN, 4, style.PAGE_MARGIN, 0)
        form.setVerticalSpacing(10)
        form.addRow("Тип продукции", self.product_combo)
        form.addRow("Тип материала", self.material_combo)
        form.addRow("Количество продукции, шт.", self.quantity_edit)
        form.addRow("Параметр 1", self.param_1_edit)
        form.addRow("Параметр 2", self.param_2_edit)
        layout.addLayout(form)
        formula = QLabel(
            "Расход = округление вверх (количество × параметр 1 × параметр 2 × "
            "коэффициент типа продукции × (1 + процент брака / 100))"
        )
        formula.setObjectName("hintLabel")
        formula.setWordWrap(True)
        formula.setContentsMargins(style.PAGE_MARGIN, 0, style.PAGE_MARGIN, 0)
        layout.addWidget(formula)
        result_row = QHBoxLayout()
        result_row.setContentsMargins(style.PAGE_MARGIN, 0, style.PAGE_MARGIN, 0)
        result_row.addWidget(QLabel("Необходимо материала:"))
        result_row.addWidget(self.result_label, 1)
        layout.addLayout(result_row)
        layout.addStretch(1)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(style.PAGE_MARGIN, 0, style.PAGE_MARGIN, 0)
        buttons.addStretch(1)
        buttons.addWidget(self.back_button)
        buttons.addWidget(self.calculate_button)
        layout.addLayout(buttons)
        self.calculate_button.clicked.connect(self.calculate)
        self.back_button.clicked.connect(self.reject)
        self.calculate_button.setDefault(True)
        self.calculate_button.setProperty("primary", True)

    def load_reference_lists(self) -> None:
        try:
            product_types = repository.list_product_types()
            material_types = repository.list_material_types()
        except DatabaseError as error:
            show_error(self, describe_database_error(error), "Ошибка базы данных")
            return
        for row in product_types:
            label = f"{row['name']} (коэффициент {format_decimal(row['coefficient'])})"
            self.product_combo.addItem(label, row["product_type_id"])
        for row in material_types:
            label = f"{row['name']} (брак {format_decimal(row['defect_percent'])} %)"
            self.material_combo.addItem(label, row["material_type_id"])

    def calculate(self) -> None:
        """Вызвать расчёт; -1 превращается в понятное сообщение, окно не падает."""
        arguments = (
            self.product_combo.currentData(),
            self.material_combo.currentData(),
            parse_whole_number(self.quantity_edit.text()),
            parse_decimal_number(self.param_1_edit.text()),
            parse_decimal_number(self.param_2_edit.text()),
        )
        reason = ""
        try:
            result = calculate_material_consumption(*arguments)
            if result == -1:
                reason = explain_material_error(*arguments)
        except DatabaseError as error:
            self.result_label.setText(EMPTY_RESULT)
            show_error(self, describe_database_error(error), "Ошибка базы данных")
            return
        if result == -1:
            self.result_label.setText(EMPTY_RESULT)
            show_error(
                self,
                f"Расчёт невозможен: {reason or 'проверьте введённые значения'}\n\n"
                "Что сделать:\n"
                "1. Выберите тип продукции и тип материала из списков.\n"
                "2. Введите количество — целое число больше нуля.\n"
                "3. Введите положительные числа в поля «Параметр 1» и «Параметр 2».\n"
                "4. Нажмите «Рассчитать» ещё раз.",
                "Ошибка расчёта",
            )
            return
        self.result_label.setText(format_quantity(result))
