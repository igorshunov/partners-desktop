"""Сквозная проверка правил очистки на настоящих файлах: результат с правилом и без него.

Для каждого правила очистка выполняется ДВАЖДЫ над одними и теми же настоящими файлами — как
есть и с отключённым правилом — и результаты сравниваются. Три исхода, и все называются вслух:
  сработало        — в файлах есть то, на что действует правило, и без правила результат другой;
  НЕ СРАБОТАЛО     — данные есть, а разницы нет (дефект правила; код возврата 1);
  нечего проверять — в настоящих файлах нет того, на что действует правило (не успех).
Есть ли в файлах то, на что действует правило, определяется по сырому тексту файла, а не по
результату очистки. База данных не нужна: очистка выполняется в памяти (`clean_files`).

Запуск:  uv run python scripts/etl_rules_check.py
"""

import re
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import etl  # noqa: E402
from app.etl import SOURCE_SETS, clean_files  # noqa: E402

SEED = (ROOT / "db" / "seed_reference.sql").read_text(encoding="utf-8")
TYPE_NAMES = re.findall(r"\('([^']+)'\)", SEED.split("INSERT INTO product_types")[0])
TYPE_IDS = {name.casefold(): number for number, name in enumerate(TYPE_NAMES, start=1)}
SET_A = SOURCE_SETS["59885"]
SET_B = SOURCE_SETS["68810"]
WORKED, FAILED, NOTHING = "сработало", "НЕ СРАБОТАЛО", "нечего проверять"
DATE_PATTERN = re.compile(r"\d{2,4}[-./]\d\d[-./]\d{2,4}")


def cleaned(source) -> list:
    return clean_files(source.partners, source.products, source.sales, TYPE_IDS).datasets


def raw_text(path: Path) -> str:
    return etl.decode_file(path)[0]


def only_iso_dates(text: str):
    """Правило выключено: допустим единственный формат даты ГГГГ-ММ-ДД."""
    return datetime.strptime(etl.clean_text(text), "%Y-%m-%d").date(), "ГГГГ-ММ-ДД"


def type_without_cleaning(full_name: str, type_ids):
    """Правило выключено: тип отделён, а остальное оставлено как в файле."""
    form, _, rest = full_name.partition(" ")
    return type_ids[form.casefold()], rest, []


def run_check(
    title: str, trigger: str, present: bool, switch_off: Callable, result: Callable
) -> bool:
    """Выполнить очистку с правилом и без него; вернуть False, если правило без эффекта."""
    with_rule = result()
    with switch_off():
        try:
            without_rule = result()
        except (etl.EtlError, ValueError, KeyError) as error:
            without_rule = f"очистка не выполнена: {type(error).__name__}"
    if not present:
        verdict = NOTHING
    elif with_rule != without_rule:
        verdict = WORKED
    else:
        verdict = FAILED
    print(f"[{verdict}] {title}")
    print(f"    в файлах: {trigger}")
    print(f"    с правилом:  {with_rule}")
    print(f"    без правила: {without_rule}")
    return verdict != FAILED


def patched(name: str, replacement):
    return lambda: mock.patch.object(etl, name, replacement)


