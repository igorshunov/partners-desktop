"""Очистка и импорт данных (ETL): файлы партнёров, номенклатуры и истории продаж -> PostgreSQL.

Конвейер: чтение файла (кодировка и разделитель определяются сами) -> сопоставление
столбцов -> очистка строк -> отбраковка -> загрузка командой COPY в одной транзакции.

Правила очистки: удаление лишних пробелов (TRIM), даты к виду ГГГГ-ММ-ДД, удаление
дубликатов, отбраковка некорректных форматов (ИНН, email, телефон, рейтинг, цена,
количество, дата) и строк с несуществующим партнёром или продуктом (битые внешние ключи).
Отброшенные строки не теряются бесследно: они попадают в отчёт и в журнал app.log.

Если имена столбцов во входных файлах другие, достаточно дополнить словари
PARTNER_COLUMNS, PRODUCT_COLUMNS и SALES_COLUMNS: в каждом ключ — поле таблицы,
значение — допустимые заголовки столбца (регистр, пробелы, «_» и «-» не важны).

Запуск:  python -m app.etl --demo   или
         python -m app.etl --partners P.csv --products G.csv --sales S.csv [--replace]
"""

import argparse
import csv
import io
import logging
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import psycopg

from app.db import DatabaseError, session
from app.logging_setup import setup_logging
from app.validation import (
    ValidationError,
    clean_text,
    normalise_phone,
    parse_email,
    parse_inn,
    parse_optional_text,
    parse_rating,
    parse_required_text,
)

logger = logging.getLogger("app.etl")

ROOT_DIR = Path(__file__).resolve().parent.parent
DEMO_DIR = ROOT_DIR / "data" / "demo"
DEMO_FILES = {
    "partners": DEMO_DIR / "demo_partners.csv",
    "products": DEMO_DIR / "demo_products.csv",
    "sales": DEMO_DIR / "demo_sales_history.csv",
}

# --- Сопоставление столбцов: поле таблицы -> допустимые заголовки в файле ---------------------
PARTNER_COLUMNS: dict[str, tuple[str, ...]] = {
    "source_id": ("id", "partner id", "partner_id", "id партнера", "код партнера", "код"),
    "partner_type": ("partner type", "type", "тип", "тип партнера", "форма"),
    "name": ("name", "partner name", "наименование", "название", "наименование партнера"),
    "inn": ("inn", "инн"),
    "director_name": ("director", "director name", "директор", "фио директора"),
    "phone": ("phone", "телефон", "телефон компании", "тел"),
    "email": ("email", "e mail", "почта", "email компании", "электронная почта"),
    "address": ("address", "адрес", "юридический адрес"),
    "rating": ("rating", "рейтинг"),
}
PRODUCT_COLUMNS: dict[str, tuple[str, ...]] = {
    "source_id": ("id", "product id", "id продукции", "код продукции", "артикул", "код"),
    "name": ("name", "product name", "наименование", "название", "наименование продукции"),
    "price": ("price", "цена", "цена за единицу", "стоимость"),
    "product_type": ("product type", "type", "тип", "тип продукции"),
}
SALES_COLUMNS: dict[str, tuple[str, ...]] = {
    "partner_ref": ("partner id", "partner", "id партнера", "партнер", "партнёр", "инн партнера"),
    "product_ref": ("product id", "product", "id продукции", "продукция", "наименование продукции"),
    "quantity": ("quantity", "qty", "количество", "кол во", "количество (шт.)"),
    "sale_date": ("sale date", "date", "дата", "дата продажи", "дата реализации"),
}
REQUIRED_PARTNER_FIELDS = ("partner_type", "name", "inn", "email")
REQUIRED_PRODUCT_FIELDS = ("name", "price")
REQUIRED_SALES_FIELDS = ("partner_ref", "product_ref", "quantity", "sale_date")

# Написания типа партнёра, которые приводятся к значению справочника partner_types.
PARTNER_TYPE_ALIASES = {
    "закрытое акционерное общество": "ЗАО",
    "общество с ограниченной ответственностью": "ООО",
    "индивидуальный предприниматель": "ИП",
    "открытое акционерное общество": "ОАО",
    "публичное акционерное общество": "ПАО",
    "акционерное общество": "АО",
}

