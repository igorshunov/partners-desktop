"""Диалоговые окна сообщений: ошибка, предупреждение, информация и подтверждения.

Каждое окно имеет заголовок и стандартную пиктограмму (крестик, восклицательный знак, «i»).
Все окна показываются через exec(); тесты подменяют QMessageBox.exec, чтобы не блокироваться.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox, QWidget

from app.db import DatabaseError, DatabaseUnavailableError

Button = QMessageBox.StandardButton


def build_box(
    icon: QMessageBox.Icon,
    title: str,
    text: str,
    buttons: Button,
    parent: QWidget | None,
) -> QMessageBox:
    box = QMessageBox(icon, title, text, buttons, parent)
    # macOS не показывает заголовок QMessageBox, поэтому заголовок дублируется в свойстве:
    # его читают автоматические проверки и сценарий со снимками экрана.
    box.setProperty("dialogTitle", title)
    box.setTextFormat(Qt.TextFormat.PlainText)
    return box


def show_error(parent: QWidget | None, text: str, title: str = "Ошибка") -> None:
    """Окно с крестиком: данные не прошли проверку или СУБД недоступна."""
    build_box(QMessageBox.Icon.Critical, title, text, Button.Ok, parent).exec()


def show_warning(parent: QWidget | None, text: str, title: str = "Предупреждение") -> None:
    """Окно с восклицательным знаком."""
    build_box(QMessageBox.Icon.Warning, title, text, Button.Ok, parent).exec()


def show_info(parent: QWidget | None, text: str, title: str = "Информация") -> None:
    """Окно с информационным значком: операция выполнена."""
    build_box(QMessageBox.Icon.Information, title, text, Button.Ok, parent).exec()


def confirm_discard_changes(parent: QWidget | None) -> bool:
    """Предупреждение при «Назад» с несохранёнными изменениями; True — выйти без сохранения."""
    box = build_box(
        QMessageBox.Icon.Warning,
        "Несохранённые изменения",
        "Данные карточки изменены, но не сохранены.\n\n"
        "Если вернуться назад сейчас, внесённые изменения будут потеряны безвозвратно: "
        "восстановить их будет невозможно.\n\n"
        "Чтобы сохранить данные, нажмите «Остаться» и затем «Сохранить».",
        Button.Yes | Button.No,
        parent,
    )
    box.button(Button.Yes).setText("Выйти без сохранения")
    box.button(Button.No).setText("Остаться")
    box.setDefaultButton(Button.No)
    return Button(box.exec()) == Button.Yes


def confirm_delete(parent: QWidget | None, partner_name: str) -> bool:
    """Подтверждение удаления партнёра; True — удалить."""
    box = build_box(
        QMessageBox.Icon.Warning,
        "Удаление партнёра",
        f"Удалить партнёра «{partner_name}»?\n\nОперация необратима: карточка будет удалена "
        "из базы данных.",
        Button.Yes | Button.No,
        parent,
    )
    box.button(Button.Yes).setText("Удалить")
    box.button(Button.No).setText("Отмена")
    box.setDefaultButton(Button.No)
    return Button(box.exec()) == Button.Yes


def describe_database_error(error: DatabaseError) -> str:
    """Текст ошибки СУБД с пошаговой инструкцией, что делать пользователю."""
    if isinstance(error, DatabaseUnavailableError):
        return (
            "Не удалось обратиться к базе данных.\n\n"
            "Что сделать:\n"
            "1. Проверьте, что сервер PostgreSQL запущен.\n"
            "2. Проверьте строку подключения в переменной окружения PARTNERS_DSN.\n"
            "3. Повторите операцию.\n\n"
            "Если ошибка повторяется, обратитесь к администратору: подробности записаны в app.log."
        )
    return f"{error}\n\nЧто сделать:\n1. Проверьте введённые данные.\n2. Повторите операцию.\n"
