"""Окна приложения в режиме offscreen: данные, навигация, проверка ввода, сообщения."""

import pytest
from PySide6.QtCore import Qt

from app import repository
from app.db import connect
from app.ui.main_window import TITLE as MAIN_TITLE
from app.ui.main_window import MainWindow
from app.ui.material_calculator_window import MaterialCalculatorWindow
from app.ui.partner_edit_window import TITLE_ADD, TITLE_EDIT, PartnerEditWindow
from app.ui.partner_history_window import PartnerHistoryWindow


@pytest.fixture
def main_window(qapp, demo_db, messages):
    window = MainWindow()
    window.show()
    yield window
    window.close()


def column_texts(window, column):
    return [window.table.item(row, column).text() for row in range(window.table.rowCount())]


def row_of(window, partner_id):
    for row in range(window.table.rowCount()):
        if window.table.item(row, 0).data(Qt.ItemDataRole.UserRole) == partner_id:
            return row
    raise AssertionError(f"партнёр {partner_id} не найден в таблице")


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


def test_main_window_shows_partners_contacts_and_discounts(main_window):
    assert main_window.windowTitle() == MAIN_TITLE == "CRM: Реестр партнеров"
    assert main_window.table.rowCount() == 12
    assert not main_window.windowIcon().isNull()
    assert main_window.header.logo_label.pixmap() is not None
    assert main_window.header.title_label.text() == "Список партнеров и скидок"
    row = row_of(main_window, 1)
    assert main_window.table.item(row, 1).text() == "Вектор"
    assert main_window.table.item(row, 3).text() == "+7 (495) 100-20-01"
    assert main_window.table.item(row, 4).text() == "info@vector.example.com"
    assert main_window.table.item(row, 8).text() == "15 %"


def test_partner_without_sales_shows_zero_percent(main_window):
    row = row_of(main_window, 3)
    assert main_window.table.item(row, 7).text() == "0"
    assert main_window.table.item(row, 8).text() == "0 %"


def test_list_is_sorted_by_name(main_window):
    names = column_texts(main_window, 1)
    assert names == sorted(names, key=str.casefold)


def test_buttons_depend_on_selection(main_window):
    assert not main_window.edit_button.isEnabled()
    assert not main_window.delete_button.isEnabled()
    assert not main_window.history_button.isEnabled()
    assert main_window.add_button.isEnabled()
    main_window.table.selectRow(0)
    assert main_window.edit_button.isEnabled()
    assert main_window.history_button.isEnabled()


def test_search_filters_the_list_as_plain_text(main_window):
    main_window.search_edit.setText("вектор")
    main_window.reload()
    assert column_texts(main_window, 1) == ["Вектор"]
    main_window.search_edit.setText("' OR '1'='1")
    main_window.reload()
    assert main_window.table.rowCount() == 0
    assert main_window.statusBar().currentMessage() == "Партнёров в списке: 0"
    main_window.search_edit.setText("")
    main_window.reload()
    assert main_window.table.rowCount() == 12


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
    assert partners_count() == 13
    assert main_window.table.rowCount() == 13
    new_id = card.saved_partner_id
    assert main_window.selected_partner_id() == new_id
    saved = repository.get_partner(new_id)
    assert saved["name"] == "Новая компания"
    assert saved["partner_type"] == "ООО"
    assert saved["phone"] == "+7 (999) 123-45-67"


def test_edit_mode_loads_the_card_and_updates_the_row(main_window, messages):
    main_window.table.selectRow(row_of(main_window, 4))
    main_window.edit_button.click()
    card = main_window.edit_window
    assert card.windowTitle() == TITLE_EDIT == "CRM: Карточка партнера [Редактирование]"
    assert card.partner_id == 4
    assert card.edits["name"].text() == "Сибирский торг"
    assert card.edits["inn"].text() == "5405456704"
    assert card.edits["rating"].text() == "7"
    assert card.type_combo.currentText() == "ООО"
    assert not card.has_unsaved_changes()

    card.edits["name"].setText("Сибирский торг плюс")
    card.edits["rating"].setText("9")
    assert card.has_unsaved_changes()
    card.save_button.click()

    assert messages.kinds() == ["Information"]
    assert "обновлён" in messages.last().text
    changed = repository.get_partner(4)
    assert (changed["name"], changed["rating"]) == ("Сибирский торг плюс", 9)
    assert partners_count() == 12
    assert "Сибирский торг плюс" in column_texts(main_window, 1)


def test_double_click_opens_the_card_of_that_partner(main_window):
    row = row_of(main_window, 7)
    main_window.table.selectRow(row)
    main_window.table.cellDoubleClicked.emit(row, 1)
    assert main_window.edit_window.partner_id == 7
    assert main_window.edit_window.edits["name"].text() == "ТехноДом"


def test_card_of_a_vanished_partner_is_not_opened(main_window, messages):
    main_window.table.selectRow(row_of(main_window, 3))
    repository.delete_partner(3)
    main_window.edit_button.click()
    assert messages.kinds() == ["Error"]
    assert "Партнёр не найден" in messages.last().text
    assert main_window.table.rowCount() == 11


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
    assert card.isVisible()
    assert partners_count() == 12


