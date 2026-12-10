"""Сценарий проверки интерфейса в режиме offscreen со снимками окон.

Окна нигде не показываются на экране: QT_QPA_PLATFORM=offscreen. Блокирующие окна сообщений
(Error / Warning / Information) подменяются записывающей заглушкой QMessageBox.exec.
Сценарий работает в отдельной временной схеме базы данных (демонстрационные данные
загружаются тем же импортом, что и в приложении), после каждого шага сверяет строки в БД
и сохраняет PNG-снимки окон в docs/screenshots и в папки заданий.

Запуск:  PARTNERS_DSN=... uv run python scripts/screenshots.py
Код возврата 0, если все проверки прошли; ход сценария записывается в docs/scenario-output.txt.
С ключом --check сценарий только выполняет проверки и ничего не записывает на диск.
"""

import os
import sys
import tempfile
import uuid
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.*=false;default.warning=false")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402
from psycopg import sql  # noqa: E402
from psycopg.conninfo import make_conninfo  # noqa: E402
from PySide6.QtCore import QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.db import DEFAULT_DSN  # noqa: E402
from app.etl import DEMO_FILES, run_import  # noqa: E402
from app.logging_setup import setup_logging  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402
from app.ui.style import apply_style, load_app_icon  # noqa: E402
from app.ui.testing import MessageRecorder  # noqa: E402
from scripts.task_folders import task_folder  # noqa: E402

SAVE_FILES = "--check" not in sys.argv
SCREENSHOTS_DIR = ROOT / "docs" / "screenshots"
OUTPUT_FILE = ROOT / "docs" / "scenario-output.txt"
BAD_DSN = "postgresql://partners@127.0.0.1:1/partners"

SQL_PARTNER_COUNT = "SELECT COUNT(*) FROM partners"
SQL_PARTNER_BY_NAME = (
    "SELECT partner_id, name, inn, email, phone, rating, address, director_name "
    "FROM partners WHERE name = %s"
)
SQL_PARTNER_BY_ID = "SELECT name, rating FROM partners WHERE partner_id = %s"
SQL_SALES_OF_PARTNER = (
    "SELECT COUNT(*), COALESCE(SUM(quantity), 0) FROM sales_history WHERE partner_id = %s"
)
SQL_TABLE_COUNT = "SELECT COUNT(*) FROM pg_tables WHERE schemaname = current_schema()"

# Снимок -> (имя файла, номера заданий Moodle, в чьи папки он кладётся)
SHOTS = {
    "main": ("01-главное-окно-список-партнеров.png", (68800, 68801, 68802, 68804, 68812)),
    "main_search": ("02-главное-окно-поиск.png", (68809, 68813)),
    "add_empty": ("03-карточка-добавление-пустая.png", (68802, 68803, 68804, 68812)),
    "add_filled": ("04-карточка-добавление-заполнена.png", (68803, 68804, 68812)),
    "info_added": ("05-сообщение-информация-добавлен.png", (68804, 68805)),
    "main_after_add": ("06-главное-окно-после-добавления.png", (68804, 68812)),
    "edit_filled": ("07-карточка-редактирование.png", (68803, 68804, 68812)),
    "info_updated": ("08-сообщение-информация-обновлён.png", (68804, 68805)),
    "error_rating_negative": ("09-ошибка-рейтинг-отрицательный.png", (68805, 68813)),
    "error_rating_text": ("10-ошибка-рейтинг-не-целое.png", (68805,)),
    "error_name_empty": ("11-ошибка-наименование-пустое.png", (68805,)),
    "error_email_empty": ("12-ошибка-email-пустой.png", (68805,)),
    "error_no_type": ("13-ошибка-тип-не-выбран.png", (68805,)),
    "error_duplicate_inn": ("14-ошибка-дубликат-инн.png", (68804, 68805)),
    "warning_unsaved": ("15-предупреждение-несохранённые-изменения.png", (68805, 68813, 68802)),
    "error_db_unavailable": ("16-ошибка-база-недоступна.png", (68805, 68813, 68801)),
    "history": ("17-история-реализации.png", (68806, 68812)),
    "history_period": ("18-история-за-период.png", (68806,)),
    "delete_blocked": ("19-удаление-невозможно.png", (68804,)),
    "calc_result": ("20-калькулятор-результат.png", (68808,)),
    "calc_error_negative": ("21-калькулятор-ошибка-параметр.png", (68808,)),
    "calc_error_quantity": ("22-калькулятор-ошибка-количество.png", (68808,)),
    "calc_error_type": ("23-калькулятор-ошибка-тип.png", (68808,)),
}

