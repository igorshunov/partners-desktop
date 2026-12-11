"""ETL на настоящих файлах курса: каждая аномалия проверяется строкой из файла.

Файлы заданий 68810 (partners_raw.csv, products_raw.csv, sales_history_raw.csv) и 59885
(import_partners.csv, import_sales.txt) лежат в data/. Правила, для которых в файлах нет
строк (например, дубликаты), проверяются на копиях настоящих строк.
"""

import hashlib
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app import etl
from app.db import connect
from app.etl import (
    SOURCE_SETS,
    EtlError,
    Table,
    assign_ids,
    clean_files,
    detect_delimiter,
    fix_latin_initials,
    map_columns,
    parse_date,
    parse_import_rating,
    parse_money,
    parse_quantity,
    parse_source_id,
    read_table,
    run_import,
    run_source_set,
    split_partner_name,
    strip_quotes,
)
from app.validation import clean_text

# Названия типов партнёров из db/seed_reference.sql: ЗАО, ООО, ИП, ОАО, ПАО, АО, ТК
TYPE_IDS = {"зао": 1, "ооо": 2, "ип": 3, "оао": 4, "пао": 5, "ао": 6, "тк": 7}
SET_B = SOURCE_SETS["68810"]
SET_A = SOURCE_SETS["59885"]
SHA256 = {
    SET_A.partners: "14012f6246528fc4807a9d6088a33517547ad3876b5c2a38424e5ead529d5c81",
    SET_A.sales: "f2fd73621daaac9fbe32902b3e7eb4fcfe5315a409c6bdeddf061f69ac5b5756",
    SET_B.partners: "2969e40a2b1819bf49a3807e7d12cb66f9761cea5ca23929174072ca9f7ca120",
    SET_B.products: "e8f43b5b626de589faec24c01f59d06f4ea40338517338d61fba588bd815a88f",
    SET_B.sales: "126dc67dba4dd24cad7634ef66aaea5d5265cbe65e7a5103debdc630c3aa1eb0",
}
LATIN_INITIALS_NAME = "Петров A.B."


def cleaned(source):
    """Очистка файлов набора без базы данных: три набора строк (партнёры, продукция, продажи)."""
    report = clean_files(source.partners, source.products, source.sales, TYPE_IDS)
    return report.datasets


def write_file(folder: Path, name: str, text: str, encoding: str = "utf-8") -> Path:
    path = folder / name
    path.write_bytes(text.encode(encoding))
    return path


# --- Файлы курса лежат в репозитории без изменений ------------------------------------------


@pytest.mark.parametrize("path", sorted(SHA256), ids=lambda path: path.name)
def test_course_files_are_stored_byte_for_byte(path):
    assert hashlib.sha256(path.read_bytes()).hexdigest() == SHA256[path]


def test_products_file_is_not_utf8_and_is_read_as_windows_1251():
    with pytest.raises(UnicodeDecodeError):
        SET_B.products.read_bytes().decode("utf-8")
    table = read_table(SET_B.products)
    assert table.encoding.startswith("Windows-1251")
    assert table.header == ["product_id", "product_name", "price"]
    assert [row["product_name"] for _, row in table.rows] == [
        " Ноутбук Pro ",
        " Смартфон X ",
        'Монитор 27"',
    ]


def test_sales_of_import_set_are_tab_separated_with_product_names():
    table = read_table(SET_A.sales)
    assert table.delimiter == "\t"
    assert table.encoding == "UTF-8"
    assert table.header[2] == "product_name"
    assert table.rows[1][1]["sale_date"] == "15.03.2026"
    assert table.rows[0][1]["product_name"] == 'Стиральный порошок "Альфа"'


def test_stray_quote_in_a_product_name_is_kept_as_inches():
    table = read_table(SET_B.products)
    assert table.rows[2][1] == {
        "product_id": "103",
        "product_name": 'Монитор 27"',
        "price": "18200.0",
    }


# --- Задание 68810: партнёры ----------------------------------------------------------------