def test_unselected_type_is_an_error(main_window, messages):
    main_window.add_button.click()
    card = main_window.edit_window
    fill_card(card, **valid_card_values())
    card.save_button.click()
    assert messages.kinds() == ["Error"]
    assert "Не выбран тип партнёра" in messages.last().text
    assert partners_count() == 12


def test_duplicate_inn_is_reported(main_window, messages):
    card = open_valid_card(main_window)
    fill_card(card, inn="5001234501")
    card.save_button.click()
    assert messages.kinds() == ["Error"]
    assert "ИНН уже есть" in messages.last().text
    assert partners_count() == 12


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
    assert partners_count() == 12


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
    assert window.table.rowCount() == 0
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
    main_window.table.selectRow(row_of(main_window, 1))
    main_window.delete_button.click()
    assert messages.kinds() == ["Warning", "Error"]
    assert "история продаж" in messages.last().text
    assert partners_count() == 12


def test_partner_without_sales_is_deleted_after_confirmation(main_window, messages):
    main_window.table.selectRow(row_of(main_window, 3))
    messages.confirm = False
    main_window.delete_button.click()
    assert partners_count() == 12
    messages.confirm = True
    main_window.delete_button.click()
    assert partners_count() == 11
    assert main_window.table.rowCount() == 11
    assert messages.kinds() == ["Warning", "Warning", "Information"]


# --- История продаж -------------------------------------------------------------------------


def test_history_window_receives_the_partner_id(main_window):
    main_window.table.selectRow(row_of(main_window, 4))
    main_window.history_button.click()
    window = main_window.history_window
    assert isinstance(window, PartnerHistoryWindow)
    assert window.partner_id == 4
    assert window.windowTitle() == "CRM: История реализации продукции — Сибирский торг"
    assert [window.table.horizontalHeaderItem(i).text() for i in range(3)] == [
        "Наименование продукции",
        "Количество (шт.)",
        "Дата продажи",
    ]
    history = repository.list_partner_history(4)
    assert window.table.rowCount() == len(history) == 5
    first = history[0]
    assert window.table.item(0, 0).text() == first["product_name"]
    assert window.table.item(0, 2).text() == first["sale_date"].strftime("%d.%m.%Y")
    assert "49 999" in window.header.subtitle_label.text()
    assert "5 %" in window.header.subtitle_label.text()
    window.back_button.click()
    assert not window.isVisible()


def test_history_period_filter(main_window):
    main_window.table.selectRow(row_of(main_window, 1))
    main_window.history_button.click()
    window = main_window.history_window
    total_rows = window.table.rowCount()
    window.period_check.setChecked(True)
    window.date_from.setDate(window.date_from.date().addYears(-10))
    window.date_to.setDate(window.date_to.date().addYears(-9))
    window.apply_button.click()
    assert window.table.rowCount() == 0
    assert "продаж нет" in window.summary_label.text()
    window.period_check.setChecked(False)
    assert window.table.rowCount() == total_rows
    assert "Записей:" in window.summary_label.text()


def test_history_of_a_partner_without_sales_is_empty(main_window):
    main_window.table.selectRow(row_of(main_window, 3))
    main_window.history_button.click()
    window = main_window.history_window
    assert window.table.rowCount() == 0
    assert "0 %" in window.header.subtitle_label.text()


def test_history_window_for_a_missing_partner_raises(qapp, demo_db):
    from app.db import PartnerNotFoundError

    with pytest.raises(PartnerNotFoundError):
        PartnerHistoryWindow(999)
    with pytest.raises(PartnerNotFoundError):
        PartnerEditWindow(999)


def test_html_in_partner_name_is_shown_as_text(qapp, demo_db, messages):
    data = repository.get_partner(1)
    from app.models import PartnerData

    repository.update_partner(
        1,
        PartnerData(
            partner_type_id=data["partner_type_id"],
            name="<b>Жирный</b> & <i>курсив</i>",
            inn=data["inn"],
            email=data["email"],
            rating=data["rating"],
        ),
    )
    window = MainWindow()
    row = row_of(window, 1)
    assert window.table.item(row, 1).text() == "<b>Жирный</b> & <i>курсив</i>"
    window.table.selectRow(row)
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


def test_history_of_a_vanished_partner_is_not_opened(main_window, messages):
    main_window.table.selectRow(row_of(main_window, 3))
    repository.delete_partner(3)
    main_window.history_button.click()
    assert messages.kinds() == ["Error"]
    assert main_window.table.rowCount() == 11


def test_delete_of_a_vanished_partner_refreshes_the_list(main_window, messages):
    main_window.table.selectRow(row_of(main_window, 3))
    repository.delete_partner(3)
    main_window.delete_button.click()
    assert messages.kinds() == ["Warning", "Error"]
    assert main_window.table.rowCount() == 11


def test_history_window_reports_a_database_outage_on_reload(main_window, messages, monkeypatch):
    main_window.table.selectRow(row_of(main_window, 4))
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
