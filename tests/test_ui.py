"""Окна приложения в режиме offscreen: данные, навигация, проверка ввода, сообщения."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from app import repository
from app.db import connect
from app.ui.main_window import TITLE as MAIN_TITLE
from app.ui.main_window import MainWindow
from app.ui.material_calculator_window import MaterialCalculatorWindow
from app.ui.partner_card import NO_DIRECTOR_TEXT, NO_PHONE_TEXT
from app.ui.partner_edit_window import TITLE_ADD, TITLE_EDIT, PartnerEditWindow
from app.ui.partner_history_window import PartnerHistoryWindow


@pytest.fixture
def main_window(qapp, real_db, messages):
    window = MainWindow()
    window.show()
    yield window
    window.close()


@pytest.fixture
def boundary_window(qapp, boundary_db, messages):
    window = MainWindow()
    window.show()
    yield window
    window.close()


@pytest.fixture
def import_window(qapp, import_db, messages):
    window = MainWindow()
    window.show()
    yield window
    window.close()


def card_of(window, partner_id):
    return next(card for card in window.card_widgets() if card.partner_id == partner_id)


def names(window):
    return [card.partner_name for card in window.card_widgets()]


def count(window):
    return window.partner_list.count()


def select(window, partner_id):
    window.select_partner(partner_id)
    assert window.selected_partner_id() == partner_id


def fill_card(card, **values):
    for key, value in values.items():
        card.edits[key].setText(value)


def valid_card_values(**overrides):
    values = {
        "name": "Новая компания",
        "inn": "7700000001",
        "rating": "4",
        "address": "г. Тверь, ул. Лесная, д. 1",
        "director_name": "Иванов Иван Иванович",
        "phone": "+7 (999) 123-45-67",
        "email": "new@example.com",
    }
    values.update(overrides)
    return values


def partners_count():
    with connect() as connection:
        return connection.execute("SELECT COUNT(*) AS n FROM partners").fetchone()["n"]


# --- Главное окно ---------------------------------------------------------------------------


def test_main_window_shows_cards_with_type_name_and_discount(main_window):
    assert main_window.windowTitle() == MAIN_TITLE == "CRM: Реестр партнеров"
    assert count(main_window) == 5
    assert not main_window.windowIcon().isNull()
    assert main_window.header.logo_label.pixmap() is not None
    assert main_window.header.title_label.text() == "Список партнеров и скидок"
    first = main_window.card_widgets()[0]
    assert first.title_label.text() == "ООО | Альфа"
    assert first.discount_label.text() == "0%"
    assert first.rating_label.text() == "Рейтинг: 0"


def test_missing_director_and_phone_are_named_and_not_invented(main_window):
    card = card_of(main_window, 1)
    assert card.title_label.text() == "ООО | Вектор"
    assert card.director_label.text() == NO_DIRECTOR_TEXT == "Директор не указан"
    assert card.phone_label.text() == NO_PHONE_TEXT == "Телефон не указан"
    assert card.director_label.property("muted") is True
    assert card.phone_label.property("muted") is True


def test_card_lines_show_director_phone_and_rating_when_the_data_has_them(import_window):
    card = card_of(import_window, 1)
    assert card.title_label.text() == "ООО | Логистик-Экспресс"
    assert card.phone_label.text() == "+7 999 111 22 33"
    assert card.phone_label.property("muted") is False
    assert card.rating_label.text() == "Рейтинг: 5"
    assert card_of(import_window, 3).title_label.text() == "ТК | Быстрый Путь"
    assert card_of(import_window, 2).phone_label.text() == NO_PHONE_TEXT


def test_director_from_the_database_is_shown_in_the_card(main_window):
    partner = repository.get_partner(1)
    data = repository_data(partner, director_name="Иванов Иван Иванович")
    repository.update_partner(1, data)
    main_window.reload()
    card = card_of(main_window, 1)
    assert card.director_label.text() == "Иванов Иван Иванович"
    assert card.director_label.property("muted") is False


def repository_data(partner, **changes):
    from app.models import PartnerData

    values = {
        "partner_type_id": partner["partner_type_id"],
        "name": partner["name"],
        "inn": partner["inn"],
        "email": partner["email"],
        "rating": partner["rating"],
        "director_name": partner["director_name"],
        "phone": partner["phone"],
        "address": partner["address"],
    }
    values.update(changes)
    return PartnerData(**values)


def test_cards_show_every_discount_step_and_a_partner_without_sales(boundary_window):
    shown = {card.partner_id: card.discount_label.text() for card in boundary_window.card_widgets()}
    assert shown == {1: "0%", 2: "5%", 3: "5%", 4: "10%", 5: "10%", 6: "15%", 7: "0%"}
    assert card_of(boundary_window, 7).rating_label.text() == "Рейтинг: 0"


def test_list_is_sorted_by_name(main_window):
    assert names(main_window) == sorted(names(main_window), key=str.casefold)
    assert names(main_window) == ["Альфа", "Вектор", "Петров А.В.", "Сидоров И.И.", "Технолоджис"]


def test_buttons_depend_on_selection(main_window):
    assert not main_window.edit_button.isEnabled()
    assert not main_window.delete_button.isEnabled()
    assert not main_window.history_button.isEnabled()
    assert main_window.add_button.isEnabled()
    main_window.partner_list.setCurrentRow(0)
    assert main_window.edit_button.isEnabled()
    assert main_window.history_button.isEnabled()


def test_the_selected_card_is_marked_and_the_previous_one_is_not(main_window):
    select(main_window, 2)
    assert card_of(main_window, 2).property("selected") is True
    select(main_window, 3)
    assert card_of(main_window, 2).property("selected") is False
    assert card_of(main_window, 3).property("selected") is True
    assert main_window.selected_partner_name() == "Технолоджис"


def test_search_filters_the_list_as_plain_text(main_window):
    main_window.search_edit.setText("вектор")
    main_window.reload()
    assert names(main_window) == ["Вектор"]
    main_window.search_edit.setText("' OR '1'='1")
    main_window.reload()
    assert count(main_window) == 0
    assert main_window.statusBar().currentMessage() == "Партнёров в списке: 0"
    main_window.search_edit.setText("")
    main_window.reload()
    assert count(main_window) == 5


# --- Добавление и редактирование ------------------------------------------------------------


def test_add_mode_opens_an_empty_card_and_saves_to_the_database(main_window, messages):
    main_window.add_button.click()
    card = main_window.edit_window
    assert card.windowTitle() == TITLE_ADD == "CRM: Карточка партнера [Добавление]"
    assert card.isVisible()
    assert card.edits["name"].text() == ""
    assert card.type_combo.currentIndex() == -1
    fill_card(card, **valid_card_values())
    card.type_combo.setCurrentIndex(card.type_combo.findText("ООО"))
    card.save_button.click()

    assert messages.kinds() == ["Information"]
    assert "добавлен" in messages.last().text
    assert not card.isVisible()
    assert partners_count() == 6
    assert count(main_window) == 6
    new_id = card.saved_partner_id
    assert main_window.selected_partner_id() == new_id
    saved = repository.get_partner(new_id)
    assert saved["name"] == "Новая компания"
    assert saved["partner_type"] == "ООО"
    assert saved["phone"] == "+7 999 123 45 67"


def test_edit_mode_loads_the_card_and_updates_the_row(main_window, messages):
    select(main_window, 4)
    main_window.edit_button.click()
    card = main_window.edit_window
    assert card.windowTitle() == TITLE_EDIT == "CRM: Карточка партнера [Редактирование]"
    assert card.partner_id == 4
    assert card.edits["name"].text() == "Альфа"
    assert card.edits["inn"].text() == "7704567890"
    assert card.edits["rating"].text() == "0"
    assert card.edits["email"].text() == "alpha@gmail.com"
    assert card.type_combo.currentText() == "ООО"
    assert not card.has_unsaved_changes()

    card.edits["name"].setText("Альфа плюс")
    card.edits["rating"].setText("9")
    assert card.has_unsaved_changes()
    card.save_button.click()

    assert messages.kinds() == ["Information"]
    assert "обновлён" in messages.last().text
    changed = repository.get_partner(4)
    assert (changed["name"], changed["rating"]) == ("Альфа плюс", 9)
    assert partners_count() == 5
    assert "Альфа плюс" in names(main_window)
    assert card_of(main_window, 4).rating_label.text() == "Рейтинг: 9"


def item_center(window, partner_id):
    row = names(window).index(repository.get_partner(partner_id)["name"])
    rect = window.partner_list.visualItemRect(window.partner_list.item(row))
    return rect.center()


def click(window, partner_id, double=False):
    """Щелчок мышью по карточке; двойной щелчок — как у пользователя: щелчок, затем двойной."""
    viewport = window.partner_list.viewport()
    point = item_center(window, partner_id)
    button, no_modifier = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    QTest.mouseClick(viewport, button, no_modifier, point)
    if double:
        QTest.mouseDClick(viewport, button, no_modifier, point)


def test_double_click_opens_the_card_of_that_partner(main_window):
    click(main_window, 3, double=True)
    assert main_window.edit_window.partner_id == 3
    assert main_window.edit_window.edits["name"].text() == "Технолоджис"


def test_enter_key_opens_the_card_of_the_current_partner(main_window):
    select(main_window, 5)
    main_window.activateWindow()
    QTest.qWaitForWindowActive(main_window)
    main_window.partner_list.setFocus()
    QTest.keyClick(main_window.partner_list, Qt.Key.Key_Return)
    assert main_window.edit_window.partner_id == 5


def test_a_click_selects_the_card_under_the_pointer(main_window):
    click(main_window, 2)
    assert main_window.selected_partner_id() == 2
    assert main_window.edit_button.isEnabled()


def test_card_of_a_vanished_partner_is_not_opened(boundary_window, messages):
    select(boundary_window, 7)
    repository.delete_partner(7)
    boundary_window.edit_button.click()
    assert messages.kinds() == ["Error"]
    assert "Партнёр не найден" in messages.last().text
    assert count(boundary_window) == 6


# --- Проверка ввода и сообщения --------------------------------------------------------------


def open_valid_card(main_window):
    main_window.add_button.click()
    card = main_window.edit_window
    fill_card(card, **valid_card_values())
    card.type_combo.setCurrentIndex(card.type_combo.findText("ИП"))
    return card


@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        ({"rating": "-3"}, "Рейтинг не может быть отрицательным"),
        ({"rating": "5.5"}, "Рейтинг должен быть целым числом от 0"),
        ({"rating": "три"}, "удалите буквы, знаки препинания и пробелы и повторите попытку"),
        ({"name": "   "}, "Поле «Наименование» не заполнено"),
        ({"email": ""}, "Поле «Email» не заполнено"),
        ({"email": "no-at-sign"}, "Email указан в неверном формате"),
        ({"inn": "12"}, "ИНН должен состоять ровно из 10 цифр"),
        ({"phone": "12"}, "от 10 до 15 цифр"),
    ],
)
def test_invalid_input_shows_an_error_and_saves_nothing(main_window, messages, change, fragment):
    card = open_valid_card(main_window)
    fill_card(card, **change)
    card.save_button.click()
    assert messages.kinds() == ["Error"]
    assert messages.last().title == "Ошибка ввода данных"
    assert fragment in messages.last().text
    assert "Что сделать:\n1. Исправьте поле «" in messages.last().text
    assert "2. Нажмите «Сохранить» ещё раз." in messages.last().text
    assert card.isVisible()
    assert partners_count() == 5


def test_unselected_type_is_an_error(main_window, messages):
    main_window.add_button.click()
    card = main_window.edit_window
    fill_card(card, **valid_card_values())
    card.save_button.click()
    assert messages.kinds() == ["Error"]
    assert "Не выбран тип партнёра" in messages.last().text
    assert partners_count() == 5


def test_duplicate_inn_is_reported(main_window, messages):
    card = open_valid_card(main_window)
    fill_card(card, inn="7701234567")
    card.save_button.click()
    assert messages.kinds() == ["Error"]
    assert "ИНН уже есть" in messages.last().text
    assert partners_count() == 5


def test_back_without_changes_closes_silently(main_window, messages):
    main_window.add_button.click()
    card = main_window.edit_window
    card.back_button.click()
    assert messages.messages == []
    assert not card.isVisible()


def test_back_with_changes_warns_and_can_be_cancelled(main_window, messages):
    main_window.add_button.click()
    card = main_window.edit_window
    card.edits["name"].setText("Черновик")
    messages.confirm = False
    card.back_button.click()
    assert messages.kinds() == ["Warning"]
    assert "потеряны безвозвратно" in messages.last().text
    assert messages.last().buttons == ["Выйти без сохранения", "Остаться"]
    assert card.isVisible()
    messages.confirm = True
    card.back_button.click()
    assert messages.kinds() == ["Warning", "Warning"]
    assert not card.isVisible()
    assert partners_count() == 5


def test_closing_the_window_with_changes_also_warns(main_window, messages):
    main_window.add_button.click()
    card = main_window.edit_window
    card.edits["address"].setText("где-то")
    messages.confirm = False
    card.close()
    assert messages.kinds() == ["Warning"]
    assert card.isVisible()


def test_all_three_message_kinds_have_their_own_icons(main_window, messages):
    card = open_valid_card(main_window)
    fill_card(card, rating="-1")
    card.save_button.click()
    fill_card(card, rating="1")
    card.back_button.click()
    card.save_button.click()
    assert messages.kinds() == ["Error", "Warning", "Information"]


# --- Недоступная СУБД -----------------------------------------------------------------------


def test_main_window_survives_an_unavailable_database(qapp, monkeypatch, messages):
    monkeypatch.setenv("PARTNERS_DSN", "postgresql://partners@127.0.0.1:1/partners")
    window = MainWindow()
    assert count(window) == 0
    assert messages.kinds() == ["Error"]
    assert "Проверьте, что сервер PostgreSQL запущен" in messages.last().text
    assert "1." in messages.last().text
    assert window.statusBar().currentMessage() == "Нет связи с базой данных"
    window.add_button.click()
    assert messages.kinds() == ["Error", "Error"]


def test_save_reports_a_database_outage(main_window, messages, monkeypatch):
    card = open_valid_card(main_window)
    monkeypatch.setenv("PARTNERS_DSN", "postgresql://partners@127.0.0.1:1/partners")
    card.save_button.click()
    assert messages.kinds() == ["Error"]
    assert messages.last().title == "Ошибка базы данных"
    assert "PARTNERS_DSN" in messages.last().text
    assert card.isVisible()


# --- Удаление -------------------------------------------------------------------------------


def test_partner_with_sales_cannot_be_deleted(main_window, messages):
    select(main_window, 1)
    main_window.delete_button.click()
    assert messages.kinds() == ["Warning", "Error"]
    assert "история продаж" in messages.last().text
    assert partners_count() == 5


def test_partner_without_sales_is_deleted_after_confirmation(boundary_window, messages):
    select(boundary_window, 7)
    messages.confirm = False
    boundary_window.delete_button.click()
    assert partners_count() == 7
    messages.confirm = True
    boundary_window.delete_button.click()
    assert partners_count() == 6
    assert count(boundary_window) == 6
    assert messages.kinds() == ["Warning", "Warning", "Information"]


# --- История продаж -------------------------------------------------------------------------


def test_history_window_receives_the_partner_id(main_window):
    select(main_window, 4)
    main_window.history_button.click()
    window = main_window.history_window
    assert isinstance(window, PartnerHistoryWindow)
    assert window.partner_id == 4
    assert window.windowTitle() == "CRM: История реализации продукции — Альфа"
    assert [window.table.horizontalHeaderItem(i).text() for i in range(3)] == [
        "Наименование продукции",
        "Количество (шт.)",
        "Дата продажи",
    ]
    history = repository.list_partner_history(4)
    assert window.table.rowCount() == len(history) == 1
    first = history[0]
    assert window.table.item(0, 0).text() == first["product_name"] == 'Монитор 27"'
    assert window.table.item(0, 1).text() == "10"
    assert window.table.item(0, 2).text() == "28.10.2023"
    assert window.table.item(0, 4).text() == "182\u00a0000,00"
    assert "ООО Альфа" in window.header.subtitle_label.text()
    assert "0%" in window.header.subtitle_label.text()
    window.back_button.click()
    assert not window.isVisible()


def test_history_header_shows_the_total_and_the_discount(boundary_window):
    select(boundary_window, 2)
    boundary_window.history_button.click()
    subtitle = boundary_window.history_window.header.subtitle_label.text()
    assert "10\u00a0000" in subtitle
    assert "5%" in subtitle


def test_history_period_filter(boundary_window):
    select(boundary_window, 1)
    boundary_window.history_button.click()
    window = boundary_window.history_window
    total_rows = window.table.rowCount()
    assert total_rows == 2
    window.period_check.setChecked(True)
    window.date_from.setDate(window.date_from.date().addYears(-10))
    window.date_to.setDate(window.date_to.date().addYears(-9))
    window.apply_button.click()
    assert window.table.rowCount() == 0
    assert "продаж нет" in window.summary_label.text()
    window.period_check.setChecked(False)
    assert window.table.rowCount() == total_rows
    assert "Записей:" in window.summary_label.text()


def test_history_of_a_partner_without_sales_is_empty(boundary_window):
    select(boundary_window, 7)
    boundary_window.history_button.click()
    window = boundary_window.history_window
    assert window.table.rowCount() == 0
    assert "0%" in window.header.subtitle_label.text()


def test_history_window_for_a_missing_partner_raises(qapp, real_db):
    from app.db import PartnerNotFoundError

    with pytest.raises(PartnerNotFoundError):
        PartnerHistoryWindow(999)
    with pytest.raises(PartnerNotFoundError):
        PartnerEditWindow(999)


def test_html_in_partner_name_is_shown_as_text(qapp, real_db, messages):
    data = repository.get_partner(1)
    repository.update_partner(1, repository_data(data, name="<b>Жирный</b> & <i>курсив</i>"))
    window = MainWindow()
    card = card_of(window, 1)
    assert card.title_label.text() == "ООО | <b>Жирный</b> & <i>курсив</i>"
    assert card.title_label.textFormat() == Qt.TextFormat.PlainText
    select(window, 1)
    window.open_history_window()
    subtitle = window.history_window.header.subtitle_label
    assert subtitle.textFormat() == Qt.TextFormat.PlainText
    assert "<b>Жирный</b>" in subtitle.text()


# --- Калькулятор материалов -----------------------------------------------------------------


@pytest.fixture
def calculator(main_window):
    main_window.calculator_button.click()
    return main_window.calculator_window


def calculate(window, quantity, param_1, param_2):
    window.quantity_edit.setText(quantity)
    window.param_1_edit.setText(param_1)
    window.param_2_edit.setText(param_2)
    window.calculate_button.click()


def test_calculator_shows_the_result(calculator, messages):
    assert isinstance(calculator, MaterialCalculatorWindow)
    assert calculator.windowTitle() == "CRM: Калькулятор расхода материалов"
    assert calculator.product_combo.count() == 4
    assert calculator.product_combo.itemText(0) == "Тип продукции 1 (коэффициент 1,2)"
    assert calculator.material_combo.itemText(0) == "Материал 1 (брак 0,3 %)"
    calculate(calculator, "10", "2", "3")
    assert calculator.result_label.text() == "73"
    assert messages.messages == []
    calculate(calculator, "10", "2,5", "1,2")
    assert calculator.result_label.text() == "37"


@pytest.mark.parametrize(
    ("quantity", "param_1", "param_2", "fragment"),
    [
        ("10", "-2", "3", "Параметры продукции должны быть положительными"),
        ("10", "2", "-3", "Параметры продукции должны быть положительными"),
        ("10", "0", "3", "Параметры продукции должны быть положительными"),
        ("0", "2", "3", "Количество продукции должно быть целым числом больше нуля"),
        ("-5", "2", "3", "Количество продукции должно быть целым числом больше нуля"),
        ("много", "2", "3", "Количество продукции"),
        ("2.5", "2", "3", "Количество продукции"),
        ("10", "abc", "3", "Параметры продукции"),
        ("", "", "", "Количество продукции"),
    ],
)
def test_invalid_calculator_input_shows_an_error_instead_of_crashing(
    calculator, messages, quantity, param_1, param_2, fragment
):
    calculate(calculator, quantity, param_1, param_2)
    assert messages.kinds() == ["Error"]
    assert messages.last().title == "Ошибка расчёта"
    assert fragment in messages.last().text
    assert "Что сделать:" in messages.last().text
    assert calculator.result_label.text() == "—"


def test_nonexistent_type_id_is_reported(calculator, messages):
    calculator.product_combo.setItemData(0, 9999)
    calculate(calculator, "10", "2", "3")
    assert "Тип продукции с идентификатором 9999 не найден" in messages.last().text
    calculator.product_combo.setItemData(0, 1)
    calculator.material_combo.setItemData(0, 8888)
    calculate(calculator, "10", "2", "3")
    assert "Тип материала с идентификатором 8888 не найден" in messages.last().text
    assert messages.kinds() == ["Error", "Error"]


def test_calculator_reports_a_database_outage(calculator, messages, monkeypatch):
    monkeypatch.setenv("PARTNERS_DSN", "postgresql://partners@127.0.0.1:1/partners")
    calculate(calculator, "10", "2", "3")
    assert messages.kinds() == ["Error"]
    assert messages.last().title == "Ошибка базы данных"
    assert calculator.result_label.text() == "—"


def test_calculator_with_unavailable_database_opens_without_crash(qapp, monkeypatch, messages):
    monkeypatch.setenv("PARTNERS_DSN", "postgresql://partners@127.0.0.1:1/partners")
    window = MaterialCalculatorWindow()
    assert window.product_combo.count() == 0
    assert messages.kinds() == ["Error"]
    window.calculate_button.click()
    assert messages.kinds() == ["Error", "Error"]


# --- Дополнительные пути ошибок ------------------------------------------------------------


def test_history_button_without_selection_does_nothing(main_window, messages):
    main_window.open_history_window()
    main_window.delete_selected()
    main_window.open_edit_window()
    assert main_window.history_window is None
    assert messages.messages == []
    assert main_window.selected_partner_name() == ""


def test_history_of_a_vanished_partner_is_not_opened(boundary_window, messages):
    select(boundary_window, 7)
    repository.delete_partner(7)
    boundary_window.history_button.click()
    assert messages.kinds() == ["Error"]
    assert count(boundary_window) == 6


def test_delete_of_a_vanished_partner_refreshes_the_list(boundary_window, messages):
    select(boundary_window, 7)
    repository.delete_partner(7)
    boundary_window.delete_button.click()
    assert messages.kinds() == ["Warning", "Error"]
    assert count(boundary_window) == 6


def test_history_window_reports_a_database_outage_on_reload(main_window, messages, monkeypatch):
    select(main_window, 4)
    main_window.history_button.click()
    window = main_window.history_window
    monkeypatch.setenv("PARTNERS_DSN", "postgresql://partners@127.0.0.1:1/partners")
    window.apply_button.click()
    assert messages.kinds() == ["Error"]
    assert "PARTNERS_DSN" in messages.last().text


def test_missing_logo_file_gives_an_empty_pixmap(monkeypatch):
    from app.ui import style

    monkeypatch.setattr(style, "LOGO_PATH", style.RESOURCES_DIR / "no-such-logo.png")
    assert style.load_logo().isNull()


def test_recorder_can_capture_a_picture_of_the_message(qapp):
    from app.ui.dialogs import show_info
    from app.ui.testing import MessageRecorder

    with MessageRecorder(capture_pictures=True) as recorder:
        show_info(None, "Готово", "Заголовок")
    shown = recorder.last()
    assert (shown.kind, shown.title, shown.text) == ("Information", "Заголовок", "Готово")
    assert shown.picture is not None
    assert not shown.picture.isNull()