ENCODINGS = ("utf-8-sig", "cp1251")
DELIMITERS = ",;\t|"
DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%Y.%m.%d", "%d.%m.%y")
RUSSIAN_MONTHS = {
    "января": 1,
    "февраля": 2,
    "марта": 3,
    "апреля": 4,
    "мая": 5,
    "июня": 6,
    "июля": 7,
    "августа": 8,
    "сентября": 9,
    "октября": 10,
    "ноября": 11,
    "декабря": 12,
}
MIN_SALE_DATE = date(1990, 1, 1)
MAX_SALE_DATE = date(2100, 12, 31)
MAX_INT = 2_147_483_647
MAX_PRICE = Decimal("9999999999.99")

SELECT_PARTNER_TYPES_SQL = "SELECT partner_type_id, name FROM partner_types"
SELECT_PRODUCT_TYPES_SQL = "SELECT product_type_id, name FROM product_types"
TRUNCATE_SQL = "TRUNCATE sales_history, products, partners RESTART IDENTITY"
COPY_SQL = {
    "partners": (
        "COPY partners (partner_id, partner_type_id, name, inn, director_name, phone, email, "
        "address, rating) FROM STDIN"
    ),
    "products": "COPY products (product_id, product_type_id, name, price) FROM STDIN",
    "sales_history": (
        "COPY sales_history (partner_id, product_id, quantity, sale_date) FROM STDIN"
    ),
}
SELECT_MAX_PARTNER_ID_SQL = "SELECT COALESCE(MAX(partner_id), 0) AS max_id FROM partners"
SELECT_MAX_PRODUCT_ID_SQL = "SELECT COALESCE(MAX(product_id), 0) AS max_id FROM products"
# Идентификаторы вставлены явно (id из файла), поэтому счётчики нужно подвинуть вручную.
RESET_SEQUENCE_SQL = (
    "SELECT setval(pg_get_serial_sequence('partners', 'partner_id'), "
    "(SELECT COALESCE(MAX(partner_id), 0) + 1 FROM partners), false)",
    "SELECT setval(pg_get_serial_sequence('products', 'product_id'), "
    "(SELECT COALESCE(MAX(product_id), 0) + 1 FROM products), false)",
)
COUNT_SQL = {
    "partners": "SELECT COUNT(*) AS row_count FROM partners",
    "products": "SELECT COUNT(*) AS row_count FROM products",
    "sales_history": "SELECT COUNT(*) AS row_count FROM sales_history",
}


class EtlError(Exception):
    """Импорт невозможен: файл не прочитан или в нём нет обязательных столбцов."""


@dataclass
class RejectedRow:
    line: int
    reason: str
    raw: dict[str, str]


@dataclass
class DatasetResult:
    """Итог очистки одного файла: чистые строки и отбракованные с причинами."""

    name: str
    rows_read: int = 0
    rows: list[dict[str, Any]] = field(default_factory=list)
    rejected: list[RejectedRow] = field(default_factory=list)
    rows_loaded: int = 0
    rows_in_database: int | None = None


@dataclass
class EtlReport:
    datasets: list[DatasetResult]

    def format(self) -> str:
        lines = ["Отчёт об импорте данных"]
        for dataset in self.datasets:
            lines.append("")
            lines.append(f"Таблица {dataset.name}")
            lines.append(f"  прочитано строк:   {dataset.rows_read}")
            lines.append(f"  загружено:         {dataset.rows_loaded}")
            lines.append(f"  отклонено:         {len(dataset.rejected)}")
            for rejected in dataset.rejected:
                lines.append(f"    строка {rejected.line}: {rejected.reason}")
            if dataset.rows_in_database is not None:
                lines.append(
                    f"  строк в таблице после импорта (COUNT(*)): {dataset.rows_in_database}"
                )
        return "\n".join(lines)


# --- Чтение файлов -------------------------------------------------------------------------
def read_text_file(path: Path) -> str:
    """Прочитать файл в UTF-8 (с BOM или без) либо в Windows-1251."""
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise EtlError(f"Файл {path} не прочитан: {error.strerror}") from error
    for encoding in ENCODINGS:
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise EtlError(f"Не удалось определить кодировку файла {path}")


def detect_delimiter(text: str) -> str:
    """Разделитель столбцов — тот из , ; табуляция |, которого больше в строке заголовка."""
    lines = text.splitlines()
    header_line = lines[0] if lines else ""
    best = max(DELIMITERS, key=header_line.count)
    return best if header_line.count(best) else ","