def test_partner_names_are_split_into_type_and_name_without_quotes_and_dots():
    partners = cleaned(SET_B)[0]
    assert partners.rejected == []
    names = {row["source_id"]: (row["partner_type_id"], row["name"]) for row in partners.rows}
    assert names == {
        1: (TYPE_IDS["ооо"], "Вектор"),
        2: (TYPE_IDS["ип"], "Петров А.В."),
        3: (TYPE_IDS["ао"], "Технолоджис"),
        4: (TYPE_IDS["ооо"], "Альфа"),
        5: (TYPE_IDS["ип"], "Сидоров И.И."),
    }


def test_latin_initials_in_the_real_file_are_replaced_by_russian_letters():
    raw_name = read_table(SET_B.partners).rows[1][1]["partner_name"]
    assert raw_name.endswith("A.B.")
    assert raw_name.isascii() is False
    assert "A.B." in raw_name
    fixed = cleaned(SET_B)[0].rows[1]["name"]
    assert fixed == "Петров А.В."
    assert "A" not in fixed
    assert "B" not in fixed


def test_emails_lose_the_spaces_around_them():
    partners = cleaned(SET_B)[0]
    assert [row["email"] for row in partners.rows] == [
        "vector@mail.ru",
        "petrov@yandex.ru",
        "info@techno.ru",
        "alpha@gmail.com",
        "sidorov@llc.ru",
    ]


def test_whitespace_cells_are_counted_and_the_missing_columns_are_reported():
    partners = cleaned(SET_B)[0]
    assert partners.trimmed_cells == 6
    assert partners.notes == [
        "в файле нет столбцов: директор, телефон, адрес, рейтинг; поля остаются пустыми, "
        "рейтинг равен 0"
    ]
    assert {row["rating"] for row in partners.rows} == {0}
    assert {row["phone"] for row in partners.rows} == {None}
    assert not [text for _, text in partners.fixes if "рейтинг" in text]
    reasons = " ".join(text for _, text in partners.fixes)
    assert "убраны точки перед названием" in reasons
    assert "убраны кавычки" in reasons
    assert "латинские буквы в инициалах заменены русскими" in reasons


# --- Задание 68810: продукция и продажи -----------------------------------------------------


def test_products_are_decoded_trimmed_and_priced_as_decimal():
    products = cleaned(SET_B)[1]
    assert products.rejected == []
    assert products.trimmed_cells == 2
    assert [(row["source_id"], row["name"], row["price"]) for row in products.rows] == [
        (101, "Ноутбук Pro", Decimal("75000.00")),
        (102, "Смартфон X", Decimal("45000.50")),
        (103, 'Монитор 27"', Decimal("18200.00")),
    ]


def test_sale_dates_in_every_format_of_the_file_become_iso_dates():
    sales = cleaned(SET_B)[2]
    assert sales.date_formats == Counter(
        {
            "ДД.ММ.ГГГГ": 1,
            "ГГГГ/ММ/ДД": 1,
            "ГГГГ-ММ-ДД": 2,
            "ДД-ММ-ГГГГ": 1,
            "ГГГГ.ММ.ДД": 1,
        }
    )
    assert [(row["source_id"], row["sale_date"]) for row in sales.rows] == [
        (1001, date(2023, 10, 25)),
        (1002, date(2023, 10, 26)),
        (1004, date(2023, 10, 28)),
        (1005, date(2023, 10, 29)),
        (1006, date(2023, 10, 30)),
    ]
    assert sales.trimmed_cells == 1


def test_the_sale_of_a_missing_partner_is_rejected():
    sales = cleaned(SET_B)[2]
    assert sales.rows_read == 6
    assert len(sales.rows) == 5
    assert [(rejected.line, rejected.raw["sale_id"]) for rejected in sales.rejected] == [
        (4, "1003")
    ]
    assert "партнёр «999» не найден" in sales.rejected[0].reason


def test_amounts_in_the_file_equal_quantity_times_price():
    sales = cleaned(SET_B)[2]
    assert sales.fixes == []
    assert [row["amount"] for row in sales.rows] == [
        Decimal("150000.00"),
        Decimal("45000.50"),
        Decimal("182000.00"),
        Decimal("135001.50"),
        Decimal("18200.00"),
    ]


