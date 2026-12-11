"""Защита от SQL-инъекций: ввод вида ' OR '1'='1 во все поля хранится и ищется как текст."""

import ast
import tokenize
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row

from app import repository
from app.db import DataIntegrityError, connect, get_dsn
from app.etl import run_import, run_source_set
from app.materials import calculate_material_consumption
from app.models import PartnerData
from app.ui.main_window import MainWindow
from app.validation import clean_text
from scripts import audit_sql

PAYLOADS = [
    "' OR '1'='1",
    "'; DROP TABLE partners; --",
    '" OR ""="',
    "1; DELETE FROM sales_history",
    "' UNION SELECT inn, email FROM partners --",
    "%' OR 1=1 --",
    "Robert'); DROP TABLE partners;--",
    "\\'; SELECT pg_sleep(5); --",
    "ё' || (SELECT 'x') || '",
    "<script>alert(1)</script> ${7*7} {{7*7}}",
]
ROOT = Path(__file__).resolve().parent.parent
TABLES = ("partners", "products", "sales_history", "partner_types")


def table_counts():
    with connect() as connection:
        return {
            "partners": connection.execute("SELECT COUNT(*) AS n FROM partners").fetchone()["n"],
            "products": connection.execute("SELECT COUNT(*) AS n FROM products").fetchone()["n"],
            "sales": connection.execute("SELECT COUNT(*) AS n FROM sales_history").fetchone()["n"],
            "types": connection.execute("SELECT COUNT(*) AS n FROM partner_types").fetchone()["n"],
        }


def make_partner(**overrides):
    values = {
        "partner_type_id": 2,
        "name": "Проверочная компания",
        "inn": "7700000077",
        "email": "probe@example.com",
        "rating": 1,
        "director_name": None,
        "phone": None,
        "address": None,
    }
    values.update(overrides)
    return PartnerData(**values)


def tables_still_exist(dsn):
    with psycopg.connect(dsn, row_factory=dict_row) as connection:
        return all(
            connection.execute("SELECT to_regclass(%s) AS found", (table,)).fetchone()["found"]
            for table in TABLES
        )


# --- Репозиторий: значения передаются параметрами ------------------------------------------


@pytest.mark.parametrize("payload", PAYLOADS)
@pytest.mark.parametrize("field", ["name", "address", "director_name"])
def test_text_fields_are_stored_verbatim(real_db, payload, field):
    before = table_counts()
    partner_id = repository.create_partner(make_partner(**{field: payload}))
    saved = repository.get_partner(partner_id)
    key = "name" if field == "name" else field
    assert saved[key] == payload
    after = table_counts()
    assert after["partners"] == before["partners"] + 1
    assert after["sales"] == before["sales"]
    assert tables_still_exist(real_db)


@pytest.mark.parametrize("payload", PAYLOADS)
def test_email_and_phone_columns_store_payload_as_text(real_db, payload):
    email = payload.lower()[:200]
    partner_id = repository.create_partner(make_partner(email=email, phone=payload[:30]))
    saved = repository.get_partner(partner_id)
    assert saved["email"] == email
    assert saved["phone"] == payload[:30]
    assert tables_still_exist(real_db)


@pytest.mark.parametrize("payload", PAYLOADS)
def test_inn_payload_is_refused_by_the_database_not_executed(real_db, payload):
    before = table_counts()
    with pytest.raises(DataIntegrityError):
        repository.create_partner(make_partner(inn=payload[:12]))
    assert table_counts() == before
    assert tables_still_exist(real_db)


@pytest.mark.parametrize("payload", PAYLOADS)
def test_update_stores_payload_as_text_and_changes_only_one_row(real_db, payload):
    before = table_counts()
    repository.update_partner(
        4, make_partner(inn="7704567890", email="alpha@gmail.com", name=payload)
    )
    assert repository.get_partner(4)["name"] == payload
    assert repository.get_partner(5)["name"] == "Сидоров И.И."
    assert table_counts() == before


@pytest.mark.parametrize("payload", PAYLOADS)
def test_search_treats_the_payload_as_a_literal_string(real_db, payload):
    assert repository.list_partners(payload) == []
    stored_id = repository.create_partner(make_partner(name=payload))
    found = repository.list_partners(payload)
    assert [partner["partner_id"] for partner in found] == [stored_id]
    assert len(repository.list_partners()) == 6
    assert tables_still_exist(real_db)


@pytest.mark.parametrize("payload", PAYLOADS)
def test_numeric_arguments_of_the_calculation_are_not_executed(app_db, reference_ids, payload):
    before = table_counts()
    assert calculate_material_consumption(payload, 1, 1, 1.0, 1.0) == -1
    assert calculate_material_consumption(1, payload, 1, 1.0, 1.0) == -1
    assert calculate_material_consumption(1, 1, payload, 1.0, 1.0) == -1
    assert calculate_material_consumption(1, 1, 1, payload, 1.0) == -1
    assert table_counts() == before
    assert tables_still_exist(app_db)


# --- Окна: каждое поле ввода -----------------------------------------------------------------


@pytest.fixture
def window(qapp, real_db, messages):
    main = MainWindow()
    yield main
    main.close()


def open_card(window, **values):
    window.add_button.click()
    card = window.edit_window
    base = {
        "name": "Проверка",
        "inn": "7700000088",
        "rating": "1",
        "email": "form.probe@example.com",
    }
    base.update(values)
    for key, value in base.items():
        card.edits[key].setText(value)
    card.type_combo.setCurrentIndex(0)
    return card


