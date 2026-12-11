"""Очистка и импорт данных (ETL): файлы партнёров, номенклатуры и истории продаж -> PostgreSQL.

Конвейер: чтение файла (кодировка и разделитель определяются сами) -> сопоставление
столбцов -> очистка строк -> отбраковка -> загрузка командой COPY в одной транзакции.

Правила очистки: удаление лишних пробелов (TRIM), даты к виду ГГГГ-ММ-ДД, тип партнёра и
название выделяются из наименования («ООО "Вектор"» -> ООО и Вектор), дубликаты, некорректные
форматы (ИНН, email, телефон, цена, количество, сумма, дата) и строки с несуществующим
партнёром или продуктом (битые внешние ключи). Отброшенные строки не теряются бесследно:
они попадают в отчёт и в журнал app.log. Всё, что импорт исправил, тоже попадает в отчёт.

Два набора файлов курса описаны в SOURCE_SETS:
  68810 — partners_raw.csv, products_raw.csv, sales_history_raw.csv (рабочая база приложения);
  59885 — import_partners.csv и import_sales.txt: файла продукции нет, номенклатура собирается
          из названий в файле продаж.

Если имена столбцов во входных файлах другие, достаточно дополнить словари
PARTNER_COLUMNS, PRODUCT_COLUMNS и SALES_COLUMNS: в каждом ключ — поле таблицы,
значение — допустимые заголовки столбца (регистр, пробелы, «_» и «-» не важны).

Запуск:  python -m app.etl --set 68810 [--replace]   или
         python -m app.etl --partners P.csv [--products G.csv] --sales S.csv [--replace]
"""

import argparse
import csv
import io
import logging
import re
import sys
from collections import Counter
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
    parse_required_text,
)

logger = logging.getLogger("app.etl")

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"


@dataclass(frozen=True)
class SourceSet:
    """Файлы одного задания курса; products=None — отдельного файла продукции нет."""

    partners: Path
    products: Path | None
    sales: Path


SOURCE_SETS = {
    "68810": SourceSet(
        DATA_DIR / "task_68810" / "partners_raw.csv",
        DATA_DIR / "task_68810" / "products_raw.csv",
        DATA_DIR / "task_68810" / "sales_history_raw.csv",
    ),
    "59885": SourceSet(
        DATA_DIR / "task_59885" / "import_partners.csv",
        None,
        DATA_DIR / "task_59885" / "import_sales.txt",
    ),
}

# --- Сопоставление столбцов: поле таблицы -> допустимые заголовки в файле ---------------------
PARTNER_COLUMNS: dict[str, tuple[str, ...]] = {
    "source_id": ("partner id", "id", "id партнера", "код партнера", "код"),
    "name": (
        "partner name",
        "company name",
        "name",
        "наименование",
        "название",
        "наименование партнера",
    ),
    "inn": ("inn", "инн"),
    "director_name": ("director", "director name", "директор", "фио директора"),
    "phone": ("phone", "телефон", "телефон компании", "тел"),
    "email": ("email", "contact email", "e mail", "почта", "email компании", "электронная почта"),
    "address": ("address", "адрес", "юридический адрес"),
    "rating": ("rating", "рейтинг"),
}
PRODUCT_COLUMNS: dict[str, tuple[str, ...]] = {
    "source_id": ("product id", "id", "id продукции", "код продукции", "артикул", "код"),
    "name": ("product name", "name", "наименование", "название", "наименование продукции"),
    "price": ("price", "цена", "цена за единицу", "стоимость"),
}
SALES_COLUMNS: dict[str, tuple[str, ...]] = {
    "source_id": ("sale id", "id", "id продажи", "номер продажи"),
    "partner_ref": ("partner id", "partner", "id партнера", "партнер", "партнёр", "инн партнера"),
    "product_ref": (
        "product id",
        "product name",
        "product",
        "id продукции",
        "продукция",
        "наименование продукции",
    ),
    "quantity": ("quantity", "qty", "количество", "кол во"),
    "sale_date": ("sale date", "date", "дата", "дата продажи", "дата реализации"),
    "amount": ("amount", "total amount", "сумма", "итоговая сумма", "сумма продажи"),
}
REQUIRED_PARTNER_FIELDS = ("name", "inn", "email")
OPTIONAL_PARTNER_TITLES = {
    "director_name": "директор",
    "phone": "телефон",
    "address": "адрес",
    "rating": "рейтинг",
}
REQUIRED_PRODUCT_FIELDS = ("name", "price")
REQUIRED_SALES_FIELDS = ("partner_ref", "product_ref", "quantity", "sale_date", "amount")

