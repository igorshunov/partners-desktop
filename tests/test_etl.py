"""ETL: правила очистки, сопоставление столбцов, чтение файлов и загрузка демо-данных."""

from datetime import date
from decimal import Decimal

import pytest

from app import etl
from app.db import connect
from app.etl import (
    DEMO_FILES,
    EtlError,
    assign_ids,
    clean_partners,
    clean_products,
    clean_sales,
    detect_delimiter,
    map_columns,
    parse_date,
    parse_price,
    parse_quantity,
    parse_source_id,
    read_table,
    run_import,
)
from app.validation import clean_text

TYPE_IDS = {"ооо": 1, "ип": 2, "зао": 3}


# --- Разбор значений ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-03-05", date(2026, 3, 5)),
        ("05.03.2026", date(2026, 3, 5)),
        ("5.3.2026", date(2026, 3, 5)),
        ("05/03/2026", date(2026, 3, 5)),
        ("05-03-2026", date(2026, 3, 5)),
        ("2026/03/05", date(2026, 3, 5)),
        ("2026.03.05", date(2026, 3, 5)),
        ("05.03.26", date(2026, 3, 5)),
        ("2026-03-05 14:20:00", date(2026, 3, 5)),
        ("2026-03-05T14:20", date(2026, 3, 5)),
        ("  5 марта 2026  ", date(2026, 3, 5)),
        ("12 дек. 2025 г.", date(2025, 12, 12)),
    ],
)
def test_dates_are_normalised(text, expected):
    assert parse_date(text) == expected
    assert parse_date(text).isoformat() == expected.isoformat()


@pytest.mark.parametrize(
    "text",
    ["", "вчера", "31.02.2026", "2026-13-01", "01.01.1800", "5 нечто 2026", "31 апреля 2026"],
)
def test_bad_dates_are_rejected(text):
    with pytest.raises(ValueError, match="дат"):
        parse_date(text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("650", Decimal("650.00")),
        ("1190.5", Decimal("1190.50")),
        ("1 250,50 руб.", Decimal("1250.50")),
        ("85,5 ₽", Decimal("85.50")),
        ("0", Decimal("0.00")),
        ("10.005", Decimal("10.01")),
    ],
)
def test_prices_are_parsed(text, expected):
    assert parse_price(text) == expected


@pytest.mark.parametrize("text", ["", "-50,00", "цена по запросу", "1.250,50", "1e5", "9" * 20])
def test_bad_prices_are_rejected(text):
    with pytest.raises(ValueError, match="цена"):
        parse_price(text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [("15", 15), (" 1 200 ", 1200), ("30.0", 30), ("12,0", 12), ("10 000", 10000)],
)
def test_quantities_are_parsed(text, expected):
    assert parse_quantity(text) == expected


@pytest.mark.parametrize("text", ["", "abc", "-20", "0", "2.5", "12,5", "99999999999"])
def test_bad_quantities_are_rejected(text):
    with pytest.raises(ValueError, match="количество"):
        parse_quantity(text)


def test_source_ids():
    assert parse_source_id("") is None
    assert parse_source_id(" 7 ") == 7
    assert parse_source_id("12.0") == 12
    for bad in ("abc", "-1", "0", "1.5", "99999999999"):
        with pytest.raises(ValueError, match="идентификатор"):
            parse_source_id(bad)


def test_text_is_trimmed_and_collapsed():
    assert clean_text("  Северный    путь \t") == "Северный путь"
    assert clean_text(None) == ""
    assert clean_text("a\x00b") == "ab"


# --- Чтение файлов --------------------------------------------------------------------------


def test_delimiter_is_detected_from_the_header():
    assert detect_delimiter("a;b;c\n1;2;3") == ";"
    assert detect_delimiter("a,b,c") == ","
    assert detect_delimiter("a\tb\tc") == "\t"
    assert detect_delimiter("a|b") == "|"
    assert detect_delimiter("single") == ","
    assert detect_delimiter("") == ","


def test_windows_1251_file_with_tabs(tmp_path):
    path = tmp_path / "old.txt"
    path.write_bytes("Наименование\tЦена\nЛак\t100\n\n  \t \nКраска\t200\n".encode("cp1251"))
    header, rows = read_table(path)
    assert header == ["Наименование", "Цена"]
    assert [row["Наименование"] for _, row in rows] == ["Лак", "Краска"]
    assert [line for line, _ in rows] == [2, 5]


def test_utf8_bom_and_short_rows(tmp_path):
    path = tmp_path / "bom.csv"
    path.write_bytes("﻿name,price,type\nЛак,100\n".encode())
    header, rows = read_table(path)
    assert header[0] == "name"
    assert rows[0][1] == {"name": "Лак", "price": "100", "type": ""}