# --- Задание 59885 --------------------------------------------------------------------------


def test_import_partners_rating_is_rounded_and_empty_rating_becomes_zero():
    partners = cleaned(SET_A)[0]
    assert [(row["source_id"], row["rating"]) for row in partners.rows] == [(1, 5), (2, 4), (3, 0)]
    texts = [text for _, text in partners.fixes]
    assert "рейтинг 4.8 округлён до целого 5" in texts
    assert "рейтинг 4.2 округлён до целого 4" in texts
    assert "рейтинг не указан, записан 0" in texts


def test_import_partners_names_phones_and_types():
    partners = cleaned(SET_A)[0]
    assert [(row["partner_type_id"], row["name"]) for row in partners.rows] == [
        (TYPE_IDS["ооо"], "Логистик-Экспресс"),
        (TYPE_IDS["ип"], "Петров А.В."),
        (TYPE_IDS["тк"], "Быстрый Путь"),
    ]
    assert [row["phone"] for row in partners.rows] == [
        "+7 999 111 22 33",
        None,
        "+7 812 555 44 33",
    ]
    assert partners.trimmed_cells == 2
    assert partners.notes == [
        "в файле нет столбцов: директор, адрес; поля остаются пустыми, рейтинг равен 0"
    ]


def test_import_products_are_built_from_product_names_in_the_sales_file():
    products = cleaned(SET_A)[1]
    assert products.rows_read == 3
    assert [(row["source_id"], row["name"], row["price"]) for row in products.rows] == [
        (None, 'Стиральный порошок "Альфа"', Decimal("500.00")),
        (None, 'Мыло жидкое "Стандарт"', Decimal("90.00")),
        (None, "Кондиционер для белья", Decimal("350.00")),
    ]
    assert [row["product_id"] for row in products.rows] == [1, 2, 3]


def test_import_sales_reject_the_missing_partner_and_report_the_odd_amount():
    sales = cleaned(SET_A)[2]
    assert sales.rows_read == 5
    assert [row["source_id"] for row in sales.rows] == [101, 102, 103, 105]
    assert [(rejected.line, rejected.raw["sale_id"]) for rejected in sales.rejected] == [(5, "104")]
    assert "партнёр «4» не найден" in sales.rejected[0].reason
    assert sales.date_formats == Counter({"ГГГГ-ММ-ДД": 4, "ДД.ММ.ГГГГ": 1})
    assert sales.fixes == [
        (3, "сумма 18000.50 не равна количество × цена = 18000.00; записана из файла")
    ]


def test_the_two_sets_use_the_same_inn_for_different_partners():
    set_a = cleaned(SET_A)[0].rows[0]
    set_b = cleaned(SET_B)[0].rows[0]
    assert set_a["inn"] == set_b["inn"] == "7701234567"
    assert set_a["name"] != set_b["name"]


# --- Разбор значений ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected", "label"),
    [
        ("2023-10-27", date(2023, 10, 27), "ГГГГ-ММ-ДД"),
        (" 2023-10-30 ", date(2023, 10, 30), "ГГГГ-ММ-ДД"),
        ("25.10.2023", date(2023, 10, 25), "ДД.ММ.ГГГГ"),
        ("5.3.2026", date(2026, 3, 5), "ДД.ММ.ГГГГ"),
        ("05/03/2026", date(2026, 3, 5), "ДД/ММ/ГГГГ"),
        ("28-10-2023", date(2023, 10, 28), "ДД-ММ-ГГГГ"),
        ("2023/10/26", date(2023, 10, 26), "ГГГГ/ММ/ДД"),
        ("2023.10.29", date(2023, 10, 29), "ГГГГ.ММ.ДД"),
    ],
)
def test_dates_are_normalised(text, expected, label):
    assert parse_date(text) == (expected, label)
    assert parse_date(text)[0].isoformat() == expected.isoformat()