def read_table(path: Path) -> tuple[list[str], list[tuple[int, dict[str, str]]]]:
    """Вернуть заголовки и строки (номер строки в файле, значения по заголовкам)."""
    text = read_text_file(path)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=detect_delimiter(text))
    try:
        header = [clean_text(name) for name in next(reader)]
    except StopIteration:
        raise EtlError(f"Файл {path} пуст") from None
    rows = []
    for values in reader:
        if not any(clean_text(value) for value in values):
            continue
        padded = values + [""] * (len(header) - len(values))
        rows.append((reader.line_num, dict(zip(header, padded, strict=False))))
    return header, rows


def normalise_header(text: str) -> str:
    value = clean_text(text).casefold().replace("ё", "е")
    return re.sub(r"[\s_\-]+", " ", value)


def map_columns(
    header: list[str], spec: Mapping[str, tuple[str, ...]], required: tuple[str, ...], source: str
) -> dict[str, str]:
    """Сопоставить поля таблицы со столбцами файла; нехватка обязательного — EtlError."""
    by_normal_name = {normalise_header(name): name for name in header}
    mapping = {}
    for target, aliases in spec.items():
        for alias in aliases:
            actual = by_normal_name.get(normalise_header(alias))
            if actual is not None:
                mapping[target] = actual
                break
    missing = [target for target in required if target not in mapping]
    if missing:
        raise EtlError(
            f"В файле {source} не найдены столбцы для полей: {', '.join(missing)}. "
            f"Есть столбцы: {', '.join(header)}. Дополните словарь сопоставления в app/etl.py."
        )
    return mapping


# --- Разбор значений -----------------------------------------------------------------------
def cell(raw: Mapping[str, str], mapping: Mapping[str, str], key: str) -> str:
    column = mapping.get(key)
    return clean_text(raw.get(column, "")) if column else ""


def parse_source_id(text: str) -> int | None:
    """Идентификатор из файла: пусто — None; целое положительное; иначе ошибка."""
    value = clean_text(text)
    if not value:
        return None
    if not re.fullmatch(r"\d+(\.0+)?", value) or not 0 < int(float(value)) <= MAX_INT:
        raise ValueError(f"идентификатор «{value}» не является целым положительным числом")
    return int(float(value))


def parse_date(text: str) -> date:
    """Дата в одном из распространённых форматов; в базу она уходит как ГГГГ-ММ-ДД."""
    value = clean_text(text)
    value = re.split(r"[T ](?=\d{1,2}:\d{2})", value)[0]
    parsed = None
    for date_format in DATE_FORMATS:
        try:
            parsed = datetime.strptime(value, date_format).date()
            break
        except ValueError:
            continue
    if parsed is None:
        parsed = parse_russian_date(value)
    if parsed is None:
        raise ValueError(f"дата «{value}» не распознана или не существует")
    if not MIN_SALE_DATE <= parsed <= MAX_SALE_DATE:
        raise ValueError(f"дата «{value}» вне допустимого диапазона")
    return parsed


def parse_russian_date(value: str) -> date | None:
    """Даты вида «5 марта 2026» или «05 мар. 2026 г.»; неразобранное — None."""
    match = re.fullmatch(r"(\d{1,2})\s+([а-яё]+)\.?\s+(\d{4})(?:\s*г\.?)?", value.casefold())
    if not match:
        return None
    day, month_word, year = match.groups()
    month = next(
        (number for name, number in RUSSIAN_MONTHS.items() if name.startswith(month_word[:3])),
        None,
    )
    if month is None:
        return None
    try:
        return date(int(year), month, int(day))
    except ValueError:
        return None


def parse_price(text: str) -> Decimal:
    """Цена: допускаются пробелы-разделители, запятая как десятичный знак, «руб.», «₽»."""
    value = re.sub(r"(?i)(руб\.?|р\.|₽|rub)", "", clean_text(text))
    value = value.replace(" ", "").replace(",", ".")
    if not re.fullmatch(r"\d+(\.\d+)?", value):
        raise ValueError(f"цена «{clean_text(text)}» не является неотрицательным числом")
    price = Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if price > MAX_PRICE:
        raise ValueError(f"цена «{clean_text(text)}» слишком велика")
    return price


def parse_quantity(text: str) -> int:
    """Количество в штуках: целое больше нуля; «1 200» и «1200.0» допускаются."""
    value = clean_text(text).replace(" ", "")
    if not re.fullmatch(r"\d+([.,]0+)?", value):
        raise ValueError(f"количество «{clean_text(text)}» не является целым числом больше нуля")
    quantity = int(float(value.replace(",", ".")))
    if not 0 < quantity <= MAX_INT:
        raise ValueError(f"количество «{clean_text(text)}» не является целым числом больше нуля")
    return quantity