def test_missing_and_empty_files_raise_etl_error(tmp_path):
    with pytest.raises(EtlError, match="не прочитан"):
        read_table(tmp_path / "nothing.csv")
    empty = tmp_path / "empty.csv"
    empty.write_text("")
    with pytest.raises(EtlError, match="пуст"):
        read_table(empty)


def test_columns_are_mapped_by_aliases_in_any_case_and_language():
    header = ["ИНН", "Наименование Партнера", "E-mail", "Тип_партнера", " РЕЙТИНГ "]
    mapping = map_columns(header, etl.PARTNER_COLUMNS, etl.REQUIRED_PARTNER_FIELDS, "x.csv")
    assert mapping["inn"] == "ИНН"
    assert mapping["email"] == "E-mail"
    assert mapping["partner_type"] == "Тип_партнера"
    assert mapping["rating"] == " РЕЙТИНГ "
    assert "phone" not in mapping


def test_missing_required_column_is_reported_with_the_found_headers():
    with pytest.raises(EtlError, match="не найдены столбцы.*inn.*Есть столбцы: name"):
        map_columns(["name", "type"], etl.PARTNER_COLUMNS, etl.REQUIRED_PARTNER_FIELDS, "x.csv")


# --- Очистка наборов ------------------------------------------------------------------------

PARTNER_MAP = {
    "source_id": "id",
    "partner_type": "type",
    "name": "name",
    "inn": "inn",
    "email": "email",
    "phone": "phone",
    "rating": "rating",
}


def partner_row(**overrides):
    row = {
        "id": "1",
        "type": "ООО",
        "name": " Вектор ",
        "inn": "5001234501",
        "email": "A@B.RU ",
        "phone": "8 (495) 100-20-01",
        "rating": "5",
    }
    row.update(overrides)
    return row


def test_partner_row_is_cleaned():
    result = clean_partners([(2, partner_row())], PARTNER_MAP, TYPE_IDS)
    assert result.rejected == []
    clean = result.rows[0]
    assert clean["name"] == "Вектор"
    assert clean["email"] == "a@b.ru"
    assert clean["phone"] == "+7 (495) 100-20-01"
    assert clean["partner_type_id"] == 1
    assert clean["source_id"] == 1


def test_partner_rows_with_defects_are_rejected_with_a_reason():
    rows = [
        (2, partner_row()),
        (3, partner_row(id="2", inn="5001234501", email="other@b.ru")),
        (4, partner_row(id="3", inn="5001234502", email="A@b.ru")),
        (5, partner_row(id="1", inn="5001234503", email="c@b.ru")),
        (6, partner_row(id="4", inn="12", email="d@b.ru")),
        (7, partner_row(id="5", type="Ltd", inn="5001234504", email="e@b.ru")),
        (8, partner_row(id="6", rating="-1", inn="5001234505", email="f@b.ru")),
        (9, partner_row(id="7", inn="5001234506", email="no-at.ru")),
    ]
    result = clean_partners(rows, PARTNER_MAP, TYPE_IDS)
    reasons = {rejected.line: rejected.reason for rejected in result.rejected}
    assert len(result.rows) == 1
    assert "ИНН 5001234501 уже есть в строке 2" in reasons[3]
    assert "email a@b.ru уже есть в строке 2" in reasons[4]
    assert "id 1 уже есть в строке 2" in reasons[5]
    assert "10 цифр" in reasons[6]
    assert "неизвестный тип партнёра «Ltd»" in reasons[7]
    assert "отрицательным" in reasons[8]
    assert "Email" in reasons[9]


def test_partner_without_optional_columns_gets_defaults():
    mapping = {"partner_type": "type", "name": "name", "inn": "inn", "email": "email"}
    row = {"type": "ип", "name": "Орлов", "inn": "164401234503", "email": "o@o.ru"}
    result = clean_partners([(2, row)], mapping, TYPE_IDS)
    assert result.rows[0]["rating"] == 0
    assert result.rows[0]["source_id"] is None
    assert result.rows[0]["phone"] is None


def test_partner_type_aliases_are_resolved():
    row = partner_row(type="Общество с ограниченной ответственностью")
    result = clean_partners([(2, row)], PARTNER_MAP, TYPE_IDS)
    assert result.rows[0]["partner_type_id"] == 1


PRODUCT_MAP = {"source_id": "id", "name": "name", "price": "price", "product_type": "type"}