journal: list[str] = []
checks = 0


def log(text: str) -> None:
    journal.append(text)
    print(text, flush=True)


def check(condition: bool, description: str) -> None:
    """Проверка шага сценария; провал останавливает сценарий с ненулевым кодом."""
    global checks
    checks += 1
    if not condition:
        log(f"[ПРОВАЛ] {description}")
        raise SystemExit(f"Проверка не пройдена: {description}")
    log(f"  [ок] {description}")


# --- Снимки ----------------------------------------------------------------------------------
def with_title_bar(picture: QPixmap, title: str) -> QPixmap:
    """Добавить сверху полосу заголовка: режим offscreen не рисует рамку окна."""
    bar_height = 34
    result = QPixmap(picture.width(), picture.height() + bar_height)
    result.fill(QColor("#FFFFFF"))
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.fillRect(0, 0, result.width(), bar_height, QColor("#E6E9F0"))
    painter.setPen(QColor("#C5CBD8"))
    painter.drawLine(0, bar_height - 1, result.width(), bar_height - 1)
    icon = load_app_icon().pixmap(20, 20)
    painter.drawPixmap(12, 7, icon)
    font = QFont(painter.font())
    font.setPointSize(10)
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(QColor("#1F2937"))
    painter.drawText(
        QRect(40, 0, result.width() - 52, bar_height), Qt.AlignmentFlag.AlignVCenter, title
    )
    painter.drawPixmap(0, bar_height, picture)
    painter.setPen(QColor("#C5CBD8"))
    painter.drawRect(0, 0, result.width() - 1, result.height() - 1)
    painter.end()
    return result


def save_shot(key: str, picture: QPixmap, title: str) -> None:
    filename, task_ids = SHOTS[key]
    framed = with_title_bar(picture, title)
    if not SAVE_FILES:
        log(f"  снимок (без записи): {filename}")
        return
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    framed.save(str(SCREENSHOTS_DIR / filename))
    for task_id in task_ids:
        folder = task_folder(task_id)
        folder.mkdir(parents=True, exist_ok=True)
        framed.save(str(folder / filename))
    log(f"  снимок: {filename}")


def shoot_window(key: str, window) -> None:
    QApplication.processEvents()
    save_shot(key, window.grab(), window.windowTitle())


def shoot_message(key: str, recorder: MessageRecorder) -> None:
    message = recorder.last()
    save_shot(key, message.picture, message.title)
    log(f"  окно сообщения: {message.kind} «{message.title}»")


# --- База данных -----------------------------------------------------------------------------
class Database:
    """Временная схема в базе из PARTNERS_DSN с демонстрационными данными."""

    def __init__(self, base_dsn: str):
        self.base_dsn = base_dsn
        self.schema = f"scenario_{uuid.uuid4().hex[:10]}"
        self.dsn = make_conninfo(base_dsn, options=f"-c search_path={self.schema}")

    def create(self) -> None:
        with psycopg.connect(self.base_dsn, autocommit=True) as admin:
            admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(self.schema)))
        with psycopg.connect(self.dsn, autocommit=True) as connection:
            connection.execute((ROOT / "db" / "schema.sql").read_text(encoding="utf-8"))
            connection.execute((ROOT / "db" / "seed_demo.sql").read_text(encoding="utf-8"))
        run_import(
            DEMO_FILES["partners"], DEMO_FILES["products"], DEMO_FILES["sales"], dsn=self.dsn
        )

    def drop(self) -> None:
        with psycopg.connect(self.base_dsn, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(self.schema)))

    def one(self, query: str, parameters: tuple = ()) -> tuple | None:
        with psycopg.connect(self.dsn) as connection:
            return connection.execute(query, parameters).fetchone()

    def partner_count(self) -> int:
        return self.one(SQL_PARTNER_COUNT)[0]