ENCODINGS = (("utf-8-sig", "UTF-8"), ("cp1251", "Windows-1251 (файл не в UTF-8)"))
DELIMITERS = ",;\t|"
DELIMITER_NAMES = {"\t": "табуляция"}
# Допустимые форматы даты: образец для strptime и название для отчёта.
DATE_FORMATS = (
    ("%Y-%m-%d", "ГГГГ-ММ-ДД"),
    ("%d.%m.%Y", "ДД.ММ.ГГГГ"),
    ("%d/%m/%Y", "ДД/ММ/ГГГГ"),
    ("%d-%m-%Y", "ДД-ММ-ГГГГ"),
    ("%Y/%m/%d", "ГГГГ/ММ/ДД"),
    ("%Y.%m.%d", "ГГГГ.ММ.ДД"),
)
MIN_SALE_DATE = date(1990, 1, 1)
MAX_SALE_DATE = date(2100, 12, 31)
MAX_INT = 2_147_483_647
MAX_MONEY = Decimal("999999999999.99")
CENT = Decimal("0.01")

OPENING_QUOTES = {'"': '"', "«": "»", "„": "“", "“": "”"}
# Латинские буквы, неотличимые от русских: в инициалах «A.B.» их заменяют русскими «А.В.».
LATIN_LOOKALIKES = str.maketrans("ABCEHKMOPTX", "АВСЕНКМОРТХ")
LATIN_INITIALS = re.compile(r"(?<![A-Za-z])(?:[ABCEHKMOPTX]\.){1,3}(?![A-Za-z])")
CYRILLIC_LETTER = re.compile(r"[А-Яа-яЁё]")
LEADING_DOTS = re.compile(r"^[.…]+\s*")

