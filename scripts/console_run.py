"""Консольный запуск ядра приложения без окон: скидка, партнёр со скидкой, материалы, история.

Запуск:  PARTNERS_DSN=... uv run python scripts/console_run.py discount|partner|materials|history
Нужна база с загруженными данными задания 68810 (scripts/dev_db.sh reset).
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import repository  # noqa: E402
from app.db import DatabaseError  # noqa: E402
from app.discount import calculate_partner_discount  # noqa: E402
from app.logging_setup import setup_logging  # noqa: E402
from app.materials import calculate_material_consumption, explain_material_error  # noqa: E402
from app.ui.formatting import format_discount  # noqa: E402

BOUNDARY_VALUES = (0, 9999, 10000, 49999, 50000, 299999, 300000)
PARTNER_IDS = (1, 3, 4, 999)
MATERIAL_CASES = (
    ("обычный расчёт", (1, 1, 10, 2.0, 3.0)),
    ("округление вверх (73,08 -> 74)", (1, 2, 10, 2.0, 3.0)),
    ("несуществующий тип продукции", (99, 1, 10, 2.0, 3.0)),
    ("несуществующий тип материала", (1, 99, 10, 2.0, 3.0)),
    ("отрицательный параметр 1", (1, 1, 10, -2.0, 3.0)),
    ("отрицательный параметр 2", (1, 1, 10, 2.0, -3.0)),
    ("количество равно нулю", (1, 1, 0, 2.0, 3.0)),
    ("количество меньше нуля", (1, 1, -4, 2.0, 3.0)),
)
HISTORY_PARTNER_ID = 4


def show_discount() -> None:
    print("Скидка по общему количеству проданных штук")
    print(f"{'всего, шт.':>12} | скидка")
    for total in BOUNDARY_VALUES:
        print(f"{total:>12} | {format_discount(calculate_partner_discount(total))}")
    print(f"{'нет продаж':>12} | {format_discount(calculate_partner_discount(None))}")


def show_partner() -> None:
    print("Данные партнёра, дополненные суммой продаж и скидкой")
    for partner_id in PARTNER_IDS:
        partner = repository.get_partner_with_discount(partner_id)
        if partner is None:
            print(f"№ {partner_id}: партнёр не найден")
            continue
        print(
            f"№ {partner_id}: {partner['partner_type']} {partner['name']}, "
            f"ИНН {partner['inn']}, email {partner['email']}, "
            f"продано {partner['total_quantity']} шт., "
            f"скидка {format_discount(partner['discount_percent'])}"
        )


def show_materials() -> None:
    print("Расчёт материалов: тип продукции, тип материала, количество, параметр 1, параметр 2")
    for title, arguments in MATERIAL_CASES:
        result = calculate_material_consumption(*arguments)
        reason = f"  ({explain_material_error(*arguments)})" if result == -1 else ""
        print(f"{title:<32} {arguments} -> {result}{reason}")


def show_history() -> None:
    print(f"История реализации партнёра № {HISTORY_PARTNER_ID}")
    print(f"{'Наименование продукции':<36}{'Кол-во, шт.':>12}  {'Дата':<12}{'Сумма, руб.':>16}")
    for row in repository.list_partner_history(HISTORY_PARTNER_ID):
        date_text = row["sale_date"].strftime("%d.%m.%Y")
        print(
            f"{row['product_name']:<36}{row['quantity']:>12}  {date_text:<12}{row['sale_sum']:>16}"
        )


COMMANDS = {
    "discount": show_discount,
    "partner": show_partner,
    "materials": show_materials,
    "history": show_history,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Консольный запуск ядра приложения")
    parser.add_argument("command", choices=sorted(COMMANDS))
    args = parser.parse_args(argv)
    setup_logging(console=False)
    try:
        COMMANDS[args.command]()
    except DatabaseError as error:
        print(f"Ошибка базы данных: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