def resolve_type(text: str, type_ids: Mapping[str, int], what: str) -> int:
    """Название типа -> идентификатор справочника (с учётом регистра и полных названий)."""
    key = clean_text(text).casefold()
    canonical = PARTNER_TYPE_ALIASES.get(key, key).casefold()
    if canonical not in type_ids:
        raise ValueError(f"неизвестный {what} «{clean_text(text)}»")
    return type_ids[canonical]


def error_text(error: Exception) -> str:
    return error.message if isinstance(error, ValidationError) else str(error)


# --- Очистка наборов данных ----------------------------------------------------------------
def clean_partners(
    rows: list[tuple[int, dict[str, str]]],
    mapping: Mapping[str, str],
    type_ids: Mapping[str, int],
) -> DatasetResult:
    result = DatasetResult("partners", rows_read=len(rows))
    seen_inn: dict[str, int] = {}
    seen_email: dict[str, int] = {}
    seen_id: dict[int, int] = {}
    for line, raw in rows:
        try:
            clean = {
                "source_id": parse_source_id(cell(raw, mapping, "source_id")),
                "partner_type_id": resolve_type(
                    cell(raw, mapping, "partner_type"), type_ids, "тип партнёра"
                ),
                "name": parse_required_text("name", cell(raw, mapping, "name")),
                "inn": parse_inn(cell(raw, mapping, "inn")),
                "director_name": parse_optional_text(
                    "director_name", cell(raw, mapping, "director_name")
                ),
                "phone": normalise_phone(cell(raw, mapping, "phone")),
                "email": parse_email(cell(raw, mapping, "email")),
                "address": parse_optional_text("address", cell(raw, mapping, "address")),
                "rating": parse_rating(cell(raw, mapping, "rating") or "0"),
            }
            reject_duplicates(clean, line, seen_inn, seen_email, seen_id)
        except (ValueError, ValidationError) as error:
            result.rejected.append(RejectedRow(line, error_text(error), raw))
            continue
        result.rows.append(clean)
    return result


def reject_duplicates(
    clean: dict[str, Any],
    line: int,
    seen_inn: dict[str, int],
    seen_email: dict[str, int],
    seen_id: dict[int, int],
) -> None:
    """Запомнить ключи строки; повтор ИНН, email или id — ValueError с номером первой строки."""
    if clean["inn"] in seen_inn:
        raise ValueError(f"дубликат: ИНН {clean['inn']} уже есть в строке {seen_inn[clean['inn']]}")
    if clean["email"] in seen_email:
        raise ValueError(
            f"дубликат: email {clean['email']} уже есть в строке {seen_email[clean['email']]}"
        )
    source_id = clean["source_id"]
    if source_id is not None and source_id in seen_id:
        raise ValueError(f"дубликат: id {source_id} уже есть в строке {seen_id[source_id]}")
    seen_inn[clean["inn"]] = line
    seen_email[clean["email"]] = line
    if source_id is not None:
        seen_id[source_id] = line


def clean_products(
    rows: list[tuple[int, dict[str, str]]],
    mapping: Mapping[str, str],
    type_ids: Mapping[str, int],
) -> DatasetResult:
    result = DatasetResult("products", rows_read=len(rows))
    seen_name: dict[str, int] = {}
    seen_id: dict[int, int] = {}
    for line, raw in rows:
        try:
            type_text = cell(raw, mapping, "product_type")
            clean = {
                "source_id": parse_source_id(cell(raw, mapping, "source_id")),
                "name": parse_required_text("name", cell(raw, mapping, "name")),
                "price": parse_price(cell(raw, mapping, "price")),
                "product_type_id": (
                    resolve_type(type_text, type_ids, "тип продукции") if type_text else None
                ),
            }
            name_key = clean["name"].casefold()
            if name_key in seen_name:
                raise ValueError(
                    f"дубликат: продукт «{clean['name']}» уже есть в строке {seen_name[name_key]}"
                )
            source_id = clean["source_id"]
            if source_id is not None and source_id in seen_id:
                raise ValueError(f"дубликат: id {source_id} уже есть в строке {seen_id[source_id]}")
            seen_name[name_key] = line
            if source_id is not None:
                seen_id[source_id] = line
        except (ValueError, ValidationError) as error:
            result.rejected.append(RejectedRow(line, error_text(error), raw))
            continue
        result.rows.append(clean)
    return result