@pytest.mark.parametrize("payload", PAYLOADS)
@pytest.mark.parametrize("field", ["name", "address", "director_name"])
def test_card_text_fields_store_payload_as_text(window, messages, payload, field):
    card = open_card(window, **{field: payload})
    card.save_button.click()
    assert messages.kinds() == ["Information"]
    saved = repository.get_partner(card.saved_partner_id)
    assert saved[field] == clean_text(payload)
    assert table_counts()["partners"] == 6
    assert tables_still_exist(get_dsn())


@pytest.mark.parametrize("payload", PAYLOADS)
@pytest.mark.parametrize("field", ["email", "phone", "inn", "rating"])
def test_card_format_fields_reject_the_payload_before_the_database(
    window, messages, payload, field
):
    card = open_card(window, **{field: payload})
    card.save_button.click()
    assert messages.kinds() == ["Error"]
    assert card.isVisible()
    assert table_counts()["partners"] == 5


@pytest.mark.parametrize("payload", PAYLOADS)
def test_main_window_search_field_is_safe(window, messages, payload):
    window.search_edit.setText(payload)
    window.reload()
    assert window.partner_list.count() == 0
    assert messages.messages == []
    window.search_edit.setText("")
    window.reload()
    assert window.partner_list.count() == 5


@pytest.mark.parametrize("payload", PAYLOADS)
def test_calculator_fields_reject_the_payload(window, messages, payload):
    window.calculator_button.click()
    calculator = window.calculator_window
    for edit in (calculator.quantity_edit, calculator.param_1_edit, calculator.param_2_edit):
        edit.setText(payload)
    calculator.calculate_button.click()
    assert messages.kinds() == ["Error"]
    assert calculator.result_label.text() == "—"
    assert table_counts()["partners"] == 5


# --- Импорт файлов ---------------------------------------------------------------------------


def test_import_stores_payloads_from_files_as_text(app_db, tmp_path):
    partners = tmp_path / "p.csv"
    products = tmp_path / "g.csv"
    sales = tmp_path / "s.csv"
    rows = ["Наименование;ИНН;Email;Адрес;Директор"]
    for index, payload in enumerate(PAYLOADS):
        escaped = payload.replace(chr(34), chr(34) * 2)
        rows.append(
            f'"ООО Тест {escaped}";77000000{index:02d};p{index}@example.com;"{escaped}";Иванов'
        )
    partners.write_text("\n".join(rows), encoding="utf-8")
    products.write_text("Название;Цена\nЛак;100\n", encoding="utf-8")
    sales.write_text("Партнёр;Продукция;Количество;Дата;Сумма\n", encoding="utf-8")
    report = run_import(partners, products, sales, dsn=app_db)
    assert report.datasets[0].rows_loaded == len(PAYLOADS)
    with connect(app_db) as connection:
        names = {row["name"] for row in connection.execute("SELECT name FROM partners")}
    assert names == {clean_text(f"Тест {payload}") for payload in PAYLOADS}
    assert tables_still_exist(app_db)


@pytest.mark.parametrize("code", ["68810", "59885"])
def test_import_of_the_course_files_leaves_every_table(app_db, code):
    run_source_set(code, dsn=app_db)
    assert tables_still_exist(app_db)


# --- Статический аудит кода ------------------------------------------------------------------


def test_every_sql_call_in_the_code_base_uses_a_constant_text():
    calls = audit_sql.audit()
    assert len(calls) >= 20
    unsafe = [(call.path, call.line, call.reason) for call in calls if not call.safe]
    assert unsafe == []


def test_audit_flags_string_building(tmp_path):
    source = tmp_path / "bad.py"
    source.write_text(
        "def run(connection, user_id):\n"
        '    connection.execute(f"SELECT * FROM partners WHERE partner_id = {user_id}")\n'
        '    connection.execute("SELECT * FROM partners WHERE partner_id = " + user_id)\n'
        '    connection.execute("SELECT %s".format(user_id))\n'
        '    connection.execute("SELECT * FROM partners WHERE partner_id = %s", (user_id,))\n'
    )
    calls = audit_sql.audit(tmp_path)
    assert [call.safe for call in calls] == [False, False, False, True]


def test_audit_document_lists_every_query_constant():
    document = (ROOT / "docs" / "sql-injection-audit.md").read_text(encoding="utf-8")
    for call in audit_sql.audit():
        assert f"`{call.constant}`" in document
        assert call.path in document


def comment_texts(path):
    with path.open("rb") as handle:
        for token in tokenize.tokenize(handle.readline):
            if token.type == tokenize.COMMENT:
                yield token.start[0], token.string.lstrip("#").strip()


def looks_like_code(text):
    if not text or text.startswith(("noqa", "type:", "pragma", "fmt:")):
        return False
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return False
    plain = all(
        isinstance(node, ast.Expr) and isinstance(node.value, ast.Name | ast.Constant)
        for node in tree.body
    )
    return not plain


def test_no_commented_out_code_in_the_repository():
    suspicious = []
    for folder in ("app", "scripts", "tests"):
        for path in (ROOT / folder).rglob("*.py"):
            for number, text in comment_texts(path):
                if looks_like_code(text):
                    suspicious.append(f"{path.relative_to(ROOT)}:{number}: {text}")
    assert suspicious == []


def test_audit_document_is_up_to_date_with_the_code():
    assert audit_sql.main.__module__ == "scripts.audit_sql"
    document = (ROOT / "docs" / "sql-injection-audit.md").read_text(encoding="utf-8")
    calls = audit_sql.audit()
    assert audit_sql.render_document(document, calls) == document