# --- Шаги сценария ---------------------------------------------------------------------------
def fill_card(card, values: dict[str, str], type_name: str | None = "ООО") -> None:
    for key, value in values.items():
        card.edits[key].setText(value)
    if type_name:
        card.type_combo.setCurrentIndex(card.type_combo.findText(type_name))


NEW_PARTNER = {
    "name": "Ромашка",
    "inn": "7700000123",
    "rating": "6",
    "address": "г. Тверь, ул. Лесная, д. 4",
    "director_name": "Лисицына Анна Павловна",
    "phone": "8 (4822) 55-10-20",
    "email": "Info@Romashka.Example.com",
}


def step_main_window(database: Database) -> MainWindow:
    log("Шаг 1. Главное окно: список партнёров с контактами и скидкой")
    window = MainWindow()
    window.show()
    check(
        window.windowTitle() == "CRM: Реестр партнеров",
        "заголовок главного окна «CRM: Реестр партнеров»",
    )
    check(
        window.table.rowCount() == database.partner_count() == 12,
        "в таблице 12 партнёров, как в БД",
    )
    rows = {
        window.table.item(row, 0).data(Qt.ItemDataRole.UserRole): row
        for row in range(window.table.rowCount())
    }
    check(window.table.item(rows[1], 8).text() == "15 %", "Вектор: 312 400 шт. -> скидка 15 %")
    check(window.table.item(rows[9], 8).text() == "15 %", "Прикамье: ровно 300 000 шт. -> 15 %")
    check(window.table.item(rows[6], 8).text() == "0 %", "Кубань-Опт: 9 999 шт. -> 0 %")
    check(window.table.item(rows[3], 8).text() == "0 %", "Орлов (нет продаж) -> 0 %, окно не упало")
    shoot_window("main", window)
    return window


def step_search(window: MainWindow, database: Database, recorder: MessageRecorder) -> None:
    log("Шаг 2. Поиск по списку, в том числе строка-ловушка для SQL")
    window.search_edit.setText("вектор")
    window.reload()
    check(window.table.rowCount() == 1, "поиск «вектор» находит одного партнёра")
    shoot_window("main_search", window)
    tables_before = database.one(SQL_TABLE_COUNT)[0]
    window.search_edit.setText("' OR '1'='1")
    window.reload()
    check(window.table.rowCount() == 0, "поиск «' OR '1'='1» ищется как текст и ничего не находит")
    check(database.one(SQL_TABLE_COUNT)[0] == tables_before, "таблицы базы данных на месте")
    check(
        database.partner_count() == 12 and not recorder.messages, "данные не изменились, ошибок нет"
    )
    window.search_edit.setText("")
    window.reload()


def step_add_partner(window: MainWindow, database: Database, recorder: MessageRecorder) -> int:
    log("Шаг 3. Добавление партнёра через PartnerEditWindow")
    window.add_button.click()
    card = window.edit_window
    check(
        card.windowTitle() == "CRM: Карточка партнера [Добавление]",
        "заголовок карточки в режиме добавления",
    )
    check(
        card.edits["name"].text() == "" and card.type_combo.currentIndex() == -1, "карточка пуста"
    )
    shoot_window("add_empty", card)
    fill_card(card, NEW_PARTNER)
    shoot_window("add_filled", card)
    card.save_button.click()
    check(recorder.kinds() == ["Information"], "показано окно Information об успешном сохранении")
    shoot_message("info_added", recorder)
    row = database.one(SQL_PARTNER_BY_NAME, ("Ромашка",))
    check(row is not None, "строка партнёра появилась в таблице partners")
    partner_id, _, inn, email, phone, rating, address, director = row
    check(
        (inn, email, rating) == ("7700000123", "info@romashka.example.com", 6),
        "в БД ИНН, email (в нижнем регистре) и рейтинг записаны верно",
    )
    check(
        phone == "+7 (482) 255-10-20", f"телефон 8 (4822) 55-10-20 приведён к единому виду: {phone}"
    )
    check(database.partner_count() == 13, "в таблице partners 13 строк")
    check(window.table.rowCount() == 13, "таблица главного окна обновилась сама (13 строк)")
    check(window.selected_partner_id() == partner_id, "новый партнёр выделен в списке")
    shoot_window("main_after_add", window)
    recorder.messages.clear()
    return partner_id


