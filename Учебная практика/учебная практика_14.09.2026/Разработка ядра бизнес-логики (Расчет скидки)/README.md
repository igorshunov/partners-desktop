# Разработка ядра бизнес-логики (Расчет скидки)

[← к описанию репозитория](../../../README.md)

## Задание

Написать изолированную функцию (например, `calculate_partner_discount(total_quantity: int) -> int`), которая по суммарному
объёму продукции, купленной партнёром за весь период, возвращает процент его индивидуальной скидки: меньше 10 000 ед. — 0 %,
от 10 000 до 49 999 — 5 %, от 50 000 до 299 999 — 10 %, от 300 000 и более — 15 %. Код оформить по стандарту кодирования
(для Python — `snake_case`, в строке строго одна команда; в задании допускается и JavaScript). Написать unit-тесты или
консольный мини-скрипт, проверяющий пограничные значения 9999, 10000, 49999, 50000, 300000; покрытие тестами — 100 %.

## Что сделано

- Функция `calculate_partner_discount(total_quantity: int | None) -> int` лежит в `app/discount.py` и не зависит ни от базы
  данных, ни от Qt: на входе число штук, на выходе целый процент. Пороги вынесены в кортеж `DISCOUNT_STEPS` и проверяются
  от большего к меньшему. Отсутствие продаж (`None`, то есть `SUM(quantity) IS NULL`) даёт 0 %.
- Тесты — `tests/test_discount.py`. Первыми идут пять границ из задания (9999, 10000, 49999, 50000, 300000), затем соседние
  значения (0, 1, 9998, 10001, 25000, 50001, 299999, 300001, миллиард), партнёр без продаж (`None`), отрицательное число,
  целочисленность результата и порядок порогов.
- Покрытие `app/discount.py` — 100 % по строкам и по ветвлениям (ключ `--cov-branch`, столбцы `Branch` и `BrPart` в выводе ниже).
- Консольный мини-скрипт `scripts/console_run.py discount` печатает таблицу тех же границ.
- Стиль: имена `snake_case`, на строке одна команда. Это проверяет `ruff` (правила `E701`/`E702`/`E703` — несколько команд
  в строке, `N` — именование).

Весь модуль целиком:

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
- [scripts/console_run.py](../../../scripts/console_run.py) — консольный мини-скрипт (команда `discount`);
- [app/repository.py](../../../app/repository.py) — здесь функция вызывается для каждого партнёра списка (см. задание «Интеграция с БД и агрегация данных»);
- [tests/test_repository.py](../../../tests/test_repository.py) и [tests/conftest.py](../../../tests/conftest.py) — проверка границ на партнёрах в базе (фикстура `boundary_db`).

## Как проверить

Тесты и консольная таблица не требуют базы данных.

```bash
uv run pytest tests/test_discount.py -v --cov=app.discount --cov-branch --cov-report=term-missing
```

Первые пять строк — граничные значения из задания:

<!-- вывод: результат-тестов-скидка.txt -->
```console
$ uv run pytest tests/test_discount.py -v --cov=app.discount --cov-branch --cov-report=term-missing
============================= test session starts ==============================
platform darwin -- Python 3.12.13, pytest-9.2.0, pluggy-1.7.0 -- /Users/igor/projects/college/partners-desktop/.venv/bin/python
rootdir: /Users/igor/projects/college/partners-desktop
configfile: pyproject.toml
plugins: cov-7.1.0
collecting ... collected 18 items

tests/test_discount.py::test_boundary_values_from_the_task[9999-0] PASSED [  5%]
tests/test_discount.py::test_boundary_values_from_the_task[10000-5] PASSED [ 11%]
tests/test_discount.py::test_boundary_values_from_the_task[49999-5] PASSED [ 16%]
tests/test_discount.py::test_boundary_values_from_the_task[50000-10] PASSED [ 22%]
tests/test_discount.py::test_boundary_values_from_the_task[300000-15] PASSED [ 27%]
tests/test_discount.py::test_values_around_and_between_the_boundaries[0-0] PASSED [ 33%]
tests/test_discount.py::test_values_around_and_between_the_boundaries[1-0] PASSED [ 38%]
tests/test_discount.py::test_values_around_and_between_the_boundaries[9998-0] PASSED [ 44%]
tests/test_discount.py::test_values_around_and_between_the_boundaries[10001-5] PASSED [ 50%]
tests/test_discount.py::test_values_around_and_between_the_boundaries[25000-5] PASSED [ 55%]
tests/test_discount.py::test_values_around_and_between_the_boundaries[50001-10] PASSED [ 61%]
tests/test_discount.py::test_values_around_and_between_the_boundaries[299999-10] PASSED [ 66%]
tests/test_discount.py::test_values_around_and_between_the_boundaries[300001-15] PASSED [ 72%]
tests/test_discount.py::test_values_around_and_between_the_boundaries[1000000000-15] PASSED [ 77%]
tests/test_discount.py::test_partner_without_sales_gets_zero_percent PASSED [ 83%]
tests/test_discount.py::test_negative_total_is_treated_as_no_discount PASSED [ 88%]
tests/test_discount.py::test_result_is_an_integer_percent PASSED         [ 94%]
tests/test_discount.py::test_steps_are_ordered_from_largest_threshold PASSED [100%]

================================ tests coverage ================================
______________ coverage: platform darwin, python 3.12.13-final-0 _______________

Name              Stmts   Miss Branch BrPart  Cover   Missing
-------------------------------------------------------------
app/discount.py       8      0      6      0   100%
-------------------------------------------------------------
TOTAL                 8      0      6      0   100%
============================== 18 passed in 0.03s ==============================
```
<!-- /вывод -->