@pytest.mark.parametrize("text", ["", "вчера", "31.02.2023", "2023-13-01", "5 марта 2026"])
def test_bad_dates_are_rejected(text):
    with pytest.raises(ValueError, match="дат"):
        parse_date(text)


def test_a_date_outside_the_allowed_range_is_rejected():
    with pytest.raises(ValueError, match="вне допустимого диапазона"):
        parse_date("01.01.1800")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("75000.0", Decimal("75000.00")),
        ("45000.5", Decimal("45000.50")),
        ("1 250,50", Decimal("1250.50")),
        ("0", Decimal("0.00")),
        ("10.005", Decimal("10.01")),
    ],
)
def test_money_is_parsed(text, expected):
    assert parse_money(text, "цена") == expected


@pytest.mark.parametrize("text", ["", "-50,00", "по запросу", "1.250,50", "1e5", "9" * 20])
def test_bad_money_is_rejected(text):
    with pytest.raises(ValueError, match="цена"):
        parse_money(text, "цена")


@pytest.mark.parametrize(
    ("text", "expected"),
    [("15", 15), (" 1 200 ", 1200), ("30.0", 30), ("12,0", 12), ("10 000", 10000)],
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


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("4.8", (5, "рейтинг 4.8 округлён до целого 5")),
        ("4,2", (4, "рейтинг 4,2 округлён до целого 4")),
        ("4.5", (5, "рейтинг 4.5 округлён до целого 5")),
        ("7", (7, None)),
        ("0", (0, None)),
        ("5.0", (5, None)),
        ("", (0, "рейтинг не указан, записан 0")),
        ("  ", (0, "рейтинг не указан, записан 0")),
    ],
)
def test_import_rating(text, expected):
    assert parse_import_rating(text) == expected


@pytest.mark.parametrize("text", ["высокий", "-1", "-0.5", "99999999999"])
def test_bad_import_rating_is_rejected(text):
    with pytest.raises(ValueError, match="рейтинг"):
        parse_import_rating(text)


def test_text_is_trimmed_and_collapsed():
    assert clean_text("  Северный    путь \t") == "Северный путь"
    assert clean_text(None) == ""
    assert clean_text("a\x00b") == "ab"


def test_quotes_around_a_name_are_removed_only_when_they_are_a_pair():
    assert strip_quotes('"Вектор"') == "Вектор"
    assert strip_quotes("«Вектор»") == "Вектор"
    assert strip_quotes("Вектор") == "Вектор"
    assert strip_quotes('"Вектор') == '"Вектор'
    assert strip_quotes('"') == '"'


def test_latin_lookalikes_are_replaced_only_in_initials_of_a_russian_text():
    assert fix_latin_initials(LATIN_INITIALS_NAME) == "Петров А.В."
    assert fix_latin_initials("Smith A.B.") == "Smith A.B."
    assert fix_latin_initials("Петров И.И.") == "Петров И.И."
    assert fix_latin_initials("Pro Max") == "Pro Max"


def test_split_partner_name_needs_a_legal_form_from_the_reference_list():
    assert split_partner_name('ООО "Вектор"', TYPE_IDS) == (2, "Вектор", ["убраны кавычки"])
    assert split_partner_name("ип Иванов И.И.", TYPE_IDS) == (3, "Иванов И.И.", [])
    with pytest.raises(ValueError, match="нет организационно-правовой формы"):
        split_partner_name('Вектор "ООО"', TYPE_IDS)


# --- Чтение файлов --------------------------------------------------------------------------


def test_delimiter_is_detected_from_the_header():
    assert detect_delimiter("a;b;c\n1;2;3") == ";"
    assert detect_delimiter("a,b,c") == ","
    assert detect_delimiter("a\tb\tc") == "\t"
    assert detect_delimiter("a|b") == "|"
    assert detect_delimiter("single") == ","
    assert detect_delimiter("") == ","