def test_product_rows_are_cleaned_and_deduplicated():
    rows = [
        (2, {"id": "1", "name": " Лак ", "price": "1 250,50 руб.", "type": ""}),
        (3, {"id": "2", "name": "ЛАК", "price": "10", "type": ""}),
        (4, {"id": "1", "name": "Краска", "price": "10", "type": ""}),
        (5, {"id": "3", "name": "Клей", "price": "-1", "type": ""}),
        (6, {"id": "4", "name": "", "price": "1", "type": ""}),
        (7, {"id": "5", "name": "Грунт", "price": "5", "type": "ооо"}),
        (8, {"id": "6", "name": "Мел", "price": "5", "type": "нет такого"}),
    ]
    result = clean_products(rows, PRODUCT_MAP, TYPE_IDS)
    assert [row["name"] for row in result.rows] == ["Лак", "Грунт"]
    assert result.rows[0]["price"] == Decimal("1250.50")
    assert result.rows[1]["product_type_id"] == 1
    assert len(result.rejected) == 5


SALES_MAP = {
    "partner_ref": "partner_id",
    "product_ref": "product_id",
    "quantity": "quantity",
    "sale_date": "sale_date",
}


def make_sales(rows):
    partners = [{"partner_id": 1, "inn": "5001234501"}, {"partner_id": 2, "inn": "7802345602"}]
    products = [{"product_id": 1, "name": "Лак"}, {"product_id": 2, "name": "Клей"}]
    prepared = [
        (
            line,
            {"partner_id": p, "product_id": g, "quantity": q, "sale_date": d},
        )
        for line, (p, g, q, d) in enumerate(rows, start=2)
    ]
    return clean_sales(prepared, SALES_MAP, partners, products)


def test_sales_rows_reference_partners_by_id_or_inn_and_products_by_id_or_name():
    result = make_sales(
        [
            (" 1 ", "2", "1 200", "05.03.2026"),
            ("7802345602", "лак ", "5", "2026-03-06"),
        ]
    )
    assert result.rejected == []
    assert result.rows[0] == {
        "partner_id": 1,
        "product_id": 2,
        "quantity": 1200,
        "sale_date": date(2026, 3, 5),
    }
    assert result.rows[1]["partner_id"] == 2
    assert result.rows[1]["product_id"] == 1


def test_sales_rows_with_defects_are_rejected():
    result = make_sales(
        [
            ("1", "1", "10", "2026-01-01"),
            ("1", "1", "10", "01.01.2026"),
            ("999", "1", "10", "2026-01-01"),
            ("1", "77", "10", "2026-01-01"),
            ("1", "1", "abc", "2026-01-01"),
            ("1", "1", "10", "31.02.2026"),
        ]
    )
    reasons = [rejected.reason for rejected in result.rejected]
    assert len(result.rows) == 1
    assert "полный дубликат строки 2" in reasons[0]
    assert "партнёр «999» не найден" in reasons[1]
    assert "продукт «77» не найден" in reasons[2]
    assert "количество" in reasons[3]
    assert "дата" in reasons[4]


def test_ids_are_assigned_after_the_largest_used():
    rows = [{"source_id": 5}, {"source_id": None}, {"source_id": None}]
    assign_ids(rows, "partner_id", 3)
    assert [row["partner_id"] for row in rows] == [5, 6, 7]


# --- Загрузка демонстрационных файлов -------------------------------------------------------


def database_counts(dsn):
    with connect(dsn) as connection:
        return {
            table: connection.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]  # noqa: S608
            for table in ("partners", "products", "sales_history")
        }


def test_demo_files_are_cleaned_and_loaded(demo_db):
    assert database_counts(demo_db) == {"partners": 12, "products": 11, "sales_history": 63}


def test_import_report_matches_the_database(app_db):
    report = run_import(
        DEMO_FILES["partners"], DEMO_FILES["products"], DEMO_FILES["sales"], dsn=app_db
    )
    summary = {
        dataset.name: (dataset.rows_read, dataset.rows_loaded, len(dataset.rejected))
        for dataset in report.datasets
    }
    assert summary == {
        "partners": (20, 12, 8),
        "products": (16, 11, 5),
        "sales_history": (73, 63, 10),
    }
    text = report.format()
    assert "прочитано строк:   73" in text
    assert "строка 50: партнёр «999» не найден" in text
    counts = database_counts(app_db)
    assert [d.rows_in_database for d in report.datasets] == list(counts.values())


def test_cleaning_results_are_visible_in_the_database(demo_db):
    with connect(demo_db) as connection:
        partner = connection.execute("SELECT * FROM partners WHERE partner_id = 5").fetchone()
        product = connection.execute("SELECT * FROM products WHERE product_id = 14").fetchone()
        dates = connection.execute("SELECT MIN(sale_date) AS first FROM sales_history").fetchone()
        broken = connection.execute(
            "SELECT COUNT(*) AS n FROM sales_history s "
            "LEFT JOIN partners p USING (partner_id) WHERE p.partner_id IS NULL"
        ).fetchone()
    assert partner["email"] == "okna@ural.example.com"
    assert partner["phone"] == "+7 (912) 345-60-05"
    assert partner["name"] == "Уральские окна"
    assert product["price"] == Decimal("1250.50")
    assert isinstance(dates["first"], date)
    assert broken["n"] == 0