Консольный мини-скрипт:

```bash
uv run python scripts/console_run.py discount
```

<!-- вывод: результат-консоли-скидка.txt -->
```console
$ uv run python scripts/console_run.py discount
Скидка по общему количеству проданных штук
  всего, шт. | скидка
           0 | 0%
        9999 | 0%
       10000 | 5%
       49999 | 5%
       50000 | 10%
      299999 | 10%
      300000 | 15%
  нет продаж | 0%
```
<!-- /вывод -->

Стиль кода (`ruff`):

<!-- вывод: результат-ruff.txt -->
```console
$ uv run ruff check .
All checks passed!

$ uv run ruff format --check .
71 files already formatted
```
<!-- /вывод -->

### Скидка в окне приложения

Настоящие данные (файл `sales_history_raw.csv`) очень малы: у каждого партнёра от 1 до 10 штук, поэтому в приложении,
загруженном из этих файлов, у всех партнёров скидка 0% (так её и показывает первое окно, снимок
[01-главное-окно-список-партнеров.png](../Наполнение%20интерфейса,%20отладка%20и%20стресс-тестирование/01-главное-окно-список-партнеров.png)).
Чтобы увидеть остальные ступени, шаг 2 сценария `scripts/screenshots.py` сам добавляет отгрузки в одноразовую схему базы,
доводя объёмы партнёров до порогов 9999 / 10000 / 49999 / 50000 / 300000, и снимает окно. Ниже — настоящее начало вывода
сценария (шаги 1 и 2) и его последняя строка; полный ход лежит в
[docs/proofs/результат-сценария.txt](../../../docs/proofs/результат-сценария.txt):

<!-- вывод: ../../../docs/proofs/результат-сценария.txt голова=20 хвост=1 -->
```console
$ uv run python scripts/screenshots.py
Сценарий offscreen: схема scenario_a9fdd781a1, журнал app.log
Шаг 1. Главное окно: карточки партнёров по руководству по стилю
  [ок] заголовок главного окна «CRM: Реестр партнеров»
  [ок] в списке 5 карточек, как строк в таблице partners
  [ок] карточка «ООО | Вектор»: директора и телефона в файле нет, написано прямо, скидка 0%
  [ок] в наименовании «ИП ...Петров A.B.» выделен тип ИП, лишнее убрано
  снимок: 01-главное-окно-список-партнеров.png
Шаг 2. Скидка по объёму: отгрузки до границ ступеней 9999 / 10000 / 49999 / 50000 / 300000
  [ок] партнёр 5: SUM(quantity) = 9999
  [ок] партнёр 3: SUM(quantity) = 10000
  [ок] партнёр 2: SUM(quantity) = 49999
  [ок] партнёр 1: SUM(quantity) = 50000
  [ок] партнёр 4: SUM(quantity) = 300000
  [ок] партнёр 5: 9999 шт. -> 0%
  [ок] партнёр 3: 10000 шт. -> 5%
  [ок] партнёр 2: 49999 шт. -> 5%
  [ок] партнёр 1: 50000 шт. -> 10%
  [ок] партнёр 4: 300000 шт. -> 15%
  снимок: 02-главное-окно-скидки-по-объёму.png
...
Сценарий выполнен: проверок 86, снимков 25
```
<!-- /вывод -->

![Главное окно: скидки на объёмах, добавленных шагом 2 сценария](02-главное-окно-скидки-по-объёму.png)

Ступени 5, 10 и 15 % на снимке относятся именно к этим добавленным отгрузкам, а не к настоящим продажам из файла:

| Карточка | Партнёр № | Объём после шага 2, шт. | Скидка на снимке |
|---|---|---|---|
| ООО \| Альфа | 4 | 300000 | 15% |
| ООО \| Вектор | 1 | 50000 | 10% |
| ИП \| Петров А.В. | 2 | 49999 | 5% |
| ИП \| Сидоров И.И. | 5 | 9999 | 0% |
| АО \| Технолоджис | 3 | 10000 | 5% |

Сама граничная логика доказана двумя слоями проверок, а не снимком: юнит-тестами функции (вывод выше) и тестами
`tests/test_repository.py`, где фикстура `boundary_db` (в `tests/conftest.py`) строит в одноразовой схеме партнёров с
граничными объёмами поверх настоящих строк файла; их вывод — в задании «Интеграция с БД и агрегация данных».

## Результаты в этой папке

- [результат-тестов-скидка.txt](результат-тестов-скидка.txt) — полный вывод тестов с покрытием по ветвлениям;
- [результат-консоли-скидка.txt](результат-консоли-скидка.txt) — вывод консольного мини-скрипта;
- [результат-ruff.txt](результат-ruff.txt) — проверка стиля кода;
- [02-главное-окно-скидки-по-объёму.png](02-главное-окно-скидки-по-объёму.png) — главное окно со ступенями скидки на объёмах, добавленных сценарием.

## Примечания

- Возможность писать на JavaScript («допускается javascript» в задании) не использована: проект целиком на Python.
- Границы включаются в верхнюю ступень (`>=`): ровно 10 000 даёт 5 %, ровно 50 000 — 10 %, ровно 300 000 — 15 %; 49 999 и 299 999
  остаются в нижней ступени.
- Отрицательный объём (в данных его быть не может: в базе `quantity > 0`) трактуется как «меньше 10 000» и даёт 0 %.
- Тип параметра `int | None`: `None` означает «продаж нет» и приходит из `SUM(quantity)`, которая для партнёра без продаж равна `NULL`.