def assign_ids(rows: list[dict[str, Any]], id_key: str, start_after: int) -> None:
    """Строкам без id из файла выдать свободные номера после наибольшего занятого."""
    used = [row["source_id"] for row in rows if row["source_id"] is not None]
    next_id = max([start_after, *used]) + 1
    for row in rows:
        if row["source_id"] is None:
            row[id_key] = next_id
            next_id += 1
        else:
            row[id_key] = row["source_id"]


def resolve_partner(ref: str, by_id: Mapping[int, dict], by_inn: Mapping[str, dict]) -> dict:
    """Найти партнёра по идентификатору из файла или по ИНН; нет такого — ValueError."""
    text = clean_text(ref)
    if re.fullmatch(r"\d{1,9}", text) and int(text) in by_id:
        return by_id[int(text)]
    if text in by_inn:
        return by_inn[text]
    raise ValueError(f"партнёр «{text}» не найден (битая ссылка на несуществующего партнёра)")


def resolve_product(ref: str, by_id: Mapping[int, dict], by_name: Mapping[str, dict]) -> dict:
    text = clean_text(ref)
    if re.fullmatch(r"\d{1,9}", text) and int(text) in by_id:
        return by_id[int(text)]
    if text.casefold() in by_name:
        return by_name[text.casefold()]
    raise ValueError(f"продукт «{text}» не найден (битая ссылка на несуществующий продукт)")


def clean_sales(
    rows: list[tuple[int, dict[str, str]]],
    mapping: Mapping[str, str],
    partners: list[dict[str, Any]],
    products: list[dict[str, Any]],
) -> DatasetResult:
    result = DatasetResult("sales_history", rows_read=len(rows))
    partners_by_id = {partner["partner_id"]: partner for partner in partners}
    partners_by_inn = {partner["inn"]: partner for partner in partners}
    products_by_id = {product["product_id"]: product for product in products}
    products_by_name = {product["name"].casefold(): product for product in products}
    seen: dict[tuple, int] = {}
    for line, raw in rows:
        try:
            partner = resolve_partner(
                cell(raw, mapping, "partner_ref"), partners_by_id, partners_by_inn
            )
            product = resolve_product(
                cell(raw, mapping, "product_ref"), products_by_id, products_by_name
            )
            clean = {
                "partner_id": partner["partner_id"],
                "product_id": product["product_id"],
                "quantity": parse_quantity(cell(raw, mapping, "quantity")),
                "sale_date": parse_date(cell(raw, mapping, "sale_date")),
            }
            key = tuple(clean.values())
            if key in seen:
                raise ValueError(f"полный дубликат строки {seen[key]}")
            seen[key] = line
        except (ValueError, ValidationError) as error:
            result.rejected.append(RejectedRow(line, error_text(error), raw))
            continue
        result.rows.append(clean)
    return result


# --- Загрузка ------------------------------------------------------------------------------
def type_ids_by_name(rows: list[dict[str, Any]], id_column: str) -> dict[str, int]:
    return {row["name"].casefold(): row[id_column] for row in rows}


def copy_rows(connection: psycopg.Connection, table: str, rows: list[tuple]) -> None:
    """Загрузить строки командой COPY; текст команды берётся из словаря COPY_SQL."""
    with connection.cursor() as cursor, cursor.copy(COPY_SQL[table]) as copy:
        for row in rows:
            copy.write_row(row)