def test_windows_1251_file_with_tabs_and_empty_lines(tmp_path):
    path = write_file(
        tmp_path, "old.txt", "Наименование\tЦена\nЛак\t100\n\n  \t \nКраска\t200\n", "cp1251"
    )
    table = read_table(path)
    assert table.header == ["Наименование", "Цена"]
    assert [row["Наименование"] for _, row in table.rows] == ["Лак", "Краска"]
    assert [line for line, _ in table.rows] == [2, 5]


def test_utf8_bom_and_short_rows(tmp_path):
    path = write_file(tmp_path, "bom.csv", "﻿name,price,type\nЛак,100\n")
    table = read_table(path)
    assert table.header[0] == "name"
    assert table.rows[0][1] == {"name": "Лак", "price": "100", "type": ""}


def test_missing_and_empty_files_raise_etl_error(tmp_path):
    with pytest.raises(EtlError, match="не прочитан"):
        read_table(tmp_path / "nothing.csv")
    empty = tmp_path / "empty.csv"
    empty.write_text("")
    with pytest.raises(EtlError, match="пуст"):
        read_table(empty)


def test_file_in_an_unknown_encoding_is_refused(tmp_path):
    path = tmp_path / "broken.csv"
    path.write_bytes(b"\x98\x98\x98")
    with pytest.raises(EtlError, match="кодировку"):
        read_table(path)


def test_columns_are_mapped_by_aliases_in_any_case_and_language():
    header = ["ИНН", "Наименование Партнера", "E-mail", " РЕЙТИНГ "]
    table = Table(Path("x.csv"), header, [], "UTF-8", ",", 0)
    mapping = map_columns(table, etl.PARTNER_COLUMNS, etl.REQUIRED_PARTNER_FIELDS)
    assert mapping["inn"] == "ИНН"
    assert mapping["name"] == "Наименование Партнера"
    assert mapping["email"] == "E-mail"
    assert mapping["rating"] == " РЕЙТИНГ "
    assert "phone" not in mapping


def test_real_headers_are_mapped():
    partners = read_table(SET_A.partners)
    mapping = map_columns(partners, etl.PARTNER_COLUMNS, etl.REQUIRED_PARTNER_FIELDS)
    assert mapping["name"] == "company_name"
    assert mapping["email"] == "contact_email"
    sales = read_table(SET_A.sales)
    mapping = map_columns(sales, etl.SALES_COLUMNS, etl.REQUIRED_SALES_FIELDS)
    assert mapping["product_ref"] == "product_name"
    assert mapping["amount"] == "total_amount"
    assert mapping["source_id"] == "sale_id"


def test_missing_required_column_is_reported_with_the_found_headers():
    table = Table(Path("x.csv"), ["name", "type"], [], "UTF-8", ",", 0)
    with pytest.raises(EtlError, match="не найдены столбцы.*inn.*Есть столбцы: name"):
        map_columns(table, etl.PARTNER_COLUMNS, etl.REQUIRED_PARTNER_FIELDS)


def test_ids_are_assigned_after_the_largest_used():
    rows = [{"source_id": 5}, {"source_id": None}, {"source_id": None}]
    assign_ids(rows, "partner_id", 3)
    assert [row["partner_id"] for row in rows] == [5, 6, 7]


# --- Правила очистки на копиях настоящих строк ----------------------------------------------


def real_text(path):
    return path.read_bytes().decode("utf-8")


def clean_copy(tmp_path, partners=None, products=None, sales=None):
    """Очистка набора 68810, в котором один из файлов заменён изменённой копией."""
    folder = tmp_path / "copy"
    folder.mkdir(exist_ok=True)
    partner_text = partners if partners is not None else real_text(SET_B.partners)
    sales_text = sales if sales is not None else real_text(SET_B.sales)
    products_bytes = (
        products.encode("cp1251") if products is not None else SET_B.products.read_bytes()
    )
    partners_path = write_file(folder, "partners.csv", partner_text)
    products_path = folder / "products.csv"
    products_path.write_bytes(products_bytes)
    sales_path = write_file(folder, "sales.csv", sales_text)
    return clean_files(partners_path, products_path, sales_path, TYPE_IDS).datasets


