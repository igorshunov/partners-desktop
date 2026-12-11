"""Главное окно MainWindow: список карточек партнёров со скидкой, переходы в другие окна."""

import logging

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app import repository
from app.db import DatabaseError, PartnerHasSalesError, PartnerNotFoundError
from app.ui import style
from app.ui.dialogs import confirm_delete, describe_database_error, show_error, show_info
from app.ui.material_calculator_window import MaterialCalculatorWindow
from app.ui.partner_card import PartnerCard
from app.ui.partner_edit_window import PartnerEditWindow
from app.ui.partner_history_window import PartnerHistoryWindow
from app.ui.widgets import HeaderBar

logger = logging.getLogger(__name__)

TITLE = "CRM: Реестр партнеров"
SEARCH_DELAY_MS = 300


class MainWindow(QMainWindow):
    """Реестр партнёров: карточки, поиск, добавление, редактирование, история, калькулятор."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle(TITLE)
        self.setWindowIcon(style.load_app_icon())
        self.resize(1000, 720)
        self.partners: list[dict] = []
        self.marked_card: PartnerCard | None = None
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
        layout.setSpacing(style.SECTION_SPACING)
        self.header = HeaderBar("Список партнеров и скидок")
        layout.addWidget(self.header)

        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(style.PAGE_MARGIN, 0, style.PAGE_MARGIN, 0)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Поиск по названию, ИНН, email, директору, телефону")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumWidth(300)
        self.add_button = QPushButton("Добавить партнера")
        self.add_button.setProperty("primary", True)
        self.edit_button = QPushButton("Изменить")
        self.delete_button = QPushButton("Удалить")
        self.history_button = QPushButton("История продаж")
        self.calculator_button = QPushButton("Калькулятор материалов")
        toolbar.addWidget(self.search_edit, 1)
        for button in (
            self.add_button,
            self.edit_button,
            self.delete_button,
            self.history_button,
            self.calculator_button,
        ):
            toolbar.addWidget(button)
        layout.addLayout(toolbar)

        self.partner_list = QListWidget()
        self.partner_list.setObjectName("partnerList")
        self.partner_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.partner_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.partner_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.partner_list.setSpacing(style.CARD_GAP // 2)
        list_row = QHBoxLayout()
        list_row.setContentsMargins(style.PAGE_MARGIN, 0, style.PAGE_MARGIN, 0)
        list_row.addWidget(self.partner_list)
        layout.addLayout(list_row, 1)
        self.setCentralWidget(central)
        self.statusBar().setContentsMargins(style.PAGE_MARGIN, 0, style.PAGE_MARGIN, 4)

        self.add_button.clicked.connect(self.open_add_window)
        self.edit_button.clicked.connect(self.open_edit_window)
        self.delete_button.clicked.connect(self.delete_selected)
        self.history_button.clicked.connect(self.open_history_window)
        self.calculator_button.clicked.connect(self.open_calculator_window)
        self.partner_list.currentItemChanged.connect(self.mark_current_card)
        self.partner_list.itemSelectionChanged.connect(self.update_buttons)
        # Двойной щелчок и Enter открывают карточку выбранного партнёра: на macOS стандартный
        # сигнал itemActivated по Enter не приходит, поэтому клавиши заданы явно.
        self.partner_list.itemDoubleClicked.connect(lambda _item: self.open_edit_window())
        for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            shortcut = QShortcut(QKeySequence(key), self.partner_list)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(self.open_edit_window)
        self.update_buttons()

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
        self.fill_cards(partners)
        if selected_id is not None:
            self.select_partner(selected_id)
        self.statusBar().showMessage(f"Партнёров в списке: {len(partners)}")

    def fill_cards(self, partners: list[dict]) -> None:
        """Заполнить список карточками партнёров."""
        self.partner_list.clear()
        self.marked_card = None
        for partner in partners:
            card = PartnerCard(partner)
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, partner["partner_id"])
            item.setSizeHint(QSize(0, card.sizeHint().height()))
            self.partner_list.addItem(item)
            self.partner_list.setItemWidget(item, card)
        self.update_buttons()

    def mark_current_card(self, current: QListWidgetItem | None, _previous) -> None:
        """Выделить карточку текущего элемента списка и снять выделение с прежней."""
        if self.marked_card is not None:
            self.marked_card.set_selected(False)
            self.marked_card = None
        if current is not None:
            self.marked_card = self.partner_list.itemWidget(current)
            self.marked_card.set_selected(True)

    def card_widgets(self) -> list[PartnerCard]:
        return [
            self.partner_list.itemWidget(self.partner_list.item(row))
            for row in range(self.partner_list.count())
        ]

    def selected_partner_id(self) -> int | None:
        item = self.partner_list.currentItem()
        if item is None or not item.isSelected():
            return None
        return item.data(Qt.ItemDataRole.UserRole)

    def selected_partner_name(self) -> str:
        item = self.partner_list.currentItem()
        if item is None:
            return ""
        return self.partner_list.itemWidget(item).partner_name

    def select_partner(self, partner_id: int) -> None:
        for row in range(self.partner_list.count()):
            item = self.partner_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == partner_id:
                self.partner_list.setCurrentItem(item)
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