def step_edit_partner(window: MainWindow, database: Database, recorder: MessageRecorder) -> None:
    log("Шаг 4. Редактирование: карточка подгружается из БД, сохранение выполняет UPDATE")
    row = next(
        index
        for index in range(window.table.rowCount())
        if window.table.item(index, 0).data(Qt.ItemDataRole.UserRole) == 4
    )
    window.table.selectRow(row)
    window.table.cellDoubleClicked.emit(row, 1)
    card = window.edit_window
    check(
        card.windowTitle() == "CRM: Карточка партнера [Редактирование]",
        "заголовок в режиме редактирования",
    )
    check(
        card.partner_id == 4 and card.edits["name"].text() == "Сибирский торг",
        "данные партнёра № 4 подгружены из БД",
    )
    check(card.type_combo.currentText() == "ООО", "тип партнёра выбран в выпадающем списке")
    shoot_window("edit_filled", card)
    card.edits["name"].setText("Сибирский торг плюс")
    card.edits["rating"].setText("9")
    card.save_button.click()
    check(recorder.kinds() == ["Information"], "показано окно Information об обновлении")
    shoot_message("info_updated", recorder)
    check(
        database.one(SQL_PARTNER_BY_ID, (4,)) == ("Сибирский торг плюс", 9),
        "в БД выполнен UPDATE: имя и рейтинг изменены",
    )
    check(database.partner_count() == 13, "число строк не изменилось (обновление, а не вставка)")
    names = [window.table.item(index, 1).text() for index in range(window.table.rowCount())]
    check("Сибирский торг плюс" in names, "таблица главного окна показывает новое имя")
    recorder.messages.clear()


def trigger_error(window, database, recorder, shot, values, type_name, expected_text):
    window.add_button.click()
    card = window.edit_window
    base = dict(
        NEW_PARTNER, inn="7700000999", email="validation@example.com", name="Проверка ввода"
    )
    base.update(values)
    fill_card(card, base, type_name)
    card.save_button.click()
    check(recorder.kinds()[-1:] == ["Error"], f"окно Error: {expected_text}")
    check(expected_text in recorder.last().text, f"текст ошибки содержит «{expected_text}»")
    shoot_message(shot, recorder)
    check(
        database.partner_count() == 13 and card.isVisible(),
        "операция прервана: БД не изменилась, карточка осталась",
    )
    card.edits["name"].setText("")
    card.type_combo.setCurrentIndex(-1)
    for key in ("inn", "address", "director_name", "phone", "email"):
        card.edits[key].setText("")
    card.edits["rating"].setText("0")
    card.back_button.click()
    recorder.messages.clear()


def step_validation(window: MainWindow, database: Database, recorder: MessageRecorder) -> None:
    log("Шаг 5. Проверка ввода: сообщения об ошибках (Error)")
    trigger_error(
        window,
        database,
        recorder,
        "error_rating_negative",
        {"rating": "-3"},
        "ООО",
        "Рейтинг не может быть отрицательным",
    )
    trigger_error(
        window,
        database,
        recorder,
        "error_rating_text",
        {"rating": "5.5"},
        "ООО",
        "Рейтинг должен быть целым числом от 0",
    )
    trigger_error(
        window,
        database,
        recorder,
        "error_name_empty",
        {"name": ""},
        "ООО",
        "Поле «Наименование» не заполнено",
    )
    trigger_error(
        window,
        database,
        recorder,
        "error_email_empty",
        {"email": ""},
        "ООО",
        "Поле «Email» не заполнено",
    )
    trigger_error(window, database, recorder, "error_no_type", {}, None, "Не выбран тип партнёра")
    trigger_error(
        window,
        database,
        recorder,
        "error_duplicate_inn",
        {"inn": "5001234501"},
        "ООО",
        "ИНН уже есть в базе",
    )