def test_duplicate_partners_are_rejected_with_the_number_of_the_first_row(tmp_path):
    extra = (
        '6," ООО ""Вектор"" ",7701234567,other@mail.ru\r\n'
        '7,ООО "Другой",7709999999, vector@mail.ru\r\n'
        '2,ООО "Третий",7708888888,third@mail.ru\r\n'
    )
    partners = clean_copy(tmp_path, partners=real_text(SET_B.partners) + extra)[0]
    assert len(partners.rows) == 5
    reasons = {rejected.line: rejected.reason for rejected in partners.rejected}
    assert "ИНН 7701234567 уже есть в строке 2" in reasons[7]
    assert "email vector@mail.ru уже есть в строке 2" in reasons[8]
    assert "id 2 уже есть в строке 3" in reasons[9]


def test_partner_rows_with_other_defects_are_rejected_with_a_reason(tmp_path):
    extra = (
        "6,Ltd Альфа,7701111111,a@mail.ru\r\n"
        '7,ООО "Короткий",12,b@mail.ru\r\n'
        '8,ООО "Без почты",7702222222,no-at.ru\r\n'
        '9,ООО "",7703333333,c@mail.ru\r\n'
        "x,ООО Икс,7704444444,d@mail.ru\r\n"
    )
    partners = clean_copy(tmp_path, partners=real_text(SET_B.partners) + extra)[0]
    reasons = [rejected.reason for rejected in partners.rejected]
    assert len(partners.rows) == 5
    assert "нет организационно-правовой формы" in reasons[0]
    assert "10 цифр" in reasons[1]
    assert "Email" in reasons[2]
    assert "не заполнено" in reasons[3]
    assert "идентификатор" in reasons[4]


def test_duplicate_and_bad_products_are_rejected(tmp_path):
    text = (
        "product_id,product_name,price\r\n"
        "101,Лак,100\r\n"
        "102,ЛАК,10\r\n"
        "101,Краска,10\r\n"
        "103,Клей,-1\r\n"
        "104,,1\r\n"
        "105,Грунт,по запросу\r\n"
    )
    products = clean_copy(tmp_path, products=text)[1]
    assert [row["name"] for row in products.rows] == ["Лак"]
    reasons = [rejected.reason for rejected in products.rejected]
    assert "продукт «ЛАК» уже есть в строке 2" in reasons[0]
    assert "id 101 уже есть в строке 2" in reasons[1]
    assert "цена" in reasons[2]
    assert "не заполнено" in reasons[3]
    assert "цена" in reasons[4]


def test_repeated_sales_and_other_defects_are_rejected(tmp_path):
    extra = (
        "1007,1,101,01.11.2023,2,150000.0\r\n"
        "1008,1,101,2023-11-01,2,150000.0\r\n"
        "1001,2,102,2023-11-02,1,45000.5\r\n"
        "1009,1,777,2023-11-03,1,1.0\r\n"
        "1010,1,101,2023-11-04,abc,1.0\r\n"
        "1011,1,101,31.02.2023,1,1.0\r\n"
        "1012,1,101,2023-11-05,1,много\r\n"
        "1013,7802345678,Ноутбук Pro,2023-11-06,1,75000\r\n"
    )
    sales = clean_copy(tmp_path, sales=real_text(SET_B.sales) + extra)[2]
    reasons = {rejected.raw["sale_id"]: rejected.reason for rejected in sales.rejected}
    assert "полный дубликат строки 8" in reasons["1008"]
    assert "номер продажи 1001 уже есть в строке 2" in reasons["1001"]
    assert "продукт «777» не найден" in reasons["1009"]
    assert "количество" in reasons["1010"]
    assert "дата" in reasons["1011"]
    assert "сумма" in reasons["1012"]
    assert sorted(row["source_id"] for row in sales.rows) == [
        1001,
        1002,
        1004,
        1005,
        1006,
        1007,
        1013,
    ]