def run_import(
    partners_path: Path,
    products_path: Path,
    sales_path: Path,
    *,
    replace: bool = False,
    dsn: str | None = None,
) -> EtlReport:
    """Прочитать, очистить и загрузить три файла в одной транзакции; вернуть отчёт."""
    partner_header, partner_rows = read_table(partners_path)
    product_header, product_rows = read_table(products_path)
    sales_header, sales_rows = read_table(sales_path)
    partner_map = map_columns(
        partner_header, PARTNER_COLUMNS, REQUIRED_PARTNER_FIELDS, partners_path.name
    )
    product_map = map_columns(
        product_header, PRODUCT_COLUMNS, REQUIRED_PRODUCT_FIELDS, products_path.name
    )
    sales_map = map_columns(sales_header, SALES_COLUMNS, REQUIRED_SALES_FIELDS, sales_path.name)
    with session(dsn) as connection:
        if replace:
            connection.execute(TRUNCATE_SQL)
        partner_types = connection.execute(SELECT_PARTNER_TYPES_SQL).fetchall()
        partner_type_ids = type_ids_by_name(partner_types, "partner_type_id")
        product_types = connection.execute(SELECT_PRODUCT_TYPES_SQL).fetchall()
        product_type_ids = type_ids_by_name(product_types, "product_type_id")
        partners = clean_partners(partner_rows, partner_map, partner_type_ids)
        products = clean_products(product_rows, product_map, product_type_ids)
        max_partner_id = connection.execute(SELECT_MAX_PARTNER_ID_SQL).fetchone()["max_id"]
        max_product_id = connection.execute(SELECT_MAX_PRODUCT_ID_SQL).fetchone()["max_id"]
        assign_ids(partners.rows, "partner_id", max_partner_id)
        assign_ids(products.rows, "product_id", max_product_id)
        sales = clean_sales(sales_rows, sales_map, partners.rows, products.rows)
        report = EtlReport([partners, products, sales])
        try:
            copy_rows(connection, "partners", partner_copy_rows(partners.rows))
            copy_rows(connection, "products", product_copy_rows(products.rows))
            copy_rows(connection, "sales_history", sales_copy_rows(sales.rows))
        except psycopg.errors.IntegrityError as error:
            logger.error("Импорт отменён, база не изменена: %s", str(error).strip())
            raise EtlError(
                "Импорт отменён, база не изменена: данные конфликтуют с уже загруженными "
                f"({error.diag.message_detail or error}). "
                "Используйте --replace, чтобы заменить данные."
            ) from error
        for statement in RESET_SEQUENCE_SQL:
            connection.execute(statement)
        for dataset in report.datasets:
            dataset.rows_loaded = len(dataset.rows)
            dataset.rows_in_database = connection.execute(COUNT_SQL[dataset.name]).fetchone()[
                "row_count"
            ]
    log_report(report)
    return report


def partner_copy_rows(rows: list[dict[str, Any]]) -> list[tuple]:
    return [
        (
            row["partner_id"],
            row["partner_type_id"],
            row["name"],
            row["inn"],
            row["director_name"],
            row["phone"],
            row["email"],
            row["address"],
            row["rating"],
        )
        for row in rows
    ]


def product_copy_rows(rows: list[dict[str, Any]]) -> list[tuple]:
    return [(row["product_id"], row["product_type_id"], row["name"], row["price"]) for row in rows]


def sales_copy_rows(rows: list[dict[str, Any]]) -> list[tuple]:
    return [
        (row["partner_id"], row["product_id"], row["quantity"], row["sale_date"]) for row in rows
    ]


def log_report(report: EtlReport) -> None:
    for dataset in report.datasets:
        for rejected in dataset.rejected:
            logger.warning(
                "Импорт, таблица %s, строка %s отклонена: %s",
                dataset.name,
                rejected.line,
                rejected.reason,
            )
        logger.info(
            "Импорт, таблица %s: прочитано %s, загружено %s, отклонено %s",
            dataset.name,
            dataset.rows_read,
            dataset.rows_loaded,
            len(dataset.rejected),
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Очистка и импорт данных в базу partners")
    parser.add_argument("--demo", action="store_true", help="загрузить файлы из data/demo")
    parser.add_argument("--partners", type=Path, help="файл партнёров")
    parser.add_argument("--products", type=Path, help="файл номенклатуры")
    parser.add_argument("--sales", type=Path, help="файл истории продаж")
    parser.add_argument("--replace", action="store_true", help="очистить таблицы перед импортом")
    parser.add_argument("--dsn", help="строка подключения (по умолчанию PARTNERS_DSN)")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.demo:
        paths = DEMO_FILES
    elif args.partners and args.products and args.sales:
        paths = {"partners": args.partners, "products": args.products, "sales": args.sales}
    else:
        parser.error("укажите --demo либо все три файла: --partners, --products, --sales")
    setup_logging(console=False)
    try:
        report = run_import(
            paths["partners"],
            paths["products"],
            paths["sales"],
            replace=args.replace,
            dsn=args.dsn,
        )
    except (EtlError, DatabaseError) as error:
        print(f"Ошибка импорта: {error}", file=sys.stderr)
        return 1
    print(report.format())
    return 0


if __name__ == "__main__":
    sys.exit(main())