def main() -> int:
    def names_b() -> list[str]:
        return [row["name"] for row in cleaned(SET_B)[0].rows]

    def petrov() -> list[str]:
        return [name for name in names_b() if "Петров" in name]

    def petrov_letters() -> list[str]:
        """Инициалы Петрова с кодами символов: латинские буквы отличаются от русских."""
        shown = []
        for name in petrov():
            codes = " ".join(f"U+{ord(letter):04X}" for letter in name[7:] if letter.isalpha())
            shown.append(f"{name} ({codes})")
        return shown

    partners_text = raw_text(SET_B.partners)
    sales_text = raw_text(SET_B.sales)
    ratings_text = raw_text(SET_A.partners)
    results = [
        run_check(
            "кавычки вокруг названия убираются",
            'ООО "Вектор", ООО "Альфа", АО "Технолоджис" (partners_raw.csv)',
            '""' in partners_text or ' "' in partners_text,
            patched("strip_quotes", lambda text: text),
            names_b,
        ),
        run_check(
            "точки перед названием убираются",
            "«ИП ...Петров  A.B.» (partners_raw.csv)",
            "..." in partners_text,
            patched("LEADING_DOTS", re.compile(r"^(?!)")),
            petrov,
        ),
        run_check(
            "латинские буквы в инициалах заменяются русскими",
            "«A.B.» латиницей (partners_raw.csv)",
            re.search(r"(?<![A-Za-z])[A-Z]\.[A-Z]\.", partners_text) is not None,
            patched("fix_latin_initials", lambda text: text),
            petrov_letters,
        ),
        run_check(
            "тип партнёра выделяется из наименования",
            "ООО, ИП, АО перед названием (partners_raw.csv)",
            re.search(r"(ООО|ИП|АО) ", partners_text) is not None,
            patched("split_partner_name", type_without_cleaning),
            names_b,
        ),
        run_check(
            "кодировка Windows-1251 определяется",
            "products_raw.csv не читается как UTF-8",
            not _is_utf8(SET_B.products),
            patched("ENCODINGS", (("utf-8-sig", "UTF-8"),)),
            lambda: [row["name"] for row in cleaned(SET_B)[1].rows],
        ),
        run_check(
            "даты разных видов приводятся к ГГГГ-ММ-ДД",
            "ДД.ММ.ГГГГ, ГГГГ/ММ/ДД, ГГГГ-ММ-ДД, ДД-ММ-ГГГГ, ГГГГ.ММ.ДД, дата с пробелами",
            len({re.sub(r"\d", "9", found) for found in DATE_PATTERN.findall(sales_text)}) > 1,
            patched("parse_date", only_iso_dates),
            lambda: sorted(row["sale_date"].isoformat() for row in cleaned(SET_B)[2].rows),
        ),
        run_check(
            "продажа несуществующего партнёра отклоняется",
            "продажа 1003: партнёр 999 нет в partners_raw.csv",
            "999" in sales_text,
            patched("resolve_partner", lambda ref, by_id, by_inn: {"partner_id": int(ref)}),
            lambda: sorted(row["partner_id"] for row in cleaned(SET_B)[2].rows),
        ),
        run_check(
            "рейтинг: дробный округляется, пустой — ноль (без правила строки отклоняются)",
            "рейтинги 4.8, 4.2 и пустой (import_partners.csv)",
            "4.8" in ratings_text and ",\n" in ratings_text.replace("\r\n", "\n"),
            patched("parse_import_rating", lambda text: (int(text or 0), None)),
            lambda: [row["rating"] for row in cleaned(SET_A)[0].rows],
        ),
        run_check(
            "телефон приводится к единому виду",
            "+7 (999) 111-22-33 и +78125554433 (import_partners.csv)",
            "(999)" in ratings_text,
            patched("normalise_phone", lambda text: text or None),
            lambda: [row["phone"] for row in cleaned(SET_A)[0].rows],
        ),
    ]
    duplicates = sum(
        "дубликат" in rejected.reason
        for source in (SET_A, SET_B)
        for dataset in cleaned(source)
        for rejected in dataset.rejected
    )
    print(f"[{NOTHING}] дубликаты партнёров, продукции и продаж отклоняются")
    print(
        "    в файлах: повторов ИНН, email, номеров и целых строк нет "
        f"(отклонено как дубликаты: {duplicates})"
    )
    print("    правило проверено тестами на копиях настоящих строк (tests/test_etl.py)")
    if all(results):
        print("Итог: каждое правило, для которого в файлах есть данные, меняет результат.")
        return 0
    print("Итог: ЕСТЬ ПРАВИЛО БЕЗ ЭФФЕКТА.")
    return 1


def _is_utf8(path: Path) -> bool:
    try:
        path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


if __name__ == "__main__":
    sys.exit(main())
