"""Окно PartnerEditWindow: карточка партнёра в режимах добавления и редактирования."""

import logging

from PySide6.QtCore import Signal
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
from app.db import DatabaseError, DuplicatePartnerError, PartnerNotFoundError
from app.ui import style
from app.ui.dialogs import (
    confirm_discard_changes,
    describe_database_error,
    show_error,
    show_info,
)
from app.ui.widgets import HeaderBar
from app.validation import FIELD_TITLES, ValidationError, validate_partner_form

logger = logging.getLogger(__name__)

TITLE_ADD = "CRM: Карточка партнера [Добавление]"
TITLE_EDIT = "CRM: Карточка партнера [Редактирование]"
TEXT_FIELDS = ("name", "inn", "rating", "address", "director_name", "phone", "email")


class PartnerEditWindow(QDialog):
    """Карточка партнёра. partner_id=None — добавление, иначе редактирование этого партнёра."""

    partner_saved = Signal(int)

    def __init__(self, partner_id: int | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        # Идентификатор приходит из главного окна; None означает режим добавления.
        self.partner_id = partner_id
        self.saved_partner_id: int | None = None
        self.setWindowTitle(TITLE_ADD if partner_id is None else TITLE_EDIT)
        self.setWindowIcon(style.load_app_icon())
        self.setModal(True)
        self.resize(560, 560)
        self.edits: dict[str, QLineEdit] = {}
        self.type_combo = QComboBox()
        self.save_button = QPushButton("Сохранить")
        self.back_button = QPushButton("Назад")
        self.build_layout()
        self.load_reference_lists()
        self.fill_form()
        self.initial_values = self.current_values()

    # --- Построение окна ---------------------------------------------------------------------
    def build_layout(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, style.PAGE_MARGIN)
        layout.setSpacing(style.SECTION_SPACING)
        subtitle = "Новый партнёр" if self.partner_id is None else f"Партнёр № {self.partner_id}"
        layout.addWidget(HeaderBar("Карточка партнера", subtitle))
        form = QFormLayout()
        form.setContentsMargins(style.PAGE_MARGIN, 4, style.PAGE_MARGIN, 0)
        form.setVerticalSpacing(10)
        form.addRow("Наименование *", self.make_edit("name", "Например: Вектор"))
        form.addRow("Тип партнера *", self.type_combo)
        form.addRow(
            "ИНН *",
            self.make_edit(
                "inn",
                "10 цифр (организация) или 12 цифр (ИП)",
                "ИНН: только цифры, 10 для организации или 12 для ИП. Должен быть уникальным.",
            ),
        )
        form.addRow(
            "Рейтинг *",
            self.make_edit(
                "rating", "Целое число от 0", "Рейтинг: целое неотрицательное число, например 5."
            ),
        )
        form.addRow("Адрес", self.make_edit("address", "Город, улица, дом"))
        form.addRow("ФИО директора", self.make_edit("director_name", "Фамилия Имя Отчество"))
        form.addRow(
            "Телефон",
            self.make_edit(
                "phone",
                "+7 999 123 45 67",
                "Телефон компании: от 10 цифр, допустимы пробелы, скобки, дефис и знак +. "
                "Пример: +7 999 123 45 67.",
            ),
        )
        form.addRow(
            "Email *",
            self.make_edit(
                "email",
                "name@company.ru",
                "Email компании в формате имя@домен.зона, без пробелов. Пример: name@company.ru.",
            ),
        )
        layout.addLayout(form)
        hint = QLabel("Поля, отмеченные *, обязательны для заполнения.")
        hint.setObjectName("hintLabel")
        hint.setContentsMargins(style.PAGE_MARGIN, 0, style.PAGE_MARGIN, 0)
        layout.addWidget(hint)
        layout.addStretch(1)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(style.PAGE_MARGIN, 0, style.PAGE_MARGIN, 0)
        buttons.addStretch(1)
        buttons.addWidget(self.back_button)
        buttons.addWidget(self.save_button)
        layout.addLayout(buttons)
        self.save_button.clicked.connect(self.save)
        self.back_button.clicked.connect(self.reject)
        self.save_button.setDefault(True)
        self.save_button.setProperty("primary", True)

    def make_edit(self, key: str, placeholder: str, tooltip: str = "") -> QLineEdit:
        edit = QLineEdit()
        edit.setPlaceholderText(placeholder)
        edit.setToolTip(tooltip or placeholder)
        edit.textChanged.connect(lambda _text, field=edit: self.clear_invalid_mark(field))
        self.edits[key] = edit
        return edit

    def clear_invalid_mark(self, edit: QLineEdit) -> None:
        if edit.property("invalid"):
            edit.setProperty("invalid", False)
            edit.style().unpolish(edit)
            edit.style().polish(edit)

    # --- Загрузка данных ---------------------------------------------------------------------
    def load_reference_lists(self) -> None:
        # Список типов берётся из справочника БД; пустой выбор заставляет явно указать тип.
        self.type_combo.setPlaceholderText("Выберите тип партнера")
        for row in repository.list_partner_types():
            self.type_combo.addItem(row["name"], row["partner_type_id"])
        self.type_combo.setCurrentIndex(-1)
        self.type_ids = {self.type_combo.itemData(i) for i in range(self.type_combo.count())}

    def fill_form(self) -> None:
        if self.partner_id is None:
            self.edits["rating"].setText("0")
            return
        partner = repository.get_partner(self.partner_id)
        if partner is None:
            raise PartnerNotFoundError(
                "Партнёр не найден: возможно, его уже удалили. Обновите список партнёров."
            )
        for key in TEXT_FIELDS:
            value = partner[key]
            self.edits[key].setText("" if value is None else str(value))
        self.type_combo.setCurrentIndex(self.type_combo.findData(partner["partner_type_id"]))

    def current_values(self) -> dict[str, str]:
        values = {key: edit.text() for key, edit in self.edits.items()}
        values["partner_type"] = str(self.type_combo.currentData())
        return values

    def has_unsaved_changes(self) -> bool:
        return self.current_values() != self.initial_values

    # --- Действия ----------------------------------------------------------------------------
    def save(self) -> None:
        """Проверить данные и записать в БД; при успехе показать сообщение и закрыть окно."""
        try:
            data = validate_partner_form(
                self.current_values(), self.type_ids, self.type_combo.currentData()
            )
        except ValidationError as error:
            logger.warning(
                "Карточка партнёра не сохранена, поле «%s»: %s", error.field, error.message
            )
            self.mark_invalid(error.field)
            steps = (
                f"\n\nЧто сделать:\n1. Исправьте поле «{FIELD_TITLES[error.field]}».\n"
                "2. Нажмите «Сохранить» ещё раз."
            )
            show_error(self, error.message + steps, "Ошибка ввода данных")
            return
        try:
            if self.partner_id is None:
                saved_id = repository.create_partner(data)
            else:
                repository.update_partner(self.partner_id, data)
                saved_id = self.partner_id
        except DuplicatePartnerError as error:
            self.mark_invalid(error.field)
            show_error(self, f"{error}", "Ошибка: партнёр уже существует")
            return
        except DatabaseError as error:
            show_error(self, describe_database_error(error), "Ошибка базы данных")
            return
        outcome = "добавлен в базу данных" if self.partner_id is None else "обновлён в базе данных"
        show_info(self, f"Партнёр «{data.name}» {outcome}.", "Партнёр сохранён")
        self.saved_partner_id = saved_id
        self.partner_saved.emit(saved_id)
        self.accept()

    def reject(self) -> None:
        """«Назад», Esc и закрытие окна: при несохранённых изменениях сначала предупреждаем."""
        if self.has_unsaved_changes() and not confirm_discard_changes(self):
            return
        super().reject()

    def mark_invalid(self, field: str) -> None:
        edit = self.edits.get(field)
        if edit is None:
            self.type_combo.setFocus()
            return
        edit.setProperty("invalid", True)
        edit.style().unpolish(edit)
        edit.style().polish(edit)
        edit.setFocus()