def test_sequences_continue_after_import(demo_db):
    with connect(demo_db) as connection:
        new_id = connection.execute(
            "INSERT INTO partners (partner_type_id, name, inn, email) "
            "VALUES (1, 'Новый', '7700000001', 'new@example.com') RETURNING partner_id"
        ).fetchone()["partner_id"]
        connection.commit()
    assert new_id == 13


def test_repeated_import_is_refused_and_leaves_data_untouched(demo_db):
    with pytest.raises(EtlError, match="Импорт отменён, база не изменена"):
        run_import(DEMO_FILES["partners"], DEMO_FILES["products"], DEMO_FILES["sales"], dsn=demo_db)
    assert database_counts(demo_db) == {"partners": 12, "products": 11, "sales_history": 63}


def test_replace_flag_reloads_the_tables(demo_db):
    run_import(
        DEMO_FILES["partners"],
        DEMO_FILES["products"],
        DEMO_FILES["sales"],
        replace=True,
        dsn=demo_db,
    )
    assert database_counts(demo_db) == {"partners": 12, "products": 11, "sales_history": 63}


def test_files_without_ids_get_generated_ids_and_inn_references(app_db, tmp_path):
    partners = tmp_path / "p.csv"
    products = tmp_path / "g.csv"
    sales = tmp_path / "s.csv"
    partners.write_text(
        "Тип;Наименование;ИНН;Email\nООО;Альфа;7700000010;a@example.com\n"
        "ИП;Бета;770000000011;b@example.com\n",
        encoding="utf-8",
    )
    products.write_text("Название\tЦена\nЛак\t100\nКраска\t200\n", encoding="utf-8")
    sales.write_text(
        "Партнёр,Продукция,Количество,Дата\n7700000010,Лак,5,01.02.2026\n"
        "770000000011,краска,7,2026-02-03\n",
        encoding="utf-8",
    )
    report = run_import(partners, products, sales, dsn=app_db)
    assert [dataset.rows_loaded for dataset in report.datasets] == [2, 2, 2]
    with connect(app_db) as connection:
        total = connection.execute("SELECT SUM(quantity) AS n FROM sales_history").fetchone()["n"]
    assert total == 12


def test_unknown_columns_stop_the_import_before_any_change(app_db, tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("foo,bar\n1,2\n", encoding="utf-8")
    with pytest.raises(EtlError, match="не найдены столбцы"):
        run_import(bad, DEMO_FILES["products"], DEMO_FILES["sales"], dsn=app_db)
    assert database_counts(app_db) == {"partners": 0, "products": 0, "sales_history": 0}


def test_rejected_rows_are_written_to_the_log(app_db, isolated_log):
    run_import(DEMO_FILES["partners"], DEMO_FILES["products"], DEMO_FILES["sales"], dsn=app_db)
    log_text = isolated_log.read_text(encoding="utf-8")
    assert "Импорт, таблица sales_history, строка 50 отклонена" in log_text
    assert "Импорт, таблица partners: прочитано 20, загружено 12, отклонено 8" in log_text


# --- Командная строка -----------------------------------------------------------------------


def test_cli_demo_run_prints_the_report(app_db, monkeypatch, capsys):
    monkeypatch.setattr(etl, "setup_logging", lambda **_: None)
    assert etl.main(["--demo", "--dsn", app_db]) == 0
    assert "Таблица sales_history" in capsys.readouterr().out


def test_cli_reports_errors_without_a_traceback(app_db, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(etl, "setup_logging", lambda **_: None)
    missing = str(tmp_path / "none.csv")
    code = etl.main(
        ["--partners", missing, "--products", missing, "--sales", missing, "--dsn", app_db]
    )
    assert code == 1
    assert "Ошибка импорта" in capsys.readouterr().err


def test_cli_requires_files_or_demo():
    with pytest.raises(SystemExit) as stopped:
        etl.main([])
    assert stopped.value.code == 2


def test_cli_reports_unavailable_database(monkeypatch, capsys):
    monkeypatch.setattr(etl, "setup_logging", lambda **_: None)
    code = etl.main(["--demo", "--dsn", "postgresql://partners@127.0.0.1:1/partners"])
    assert code == 1
    assert "Не удалось подключиться" in capsys.readouterr().err


def test_file_in_an_unknown_encoding_is_refused(tmp_path):
    path = tmp_path / "broken.csv"
    path.write_bytes(b"\x98\x98\x98")
    with pytest.raises(EtlError, match="кодировку"):
        read_table(path)