def test_derived_products_skip_blank_repeated_and_unreadable_rows(tmp_path):
    text = (
        "sale_id\tpartner_id\tproduct_name\tsale_date\tquantity\ttotal_amount\n"
        "1\t1\t2\t2026-03-01\t2\t100\n"
        "2\t1\t\t2026-03-01\t2\t100\n"
        "3\t1\t1\t2026-03-02\t4\t400\n"
        "4\t1\t2\t2026-03-03\t4\t200\n"
        "5\t1\tПлохой\t2026-03-03\t0\t100\n"
        "6\t1\tТоже плохой\t2026-03-03\t1\tн/д\n"
    )
    sales_path = write_file(tmp_path, "sales.txt", text)
    report = clean_files(SET_A.partners, None, sales_path, TYPE_IDS)
    products, sales = report.datasets[1], report.datasets[2]
    # Продукты названы «2» и «1»: по названию они не путаются с номерами 1 и 2.
    assert [(row["name"], row["price"]) for row in products.rows] == [
        ("2", Decimal("50.00")),
        ("1", Decimal("100.00")),
    ]
    assert products.rows_read == 2
    assert [(row["source_id"], row["product_id"]) for row in sales.rows] == [(1, 1), (3, 2), (4, 1)]
    assert len(sales.rejected) == 3


# --- Загрузка в базу ------------------------------------------------------------------------


def database_counts(dsn):
    with connect(dsn) as connection:
        return {
            table: connection.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]  # noqa: S608
            for table in ("partners", "products", "sales_history")
        }


def test_task_68810_files_are_loaded(real_db):
    assert database_counts(real_db) == {"partners": 5, "products": 3, "sales_history": 5}


def test_task_59885_files_are_loaded(import_db):
    assert database_counts(import_db) == {"partners": 3, "products": 3, "sales_history": 4}


def test_import_report_matches_the_database(app_db):
    report = run_source_set("68810", dsn=app_db)
    summary = {
        dataset.name: (dataset.rows_read, dataset.rows_loaded, len(dataset.rejected))
        for dataset in report.datasets
    }
    assert summary == {"partners": (5, 5, 0), "products": (3, 3, 0), "sales_history": (6, 5, 1)}
    text = report.format()
    assert "кодировка файла: Windows-1251" in text
    assert "строка 4: партнёр «999» не найден" in text
    assert "форматы в файле:" in text
    assert [d.rows_in_database for d in report.datasets] == list(database_counts(app_db).values())


def test_cleaned_values_are_visible_in_the_database(real_db):
    with connect(real_db) as connection:
        partner = connection.execute(
            "SELECT p.*, t.name AS type_name FROM partners AS p "
            "JOIN partner_types AS t USING (partner_type_id) WHERE partner_id = 2"
        ).fetchone()
        sale = connection.execute("SELECT * FROM sales_history WHERE sale_id = 1005").fetchone()
        product = connection.execute("SELECT * FROM products WHERE product_id = 103").fetchone()
        broken = connection.execute(
            "SELECT COUNT(*) AS n FROM sales_history AS s "
            "LEFT JOIN partners AS p USING (partner_id) WHERE p.partner_id IS NULL"
        ).fetchone()
    assert (partner["type_name"], partner["name"]) == ("ИП", "Петров А.В.")
    assert partner["email"] == "petrov@yandex.ru"
    assert partner["director_name"] is None
    assert partner["rating"] == 0
    assert (sale["sale_date"], sale["quantity"], sale["amount"]) == (
        date(2023, 10, 29),
        3,
        Decimal("135001.50"),
    )
    assert product["name"] == 'Монитор 27"'
    assert broken["n"] == 0


def test_task_59885_values_are_visible_in_the_database(import_db):
    with connect(import_db) as connection:
        partners = connection.execute("SELECT * FROM partners ORDER BY partner_id").fetchall()
        sale = connection.execute(
            "SELECT s.*, p.name AS product_name FROM sales_history AS s "
            "JOIN products AS p USING (product_id) WHERE sale_id = 102"
        ).fetchone()
    assert [(row["rating"], row["phone"]) for row in partners] == [
        (5, "+7 999 111 22 33"),
        (4, None),
        (0, "+7 812 555 44 33"),
    ]
    assert sale["product_name"] == 'Мыло жидкое "Стандарт"'
    assert (sale["sale_date"], sale["amount"]) == (date(2026, 3, 15), Decimal("18000.50"))


