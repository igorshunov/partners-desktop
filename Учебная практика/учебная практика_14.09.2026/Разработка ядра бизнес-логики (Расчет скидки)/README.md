# Разработка ядра бизнес-логики (Расчет скидки)

[← к описанию репозитория](../../../README.md)

## Задание

Реализовать изолированную функцию расчёта индивидуальной скидки партнёра по суммарному объёму купленной продукции за весь период: до 10 000 — 0 %, от 10 000 до 49 999 — 5 %, от 50 000 до 299 999 — 10 %, от 300 000 и более — 15 %. Оформить код по стандарту (Python — `snake_case`, на строке одна команда). Написать unit-тесты или консольный мини-скрипт для границ 9999, 10000, 49999, 50000, 300000; покрытие тестами должно быть 100 %.

## Что сделано

- Функция `calculate_partner_discount(total_quantity: int | None) -> int` не зависит ни от базы данных,
  ни от Qt: на входе число штук, на выходе процент. Пороги вынесены в кортеж `DISCOUNT_STEPS`
  и проверяются от большего к меньшему. Отсутствие продаж (`None`, то есть `SUM(quantity) IS NULL`) даёт 0 %.
- Тесты (`tests/test_discount.py`, 18 штук): пять границ из задания (9999, 10000, 49999, 50000, 300000),
  соседние значения, ноль, `None`, отрицательное число, очень большое число, порядок порогов.
- Покрытие `app/discount.py` — 100 % по строкам и по ветвлениям.
- Консольный мини-скрипт `scripts/console_demo.py discount` печатает таблицу границ.
- Стиль: имена `snake_case`, на строке одна команда (проверяет `ruff`, вывод ниже).

```python
"""Ядро бизнес-логики: индивидуальная скидка партнёра по суммарному объёму покупок."""

# Пороги проверяются от большего к меньшему: (минимальный объём в штуках, скидка в процентах).
DISCOUNT_STEPS = (
    (300_000, 15),
    (50_000, 10),
    (10_000, 5),
)


def calculate_partner_discount(total_quantity: int | None) -> int:
    """Вернуть скидку партнёра в процентах по общему количеству купленных штук.

    До 10 000 шт. — 0 %, от 10 000 до 49 999 — 5 %, от 50 000 до 299 999 — 10 %,
    от 300 000 — 15 %. Отсутствие продаж (None, то есть SUM(quantity) IS NULL) — 0 %.
    """
    if total_quantity is None:
        return 0
    for threshold, percent in DISCOUNT_STEPS:
        if total_quantity >= threshold:
            return percent
    return 0
```

## Где в репозитории

- [app/discount.py](../../../app/discount.py) — функция;
- [tests/test_discount.py](../../../tests/test_discount.py) — тесты;
- [scripts/console_demo.py](../../../scripts/console_demo.py) — консольный мини-скрипт.

## Как проверить

Тесты не требуют базы данных.

```console
$ uv run pytest tests/test_discount.py -v --cov=app.discount --cov-branch --cov-report=term-missing

tests/test_discount.py::test_boundary_values_from_the_task[9999-0] PASSED [  5%]
tests/test_discount.py::test_boundary_values_from_the_task[10000-5] PASSED [ 11%]
tests/test_discount.py::test_boundary_values_from_the_task[49999-5] PASSED [ 16%]
tests/test_discount.py::test_boundary_values_from_the_task[50000-10] PASSED [ 22%]
tests/test_discount.py::test_boundary_values_from_the_task[300000-15] PASSED [ 27%]
tests/test_discount.py::test_values_around_and_between_the_boundaries[0-0] PASSED [ 33%]
...
Name              Stmts   Miss Branch BrPart  Cover   Missing
-------------------------------------------------------------
app/discount.py       8      0      6      0   100%
-------------------------------------------------------------
TOTAL                 8      0      6      0   100%
============================== 18 passed in 0.04s ==============================
```

```console
$ uv run python scripts/console_demo.py discount
Скидка по общему количеству проданных штук
  всего, шт. | скидка
           0 | 0 %
        9999 | 0 %
       10000 | 5 %
       49999 | 5 %
       50000 | 10 %
      299999 | 10 %
      300000 | 15 %
  нет продаж | 0 %
```

```console
$ uv run ruff check . && uv run ruff format --check .
All checks passed!
66 files already formatted
```

## Результаты в этой папке

- [результат-тестов-скидка.txt](результат-тестов-скидка.txt) — полный вывод тестов с покрытием;
- [результат-консоли-скидка.txt](результат-консоли-скидка.txt) — вывод консольного мини-скрипта;
- [результат-ruff.txt](результат-ruff.txt) — проверка стиля кода.

## Примечания

Рекомендация «допускается javascript» не использовалась: проект целиком на Python. Отрицательный объём (в данных его быть не может: в БД `quantity > 0`) трактуется как «меньше 10 000» и даёт 0 %.