SELECT_PARTNER_TYPES_SQL = "SELECT partner_type_id, name FROM partner_types"
TRUNCATE_SQL = "TRUNCATE sales_history, products, partners RESTART IDENTITY"
COPY_SQL = {
    "partners": (
        "COPY partners (partner_id, partner_type_id, name, inn, director_name, phone, email, "
        "address, rating) FROM STDIN"
    ),
    "products": "COPY products (product_id, product_type_id, name, price) FROM STDIN",
    "sales_history": (
        "COPY sales_history (sale_id, partner_id, product_id, quantity, sale_date, amount) "
        "FROM STDIN"
    ),
}
SELECT_MAX_PARTNER_ID_SQL = "SELECT COALESCE(MAX(partner_id), 0) AS max_id FROM partners"
SELECT_MAX_PRODUCT_ID_SQL = "SELECT COALESCE(MAX(product_id), 0) AS max_id FROM products"
SELECT_MAX_SALE_ID_SQL = "SELECT COALESCE(MAX(sale_id), 0) AS max_id FROM sales_history"
# Идентификаторы вставлены явно (id из файла), поэтому счётчики нужно подвинуть вручную.
RESET_SEQUENCE_SQL = (
    "SELECT setval(pg_get_serial_sequence('partners', 'partner_id'), "
    "(SELECT COALESCE(MAX(partner_id), 0) + 1 FROM partners), false)",
    "SELECT setval(pg_get_serial_sequence('products', 'product_id'), "
    "(SELECT COALESCE(MAX(product_id), 0) + 1 FROM products), false)",
    "SELECT setval(pg_get_serial_sequence('sales_history', 'sale_id'), "
    "(SELECT COALESCE(MAX(sale_id), 0) + 1 FROM sales_history), false)",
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
class Table:
    """Прочитанный файл: заголовки, строки с номерами и то, как файл был прочитан."""

    path: Path
    header: list[str]
    rows: list[tuple[int, dict[str, str]]]
    encoding: str
    delimiter: str
    trimmed_cells: int


@dataclass
class DatasetResult:
    """Итог очистки одной таблицы: чистые строки, отбракованные с причинами и исправления."""

    name: str
    source: str = ""
    encoding: str = ""
    delimiter: str = ""
    rows_read: int = 0
    rows: list[dict[str, Any]] = field(default_factory=list)
    rejected: list[RejectedRow] = field(default_factory=list)
    fixes: list[tuple[int, str]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    trimmed_cells: int = 0
    date_formats: Counter = field(default_factory=Counter)
    rows_loaded: int = 0
    rows_in_database: int | None = None


@dataclass
class EtlReport:
    datasets: list[DatasetResult]

    def format(self) -> str:
        lines = ["Отчёт об импорте данных"]
        for dataset in self.datasets:
            lines.append("")
            lines.append(f"Таблица {dataset.name}  <-  {dataset.source}")
            if dataset.encoding:
                delimiter = DELIMITER_NAMES.get(dataset.delimiter, f"«{dataset.delimiter}»")
                lines.append(f"  кодировка файла: {dataset.encoding}; разделитель: {delimiter}")
            lines.append(f"  прочитано строк:   {dataset.rows_read}")
            lines.append(f"  загружено:         {dataset.rows_loaded}")
            lines.append(f"  отклонено:         {len(dataset.rejected)}")
            for rejected in dataset.rejected:
                lines.append(f"    строка {rejected.line}: {rejected.reason}")
            lines.extend(f"  примечание: {note}" for note in dataset.notes)
            lines.extend(self.format_fixes(dataset))
            if dataset.rows_in_database is not None:
                lines.append(
                    f"  строк в таблице после импорта (COUNT(*)): {dataset.rows_in_database}"
                )
        return "\n".join(lines)

    @staticmethod
    def format_fixes(dataset: DatasetResult) -> list[str]:
        lines = []
        if dataset.trimmed_cells:
            lines.append(f"    лишние пробелы убраны в ячейках: {dataset.trimmed_cells}")
        if dataset.date_formats:
            formats = ", ".join(f"{name} — {count}" for name, count in dataset.date_formats.items())
            lines.append(f"    даты приведены к ГГГГ-ММ-ДД; форматы в файле: {formats}")
        lines.extend(f"    строка {line}: {text}" for line, text in dataset.fixes)
        return ["  исправлено при очистке:", *lines] if lines else []


# --- Чтение файлов -------------------------------------------------------------------------
def decode_file(path: Path) -> tuple[str, str]:
    """Прочитать файл в UTF-8 (с BOM или без), иначе в Windows-1251; вернуть текст и кодировку."""
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise EtlError(f"Файл {path} не прочитан: {error.strerror}") from error
    for encoding, label in ENCODINGS:
        try:
            return raw.decode(encoding), label
        except UnicodeDecodeError:
            continue
    raise EtlError(f"Не удалось определить кодировку файла {path}")


def detect_delimiter(text: str) -> str:
    """Разделитель столбцов — тот из , ; табуляция |, которого больше в строке заголовка."""
    lines = text.splitlines()
    header_line = lines[0] if lines else ""
    best = max(DELIMITERS, key=header_line.count)
    return best if header_line.count(best) else ","


def read_table(path: Path) -> Table:
    """Прочитать файл: заголовки и строки (номер строки в файле, значения по заголовкам)."""
    text, encoding = decode_file(path)
    delimiter = detect_delimiter(text)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    try:
        header = [clean_text(name) for name in next(reader)]
    except StopIteration:
        raise EtlError(f"Файл {path} пуст") from None
    rows = []
    trimmed_cells = 0
    for values in reader:
        if not any(clean_text(value) for value in values):
            continue
        trimmed_cells += sum(1 for value in values if value != clean_text(value))
        padded = values + [""] * (len(header) - len(values))
        rows.append((reader.line_num, dict(zip(header, padded, strict=False))))
    return Table(path, header, rows, encoding, delimiter, trimmed_cells)


def normalise_header(text: str) -> str:
    value = clean_text(text).casefold().replace("ё", "е")
    return re.sub(r"[\s_\-]+", " ", value)


def map_columns(
    table: Table, spec: Mapping[str, tuple[str, ...]], required: tuple[str, ...]
) -> dict[str, str]:
    """Сопоставить поля таблицы со столбцами файла; нехватка обязательного — EtlError."""
    by_normal_name = {normalise_header(name): name for name in table.header}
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
            f"В файле {table.path.name} не найдены столбцы для полей: {', '.join(missing)}. "
            f"Есть столбцы: {', '.join(table.header)}. "
            "Дополните словарь сопоставления в app/etl.py."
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


def parse_date(text: str) -> tuple[date, str]:
    """Дата в одном из форматов DATE_FORMATS; вернуть дату и название найденного формата."""
    value = clean_text(text)
    for pattern, label in DATE_FORMATS:
        try:
            parsed = datetime.strptime(value, pattern).date()
        except ValueError:
            continue
        if not MIN_SALE_DATE <= parsed <= MAX_SALE_DATE:
            raise ValueError(f"дата «{value}» вне допустимого диапазона")
        return parsed, label
    raise ValueError(f"дата «{value}» не распознана или не существует")


def parse_money(text: str, what: str) -> Decimal:
    """Цена или сумма: неотрицательное число, пробелы-разделители и десятичная запятая допустимы."""
    value = clean_text(text).replace(" ", "").replace(",", ".")
    if not re.fullmatch(r"\d+(\.\d+)?", value):
        raise ValueError(f"{what} «{clean_text(text)}» не является неотрицательным числом")
    money = Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)
    if money > MAX_MONEY:
        raise ValueError(f"{what} «{clean_text(text)}» слишком велика")
    return money


def parse_quantity(text: str) -> int:
    """Количество в штуках: целое больше нуля; «1 200» и «1200.0» допускаются."""
    value = clean_text(text).replace(" ", "")
    if not re.fullmatch(r"\d+([.,]0+)?", value):
        raise ValueError(f"количество «{clean_text(text)}» не является целым числом больше нуля")
    quantity = int(float(value.replace(",", ".")))
    if not 0 < quantity <= MAX_INT:
        raise ValueError(f"количество «{clean_text(text)}» не является целым числом больше нуля")
    return quantity


def parse_import_rating(text: str) -> tuple[int, str | None]:
    """Рейтинг из файла: пусто — 0; дробное округляется до целого. Вернуть рейтинг и пояснение."""
    value = clean_text(text).replace(",", ".")
    if not value:
        return 0, "рейтинг не указан, записан 0"
    if not re.fullmatch(r"-?\d+(\.\d+)?", value):
        raise ValueError(f"рейтинг «{clean_text(text)}» не является числом")
    number = Decimal(value)
    if number < 0:
        raise ValueError(f"рейтинг «{clean_text(text)}» отрицателен; допустимы числа от 0")
    rating = int(number.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    if rating > MAX_INT:
        raise ValueError(f"рейтинг «{clean_text(text)}» слишком велик")
    if rating != number:
        return rating, f"рейтинг {clean_text(text)} округлён до целого {rating}"
    return rating, None


def strip_quotes(text: str) -> str:
    """Убрать парные кавычки вокруг названия: "Вектор" и «Вектор» -> Вектор."""
    if len(text) >= 2 and OPENING_QUOTES.get(text[0]) == text[-1]:
        return text[1:-1].strip()
    return text


def fix_latin_initials(text: str) -> str:
    """Заменить латинские двойники в инициалах русской фамилии: «Петров A.B.» -> «Петров А.В.»."""
    if not CYRILLIC_LETTER.search(text):
        return text
    return LATIN_INITIALS.sub(lambda match: match.group().translate(LATIN_LOOKALIKES), text)


def split_partner_name(full_name: str, type_ids: Mapping[str, int]) -> tuple[int, str, list[str]]:
    """«ООО "Вектор"» -> (id типа «ООО», «Вектор», что исправлено); нет формы — ValueError."""
    form, _, rest = full_name.partition(" ")
    if form.casefold() not in type_ids:
        raise ValueError(
            f"в наименовании «{full_name}» нет организационно-правовой формы (ООО, ЗАО, ИП ...)"
        )
    causes = []
    without_dots = LEADING_DOTS.sub("", rest)
    if without_dots != rest:
        causes.append("убраны точки перед названием")
    without_quotes = strip_quotes(without_dots)
    if without_quotes != without_dots:
        causes.append("убраны кавычки")
    name = fix_latin_initials(without_quotes)
    if name != without_quotes:
        causes.append("латинские буквы в инициалах заменены русскими")
    return type_ids[form.casefold()], name, causes


def error_text(error: Exception) -> str:
    return error.message if isinstance(error, ValidationError) else str(error)


# --- Очистка наборов данных ----------------------------------------------------------------
def new_result(name: str, table: Table | None, source: str) -> DatasetResult:
    result = DatasetResult(name, source=source)
    if table is not None:
        result.encoding = table.encoding
        result.delimiter = table.delimiter
        result.rows_read = len(table.rows)
        result.trimmed_cells = table.trimmed_cells
    return result


def clean_partners(
    table: Table, mapping: Mapping[str, str], type_ids: Mapping[str, int]
) -> DatasetResult:
    result = new_result("partners", table, table.path.name)
    absent = [title for key, title in OPTIONAL_PARTNER_TITLES.items() if key not in mapping]
    if absent:
        result.notes.append(
            f"в файле нет столбцов: {', '.join(absent)}; поля остаются пустыми, рейтинг равен 0"
        )
    seen_inn: dict[str, int] = {}
    seen_email: dict[str, int] = {}
    seen_id: dict[int, int] = {}
    for line, raw in table.rows:
        try:
            full_name = parse_required_text("name", cell(raw, mapping, "name"))
            type_id, name, causes = split_partner_name(full_name, type_ids)
            phone_text = cell(raw, mapping, "phone")
            rating, rating_note = parse_import_rating(cell(raw, mapping, "rating"))
            rating_note = rating_note if "rating" in mapping else None
            clean = {
                "source_id": parse_source_id(cell(raw, mapping, "source_id")),
                "partner_type_id": type_id,
                "name": parse_required_text("name", name),
                "inn": parse_inn(cell(raw, mapping, "inn")),
                "director_name": parse_optional_text(
                    "director_name", cell(raw, mapping, "director_name")
                ),
                "phone": normalise_phone(phone_text),
                "email": parse_email(cell(raw, mapping, "email")),
                "address": parse_optional_text("address", cell(raw, mapping, "address")),
                "rating": rating,
            }
            reject_duplicates(clean, line, seen_inn, seen_email, seen_id)
        except (ValueError, ValidationError) as error:
            result.rejected.append(RejectedRow(line, error_text(error), raw))
            continue
        result.rows.append(clean)
        note_partner_fixes(result, line, full_name, clean, causes, phone_text, rating_note)
    return result


def note_partner_fixes(
    result: DatasetResult,
    line: int,
    full_name: str,
    clean: Mapping[str, Any],
    causes: list[str],
    phone_text: str,
    rating_note: str | None,
) -> None:
    """Записать в отчёт всё, что очистка изменила в строке партнёра (кроме пробелов)."""
    form = full_name.partition(" ")[0]
    reason = f" ({'; '.join(causes)})" if causes else ""
    result.fixes.append(
        (line, f"наименование «{full_name}» -> тип {form}, название «{clean['name']}»{reason}")
    )
    if phone_text and clean["phone"] != phone_text:
        result.fixes.append((line, f"телефон {phone_text} -> {clean['phone']}"))
    if rating_note:
        result.fixes.append((line, rating_note))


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


def clean_products(table: Table, mapping: Mapping[str, str]) -> DatasetResult:
    result = new_result("products", table, table.path.name)
    seen_name: dict[str, int] = {}
    seen_id: dict[int, int] = {}
    for line, raw in table.rows:
        try:
            clean = {
                "source_id": parse_source_id(cell(raw, mapping, "source_id")),
                "name": parse_required_text("name", cell(raw, mapping, "name")),
                "price": parse_money(cell(raw, mapping, "price"), "цена"),
                "product_type_id": None,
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


def derive_products(sales: Table, mapping: Mapping[str, str]) -> DatasetResult:
    """Номенклатура из названий в файле продаж (отдельного файла продукции нет).

    Цена за штуку — сумма, делённая на количество, в первой строке с этим названием.
    """
    result = new_result("products", None, "названия продукции из файла " + sales.path.name)
    seen: set[str] = set()
    for _line, raw in sales.rows:
        name = cell(raw, mapping, "product_ref")
        if not name or name.casefold() in seen:
            continue
        try:
            quantity = parse_quantity(cell(raw, mapping, "quantity"))
            amount = parse_money(cell(raw, mapping, "amount"), "сумма")
        except ValueError:
            continue
        seen.add(name.casefold())
        price = (amount / quantity).quantize(CENT, rounding=ROUND_HALF_UP)
        result.rows.append(
            {"source_id": None, "name": name, "price": price, "product_type_id": None}
        )
    result.rows_read = len(result.rows)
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
    table: Table,
    mapping: Mapping[str, str],
    partners: list[dict[str, Any]],
    products: list[dict[str, Any]],
    *,
    products_by_id: bool = True,
) -> DatasetResult:
    """Очистить продажи; products_by_id=False — продукт в файле назван текстом, а не номером."""
    result = new_result("sales_history", table, table.path.name)
    partners_by_id = {partner["partner_id"]: partner for partner in partners}
    partners_by_inn = {partner["inn"]: partner for partner in partners}
    ids = {product["product_id"]: product for product in products} if products_by_id else {}
    products_by_name = {product["name"].casefold(): product for product in products}
    seen_key: dict[tuple, int] = {}
    seen_id: dict[int, int] = {}
    for line, raw in table.rows:
        try:
            sale_date, date_format = parse_date(cell(raw, mapping, "sale_date"))
            result.date_formats[date_format] += 1
            quantity = parse_quantity(cell(raw, mapping, "quantity"))
            amount = parse_money(cell(raw, mapping, "amount"), "сумма")
            partner = resolve_partner(
                cell(raw, mapping, "partner_ref"), partners_by_id, partners_by_inn
            )
            product = resolve_product(cell(raw, mapping, "product_ref"), ids, products_by_name)
            clean = {
                "source_id": parse_source_id(cell(raw, mapping, "source_id")),
                "partner_id": partner["partner_id"],
                "product_id": product["product_id"],
                "quantity": quantity,
                "sale_date": sale_date,
                "amount": amount,
            }
            reject_repeated_sale(clean, line, seen_key, seen_id)
        except (ValueError, ValidationError) as error:
            result.rejected.append(RejectedRow(line, error_text(error), raw))
            continue
        result.rows.append(clean)
        expected = (product["price"] * quantity).quantize(CENT, rounding=ROUND_HALF_UP)
        if amount != expected:
            result.fixes.append(
                (line, f"сумма {amount} не равна количество × цена = {expected}; записана из файла")
            )
    return result


def reject_repeated_sale(
    clean: dict[str, Any], line: int, seen_key: dict[tuple, int], seen_id: dict[int, int]
) -> None:
    """Повтор номера продажи или полностью совпавшая строка — ValueError."""
    source_id = clean["source_id"]
    if source_id is not None and source_id in seen_id:
        raise ValueError(
            f"дубликат: номер продажи {source_id} уже есть в строке {seen_id[source_id]}"
        )
    key = (
        clean["partner_id"],
        clean["product_id"],
        clean["quantity"],
        clean["sale_date"],
        clean["amount"],
    )
    if key in seen_key:
        raise ValueError(f"полный дубликат строки {seen_key[key]}")
    seen_key[key] = line
    if source_id is not None:
        seen_id[source_id] = line


# --- Загрузка ------------------------------------------------------------------------------
def type_ids_by_name(rows: list[dict[str, Any]], id_column: str) -> dict[str, int]:
    return {row["name"].casefold(): row[id_column] for row in rows}


def copy_rows(connection: psycopg.Connection, table: str, rows: list[tuple]) -> None:
    """Загрузить строки командой COPY; текст команды берётся из словаря COPY_SQL."""
    with connection.cursor() as cursor, cursor.copy(COPY_SQL[table]) as copy:
        for row in rows:
            copy.write_row(row)


def clean_files(
    partners_path: Path,
    products_path: Path | None,
    sales_path: Path,
    type_ids: Mapping[str, int],
    last_ids: tuple[int, int, int] = (0, 0, 0),
) -> EtlReport:
    """Прочитать и очистить файлы без обращения к базе.

    type_ids — типы партнёров из справочника (название в нижнем регистре -> id);
    last_ids — наибольшие уже занятые номера партнёров, продукции и продаж.
    """
    partner_table = read_table(partners_path)
    sales_table = read_table(sales_path)
    partner_map = map_columns(partner_table, PARTNER_COLUMNS, REQUIRED_PARTNER_FIELDS)
    sales_map = map_columns(sales_table, SALES_COLUMNS, REQUIRED_SALES_FIELDS)
    if products_path is None:
        products = derive_products(sales_table, sales_map)
    else:
        product_table = read_table(products_path)
        product_map = map_columns(product_table, PRODUCT_COLUMNS, REQUIRED_PRODUCT_FIELDS)
        products = clean_products(product_table, product_map)
    partners = clean_partners(partner_table, partner_map, type_ids)
    assign_ids(partners.rows, "partner_id", last_ids[0])
    assign_ids(products.rows, "product_id", last_ids[1])
    sales = clean_sales(
        sales_table,
        sales_map,
        partners.rows,
        products.rows,
        products_by_id=products_path is not None,
    )
    assign_ids(sales.rows, "sale_id", last_ids[2])
    return EtlReport([partners, products, sales])


def run_import(
    partners_path: Path,
    products_path: Path | None,
    sales_path: Path,
    *,
    replace: bool = False,
    dsn: str | None = None,
) -> EtlReport:
    """Прочитать, очистить и загрузить файлы в одной транзакции; вернуть отчёт."""
    with session(dsn) as connection:
        if replace:
            connection.execute(TRUNCATE_SQL)
        partner_types = connection.execute(SELECT_PARTNER_TYPES_SQL).fetchall()
        last_ids = (
            connection.execute(SELECT_MAX_PARTNER_ID_SQL).fetchone()["max_id"],
            connection.execute(SELECT_MAX_PRODUCT_ID_SQL).fetchone()["max_id"],
            connection.execute(SELECT_MAX_SALE_ID_SQL).fetchone()["max_id"],
        )
        report = clean_files(
            partners_path,
            products_path,
            sales_path,
            type_ids_by_name(partner_types, "partner_type_id"),
            last_ids,
        )
        partners, products, sales = report.datasets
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


def run_source_set(code: str, *, replace: bool = False, dsn: str | None = None) -> EtlReport:
    """Импортировать набор файлов задания курса из SOURCE_SETS («68810» или «59885»)."""
    source = SOURCE_SETS[code]
    return run_import(source.partners, source.products, source.sales, replace=replace, dsn=dsn)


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
        (
            row["sale_id"],
            row["partner_id"],
            row["product_id"],
            row["quantity"],
            row["sale_date"],
            row["amount"],
        )
        for row in rows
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
    parser.add_argument(
        "--set", choices=sorted(SOURCE_SETS), help="набор файлов задания курса из каталога data"
    )
    parser.add_argument("--partners", type=Path, help="файл партнёров")
    parser.add_argument("--products", type=Path, help="файл номенклатуры (необязателен)")
    parser.add_argument("--sales", type=Path, help="файл истории продаж")
    parser.add_argument("--replace", action="store_true", help="очистить таблицы перед импортом")
    parser.add_argument("--dsn", help="строка подключения (по умолчанию PARTNERS_DSN)")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.set and not (args.partners and args.sales):
        parser.error("укажите --set либо файлы --partners и --sales (и по желанию --products)")
    setup_logging(console=False)
    try:
        if args.set:
            report = run_source_set(args.set, replace=args.replace, dsn=args.dsn)
        else:
            report = run_import(
                args.partners, args.products, args.sales, replace=args.replace, dsn=args.dsn
            )
    except (EtlError, DatabaseError) as error:
        print(f"Ошибка импорта: {error}", file=sys.stderr)
        return 1
    print(report.format())
    return 0


if __name__ == "__main__":
    sys.exit(main())