def step_unsaved_warning(window: MainWindow, database: Database, recorder: MessageRecorder) -> None:
    log("Шаг 6. «Назад» с несохранёнными изменениями: предупреждение (Warning)")
    window.add_button.click()
    card = window.edit_window
    card.back_button.click()
    check(
        recorder.messages == [] and not card.isVisible(),
        "«Назад» без изменений закрывает карточку молча",
    )
    window.add_button.click()
    card = window.edit_window
    card.edits["name"].setText("Черновик")
    recorder.confirm = False
    card.back_button.click()
    check(recorder.kinds() == ["Warning"], "показано окно Warning о потере данных")
    check(
        "потеряны безвозвратно" in recorder.last().text,
        "текст предупреждает о безвозвратной потере",
    )
    shoot_message("warning_unsaved", recorder)
    check(card.isVisible(), "ответ «Остаться»: карточка осталась открытой")
    recorder.confirm = True
    card.back_button.click()
    check(not card.isVisible(), "ответ «Выйти без сохранения»: карточка закрыта")
    check(database.partner_count() == 13, "черновик не попал в БД")
    recorder.messages.clear()


def step_database_unavailable(window: MainWindow, recorder: MessageRecorder, good_dsn: str) -> None:
    log("Шаг 7. СУБД недоступна: сообщение с пошаговой инструкцией, окно не падает")
    window.add_button.click()
    card = window.edit_window
    fill_card(card, dict(NEW_PARTNER, inn="7700000555", email="offline@example.com"))
    os.environ["PARTNERS_DSN"] = BAD_DSN
    card.save_button.click()
    check(recorder.kinds() == ["Error"], "показано окно Error")
    check(
        "Проверьте, что сервер PostgreSQL запущен" in recorder.last().text,
        "в тексте есть шаги: проверить сервер, PARTNERS_DSN, повторить",
    )
    shoot_message("error_db_unavailable", recorder)
    os.environ["PARTNERS_DSN"] = good_dsn
    check(card.isVisible(), "карточка осталась открытой, данные не потеряны")
    card.edits["name"].setText("")
    card.back_button.click()
    recorder.confirm = True
    recorder.messages.clear()


def step_history(window: MainWindow, database: Database) -> None:
    log("Шаг 8. История продаж выбранного партнёра (PartnerHistoryWindow)")
    row = next(
        index
        for index in range(window.table.rowCount())
        if window.table.item(index, 0).data(Qt.ItemDataRole.UserRole) == 4
    )
    window.table.selectRow(row)
    window.history_button.click()
    history = window.history_window
    check(history.partner_id == 4, "в окно истории передан partner_id = 4")
    check(
        history.windowTitle() == "CRM: История реализации продукции — Сибирский торг плюс",
        "заголовок «CRM: История реализации продукции — [название партнёра]»",
    )
    count, total = database.one(SQL_SALES_OF_PARTNER, (4,))
    check(history.table.rowCount() == count, f"в таблице {count} продаж, как в sales_history")
    shown = sum(int(history.table.item(i, 1).text().replace(" ", "")) for i in range(count))
    check(shown == total == 49999, "сумма количеств в окне равна SUM(quantity) из БД: 49 999 шт.")
    shoot_window("history", history)
    history.period_check.setChecked(True)
    history.date_from.setDate(history.date_from.date().addYears(-10))
    history.date_to.setDate(history.date_to.date().addYears(-9))
    history.apply_button.click()
    check(
        history.table.rowCount() == 0,
        "период без продаж даёт пустую таблицу и надпись, а не ошибку",
    )
    history.period_check.setChecked(False)
    check(history.table.rowCount() == count, "после снятия отметки период не ограничен")
    history.period_check.setChecked(True)
    history.date_from.setDate(history.date_from.date().addYears(-1).addMonths(-6))
    history.date_to.setDate(history.date_to.date().addYears(1))
    history.apply_button.click()
    shoot_window("history_period", history)
    history.back_button.click()
    check(not history.isVisible() and window.isVisible(), "«Назад» возвращает в главное окно")


