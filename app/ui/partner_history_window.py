"""Окно PartnerHistoryWindow: история реализации продукции одному партнёру."""

import logging
from decimal import Decimal

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDateEdit,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import repository
from app.db import DatabaseError, PartnerNotFoundError
from app.ui import style
from app.ui.dialogs import describe_database_error, show_error
from app.ui.formatting import format_date, format_discount, format_money, format_quantity
from app.ui.widgets import HeaderBar

logger = logging.getLogger(__name__)

TITLE_PREFIX = "CRM: История реализации продукции"
COLUMNS = (
    "Наименование продукции",
    "Количество (шт.)",
    "Дата продажи",
    "Цена, руб.",
    "Сумма, руб.",
)
NUMERIC_COLUMNS = (1, 3, 4)


class PartnerHistoryWindow(QDialog):
    """История отгрузок партнёра: продукция, количество, дата, цена и сумма."""

    def __init__(self, partner_id: int, parent: QWidget | None = None):
        super().__init__(parent)
        # partner_id передаётся из главного окна по выбранной строке списка.
        self.partner_id = partner_id
        partner = repository.get_partner_with_discount(partner_id)
        if partner is None:
            raise PartnerNotFoundError(
                "Партнёр не найден: возможно, его уже удалили. Обновите список партнёров."
            )
        self.partner = partner
        self.setWindowTitle(f"{TITLE_PREFIX} — {partner['name']}")
        self.setWindowIcon(style.load_app_icon())
        self.resize(900, 560)
        self.build_layout()
        self.reload()

    def build_layout(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, style.PAGE_MARGIN)
        layout.setSpacing(style.SECTION_SPACING)
        partner = self.partner
        self.header = HeaderBar(
            "История реализации продукции",
            f"{partner['partner_type']} {partner['name']} · продано "
            f"{format_quantity(partner['total_quantity'])} шт. · "
            f"скидка {format_discount(partner['discount_percent'])}",
        )
        self.header.subtitle_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.header)

        filters = QHBoxLayout()
        filters.setContentsMargins(style.PAGE_MARGIN, 0, style.PAGE_MARGIN, 0)
        self.period_check = QCheckBox("Показать за период")
        self.date_from = QDateEdit(QDate.currentDate().addYears(-1))
        self.date_to = QDateEdit(QDate.currentDate())
        for edit in (self.date_from, self.date_to):
            edit.setCalendarPopup(True)
            edit.setDisplayFormat("dd.MM.yyyy")
            edit.setEnabled(False)
        self.apply_button = QPushButton("Показать")
        filters.addWidget(self.period_check)
        filters.addWidget(QLabel("с"))
        filters.addWidget(self.date_from)
        filters.addWidget(QLabel("по"))
        filters.addWidget(self.date_to)
        filters.addWidget(self.apply_button)
        filters.addStretch(1)
        layout.addLayout(filters)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, len(COLUMNS)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        table_row = QHBoxLayout()
        table_row.setContentsMargins(style.PAGE_MARGIN, 0, style.PAGE_MARGIN, 0)
        table_row.addWidget(self.table)
        layout.addLayout(table_row, 1)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(style.PAGE_MARGIN, 0, style.PAGE_MARGIN, 0)
        self.summary_label = QLabel()
        self.summary_label.setObjectName("hintLabel")
        self.back_button = QPushButton("Назад")
        bottom.addWidget(self.summary_label, 1)
        bottom.addWidget(self.back_button)
        layout.addLayout(bottom)

        self.period_check.toggled.connect(self.date_from.setEnabled)
        self.period_check.toggled.connect(self.date_to.setEnabled)
        self.period_check.toggled.connect(lambda _checked: self.reload())
        self.apply_button.clicked.connect(self.reload)
        self.back_button.clicked.connect(self.reject)

    def selected_period(self):
        if not self.period_check.isChecked():
            return None, None
        return self.date_from.date().toPython(), self.date_to.date().toPython()

    def reload(self) -> None:
        """Прочитать историю из БД (с учётом периода) и заполнить таблицу."""
        date_from, date_to = self.selected_period()
        try:
            rows = repository.list_partner_history(self.partner_id, date_from, date_to)
        except DatabaseError as error:
            show_error(self, describe_database_error(error), "Ошибка базы данных")
            return
        self.table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            values = (
                row["product_name"],
                format_quantity(row["quantity"]),
                format_date(row["sale_date"]),
                format_money(row["price"]),
                format_money(row["sale_sum"]),
            )
            for column, text in enumerate(values):
                item = QTableWidgetItem(text)
                if column in NUMERIC_COLUMNS:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                self.table.setItem(index, column, item)
        self.show_summary(rows)

    def show_summary(self, rows: list[dict]) -> None:
        if not rows:
            self.summary_label.setText("За выбранный период продаж нет.")
            return
        total_quantity = sum(row["quantity"] for row in rows)
        total_sum = sum((row["sale_sum"] for row in rows), Decimal(0))
        self.summary_label.setText(
            f"Записей: {len(rows)} · всего {format_quantity(total_quantity)} шт. "
            f"на сумму {format_money(total_sum)} руб."
        )
