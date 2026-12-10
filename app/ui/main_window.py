"""Главное окно MainWindow: список партнёров с контактами и скидкой, переходы в другие окна."""

import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import repository
from app.db import DatabaseError, PartnerHasSalesError, PartnerNotFoundError
from app.ui import style
from app.ui.dialogs import confirm_delete, describe_database_error, show_error, show_info
from app.ui.formatting import format_discount, format_quantity
from app.ui.material_calculator_window import MaterialCalculatorWindow
from app.ui.partner_edit_window import PartnerEditWindow
from app.ui.partner_history_window import PartnerHistoryWindow
from app.ui.widgets import HeaderBar

logger = logging.getLogger(__name__)

TITLE = "CRM: Реестр партнеров"
SEARCH_DELAY_MS = 300
COLUMNS = (
    "Тип",
    "Наименование",
    "ФИО директора",
    "Телефон",
    "Email",
    "Адрес",
    "Рейтинг",
    "Продано, шт.",
    "Скидка",
)
CENTERED_COLUMNS = (0, 6, 8)
RIGHT_ALIGNED_COLUMNS = (7,)


class MainWindow(QMainWindow):
    """Реестр партнёров: список, поиск, добавление, редактирование, история, калькулятор."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle(TITLE)
        self.setWindowIcon(style.load_app_icon())
        self.resize(1280, 680)
        self.partners: list[dict] = []
        # Окна верхнего уровня хранятся в атрибутах, иначе Python удалит их сразу после open().
        self.edit_window: PartnerEditWindow | None = None
        self.history_window: PartnerHistoryWindow | None = None
        self.calculator_window: MaterialCalculatorWindow | None = None
        self.build_layout()
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(SEARCH_DELAY_MS)
        self.search_timer.timeout.connect(self.reload)
        self.search_edit.textChanged.connect(lambda _text: self.search_timer.start())
        self.reload()

    # --- Построение окна ---------------------------------------------------------------------
    def build_layout(self) -> None:
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.header = HeaderBar("Список партнеров и скидок")
        layout.addWidget(self.header)

        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(16, 0, 16, 0)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Поиск по названию, ИНН, email, директору, телефону")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumWidth(340)
        self.add_button = QPushButton("Добавить партнера")
        self.edit_button = self.make_secondary_button("Изменить")
        self.delete_button = self.make_secondary_button("Удалить")
        self.history_button = self.make_secondary_button("История продаж")
        self.calculator_button = self.make_secondary_button("Калькулятор материалов")
        toolbar.addWidget(self.search_edit)
        toolbar.addStretch(1)
        for button in (
            self.add_button,
            self.edit_button,
            self.delete_button,
            self.history_button,
            self.calculator_button,
        ):
            toolbar.addWidget(button)
        layout.addLayout(toolbar)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        table_row = QHBoxLayout()
        table_row.setContentsMargins(16, 0, 16, 0)
        table_row.addWidget(self.table)
        layout.addLayout(table_row, 1)
        self.setCentralWidget(central)
        self.statusBar().setContentsMargins(12, 0, 12, 4)

        self.add_button.clicked.connect(self.open_add_window)
        self.edit_button.clicked.connect(self.open_edit_window)
        self.delete_button.clicked.connect(self.delete_selected)
        self.history_button.clicked.connect(self.open_history_window)
        self.calculator_button.clicked.connect(self.open_calculator_window)
        self.table.itemSelectionChanged.connect(self.update_buttons)
        self.table.cellDoubleClicked.connect(lambda _row, _column: self.open_edit_window())
        self.update_buttons()

    def make_secondary_button(self, text: str) -> QPushButton:
        button = QPushButton(text)
        button.setProperty("secondary", True)
        return button

    # --- Данные ------------------------------------------------------------------------------
    def reload(self, select_partner_id: int | None = None) -> None:
        """Перечитать список из БД (с текущим поиском) и сохранить выделение."""
        selected_id = select_partner_id or self.selected_partner_id()
        try:
            partners = repository.list_partners(self.search_edit.text())
        except DatabaseError as error:
            logger.error("Список партнёров не загружен: %s", error)
            self.statusBar().showMessage("Нет связи с базой данных")
            show_error(self, describe_database_error(error), "Ошибка базы данных")
            return
        self.partners = partners
        self.fill_table(partners)
        if selected_id is not None:
            self.select_partner(selected_id)
        self.statusBar().showMessage(f"Партнёров в списке: {len(partners)}")

    def fill_table(self, partners: list[dict]) -> None:
        self.table.setRowCount(len(partners))
        for index, partner in enumerate(partners):
            values = (
                partner["partner_type"],
                partner["name"],
                partner["director_name"] or "",
                partner["phone"] or "",
                partner["email"],
                partner["address"] or "",
                str(partner["rating"]),
                format_quantity(partner["total_quantity"]),
                format_discount(partner["discount_percent"]),
            )
            for column, text in enumerate(values):
                item = QTableWidgetItem(text)
                if column in CENTERED_COLUMNS:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                elif column in RIGHT_ALIGNED_COLUMNS:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, partner["partner_id"])
                self.table.setItem(index, column, item)
        self.update_buttons()

    def selected_partner_id(self) -> int | None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        return self.table.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole)

    def selected_partner_name(self) -> str:
        rows = self.table.selectionModel().selectedRows()
        return self.table.item(rows[0].row(), 1).text() if rows else ""

    def select_partner(self, partner_id: int) -> None:
        for row in range(self.table.rowCount()):
            if self.table.item(row, 0).data(Qt.ItemDataRole.UserRole) == partner_id:
                self.table.selectRow(row)
                return

    def update_buttons(self) -> None:
        has_selection = self.selected_partner_id() is not None
        for button in (self.edit_button, self.delete_button, self.history_button):
            button.setEnabled(has_selection)

    # --- Переходы в другие окна --------------------------------------------------------------
    def reload_if_stale(self, error: DatabaseError) -> None:
        """Партнёр исчез из базы — список на экране устарел, перечитываем его."""
        if isinstance(error, PartnerNotFoundError):
            self.reload()

    def open_add_window(self) -> None:
        """Пустая карточка; после сохранения список обновится сам (сигнал partner_saved)."""
        self.show_edit_window(None)

    def open_edit_window(self) -> None:
        partner_id = self.selected_partner_id()
        if partner_id is not None:
            self.show_edit_window(partner_id)

    def show_edit_window(self, partner_id: int | None) -> None:
        try:
            window = PartnerEditWindow(partner_id, self)
        except DatabaseError as error:
            logger.error("Карточка партнёра не открыта (id=%s): %s", partner_id, error)
            show_error(self, describe_database_error(error), "Ошибка базы данных")
            self.reload_if_stale(error)
            return
        window.partner_saved.connect(lambda saved_id: self.reload(select_partner_id=saved_id))
        self.edit_window = window
        window.open()

    def open_history_window(self) -> None:
        partner_id = self.selected_partner_id()
        if partner_id is None:
            return
        try:
            window = PartnerHistoryWindow(partner_id, self)
        except DatabaseError as error:
            logger.error("История партнёра не открыта (id=%s): %s", partner_id, error)
            show_error(self, describe_database_error(error), "Ошибка базы данных")
            self.reload_if_stale(error)
            return
        self.history_window = window
        window.open()

    def open_calculator_window(self) -> None:
        self.calculator_window = MaterialCalculatorWindow(self)
        self.calculator_window.open()

    def delete_selected(self) -> None:
        """Удаление партнёра: ссылочная целостность не даёт удалить партнёра с историей продаж."""
        partner_id = self.selected_partner_id()
        if partner_id is None:
            return
        name = self.selected_partner_name()
        if not confirm_delete(self, name):
            return
        try:
            repository.delete_partner(partner_id)
        except PartnerHasSalesError as error:
            show_error(self, f"{error}", "Удаление невозможно")
            return
        except DatabaseError as error:
            show_error(self, describe_database_error(error), "Ошибка базы данных")
            self.reload()
            return
        show_info(self, f"Партнёр «{name}» удалён.", "Партнёр удалён")
        self.reload()