def step_delete(
    window: MainWindow, database: Database, recorder: MessageRecorder, new_id: int
) -> None:
    log("Шаг 9. Удаление: ссылочная целостность на уровне кода и БД")
    window.table.selectRow(
        next(
            i
            for i in range(window.table.rowCount())
            if window.table.item(i, 0).data(Qt.ItemDataRole.UserRole) == 1
        )
    )
    window.delete_button.click()
    check(
        recorder.kinds() == ["Warning", "Error"],
        "подтверждение, затем окно Error: у партнёра есть история продаж",
    )
    shoot_message("delete_blocked", recorder)
    check(database.partner_count() == 13, "партнёр с продажами не удалён")
    recorder.messages.clear()
    window.table.selectRow(
        next(
            i
            for i in range(window.table.rowCount())
            if window.table.item(i, 0).data(Qt.ItemDataRole.UserRole) == new_id
        )
    )
    window.delete_button.click()
    check(
        recorder.kinds() == ["Warning", "Information"],
        "партнёр без продаж удалён после подтверждения",
    )
    check(
        database.partner_count() == 12 and database.one(SQL_PARTNER_BY_NAME, ("Ромашка",)) is None,
        "строки «Ромашка» в БД больше нет",
    )
    recorder.messages.clear()


def calculate(calculator, quantity: str, param_1: str, param_2: str) -> None:
    calculator.quantity_edit.setText(quantity)
    calculator.param_1_edit.setText(param_1)
    calculator.param_2_edit.setText(param_2)
    calculator.calculate_button.click()


def step_calculator(window: MainWindow, recorder: MessageRecorder) -> None:
    log("Шаг 10. Калькулятор материалов: результат и обработка -1")
    window.calculator_button.click()
    calculator = window.calculator_window
    check(
        calculator.windowTitle() == "CRM: Калькулятор расхода материалов",
        "заголовок окна калькулятора",
    )
    calculate(calculator, "10", "2", "3")
    check(
        calculator.result_label.text() == "73",
        "Ламинат (1,2), брак 0,30 %: ceil(10·2·3·1,2·1,003) = 73",
    )
    check(recorder.messages == [], "для верных данных сообщений нет")
    shoot_window("calc_result", calculator)
    calculate(calculator, "10", "-2", "3")
    check(
        recorder.kinds() == ["Error"]
        and "Параметры продукции должны быть положительными" in recorder.last().text,
        "отрицательный параметр: расчёт вернул -1, показано окно Error",
    )
    shoot_message("calc_error_negative", recorder)
    check(calculator.result_label.text() == "—", "результат сброшен, окно не упало")
    calculate(calculator, "0", "2", "3")
    check(
        "Количество продукции должно быть целым числом больше нуля" in recorder.last().text,
        "количество 0: окно Error с причиной",
    )
    shoot_message("calc_error_quantity", recorder)
    calculator.product_combo.setItemData(0, 9999)
    calculate(calculator, "10", "2", "3")
    check(
        "Тип продукции с идентификатором 9999 не найден" in recorder.last().text,
        "несуществующий ID типа: окно Error с причиной",
    )
    shoot_message("calc_error_type", recorder)
    check(
        recorder.kinds() == ["Error", "Error", "Error"],
        "три ошибочных ввода — три окна Error, приложение работает",
    )
    calculator.back_button.click()
    recorder.messages.clear()


def main() -> int:
    application = QApplication.instance() or QApplication(sys.argv)
    apply_style(application)
    base_dsn = os.environ.get("PARTNERS_DSN", DEFAULT_DSN)
    log_target = ROOT / "app.log" if SAVE_FILES else Path(tempfile.mkdtemp()) / "app.log"
    log_path = setup_logging(log_target, console=False)
    try:
        database = Database(base_dsn)
        database.create()
    except psycopg.OperationalError as error:
        print(f"База данных недоступна: {error}", file=sys.stderr)
        return 2
    os.environ["PARTNERS_DSN"] = database.dsn
    log(f"Сценарий offscreen: схема {database.schema}, журнал {log_path.name}")
    try:
        with MessageRecorder(capture_pictures=True) as recorder:
            window = step_main_window(database)
            step_search(window, database, recorder)
            new_id = step_add_partner(window, database, recorder)
            step_edit_partner(window, database, recorder)
            step_validation(window, database, recorder)
            step_unsaved_warning(window, database, recorder)
            step_database_unavailable(window, recorder, database.dsn)
            step_history(window, database)
            step_delete(window, database, recorder, new_id)
            step_calculator(window, recorder)
            window.close()
    finally:
        database.drop()
    log(f"Сценарий выполнен: проверок {checks}, снимков {len(SHOTS)}")
    if SAVE_FILES:
        OUTPUT_FILE.write_text("\n".join(journal) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