def test_sequences_continue_after_import(real_db):
    with connect(real_db) as connection:
        new_partner = connection.execute(
            "INSERT INTO partners (partner_type_id, name, inn, email) "
            "VALUES (1, 'Новый', '7700000001', 'new@example.com') RETURNING partner_id"
        ).fetchone()["partner_id"]
        new_sale = connection.execute(
            "INSERT INTO sales_history (partner_id, product_id, quantity, sale_date, amount) "
            "VALUES (%s, 101, 1, DATE '2023-11-01', 75000) RETURNING sale_id",
            (new_partner,),
        ).fetchone()["sale_id"]
        connection.commit()
    assert new_partner == 6
    assert new_sale == 1007


def test_the_second_set_is_refused_over_the_first_and_leaves_data_untouched(real_db):
    with pytest.raises(EtlError, match="Импорт отменён, база не изменена"):
        run_source_set("59885", dsn=real_db)
    assert database_counts(real_db) == {"partners": 5, "products": 3, "sales_history": 5}


def test_replace_flag_reloads_the_tables_with_another_set(real_db):
    run_source_set("59885", replace=True, dsn=real_db)
    assert database_counts(real_db) == {"partners": 3, "products": 3, "sales_history": 4}


def test_unknown_columns_stop_the_import_before_any_change(app_db, tmp_path):
    bad = write_file(tmp_path, "bad.csv", "foo,bar\n1,2\n")
    with pytest.raises(EtlError, match="не найдены столбцы"):
        run_import(bad, SET_B.products, SET_B.sales, dsn=app_db)
    assert database_counts(app_db) == {"partners": 0, "products": 0, "sales_history": 0}


def test_rejected_rows_are_written_to_the_log(app_db, isolated_log):
    run_source_set("68810", dsn=app_db)
    log_text = isolated_log.read_text(encoding="utf-8")
    assert "Импорт, таблица sales_history, строка 4 отклонена" in log_text
    assert "Импорт, таблица sales_history: прочитано 6, загружено 5, отклонено 1" in log_text


# --- Командная строка -----------------------------------------------------------------------


def test_cli_prints_the_report_of_a_set(app_db, monkeypatch, capsys):
    monkeypatch.setattr(etl, "setup_logging", lambda **_: None)
    assert etl.main(["--set", "59885", "--dsn", app_db]) == 0
    output = capsys.readouterr().out
    assert "Таблица sales_history  <-  import_sales.txt" in output
    assert "разделитель: табуляция" in output
    assert "Таблица products  <-  названия продукции из файла import_sales.txt" in output


def test_cli_accepts_files_without_a_product_file(app_db, monkeypatch, capsys):
    monkeypatch.setattr(etl, "setup_logging", lambda **_: None)
    arguments = ["--partners", str(SET_A.partners), "--sales", str(SET_A.sales)]
    assert etl.main([*arguments, "--dsn", app_db]) == 0
    assert "строк в таблице после импорта (COUNT(*)): 4" in capsys.readouterr().out


def test_cli_reports_errors_without_a_traceback(app_db, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(etl, "setup_logging", lambda **_: None)
    missing = str(tmp_path / "none.csv")
    code = etl.main(["--partners", missing, "--sales", missing, "--dsn", app_db])
    assert code == 1
    assert "Ошибка импорта" in capsys.readouterr().err


def test_cli_requires_files_or_a_set():
    with pytest.raises(SystemExit) as stopped:
        etl.main([])
    assert stopped.value.code == 2


def test_cli_reports_unavailable_database(monkeypatch, capsys):
    monkeypatch.setattr(etl, "setup_logging", lambda **_: None)
    code = etl.main(["--set", "68810", "--dsn", "postgresql://partners@127.0.0.1:1/partners"])
    assert code == 1
    assert "Не удалось подключиться" in capsys.readouterr().err
