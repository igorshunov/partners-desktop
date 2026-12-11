# Интеграция с БД и агрегация данных (SQL + Backend)

[← к описанию репозитория](../../../README.md)

## Задание

Функция расчёта скидки принимает общее количество товара; это количество нужно динамически забирать из базы данных для каждого
партнёра. Подключить базу к коду (через ORM или native-драйвер, например `psycopg2`, `pyodbc`) либо реализовать API для
асинхронного обращения клиентской стороны на JavaScript. Написать функцию или метод, который SQL-запросом с группировкой
(`SUM(quantity)` и `LEFT JOIN`) получает из `sales_history` суммарный объём продаж конкретного партнёра. Объединить запрос
с функцией расчёта скидки из предыдущего задания: на выходе — объект или словарь с данными партнёра, дополненный его
текущим процентом скидки.

## Что сделано

- **Подключение** — native-драйвер **psycopg 3** (`app/db.py`), ORM не используется. Строка подключения берётся из переменной
  окружения `PARTNERS_DSN`; результаты запросов приходят словарями (`dict_row`). Контекстный менеджер `session()` даёт
  соединение на одну операцию: `commit` при успехе, `rollback` при ошибке, затем закрытие. Недоступная СУБД превращается в
  `DatabaseUnavailableError` с понятным текстом и записью в `app.log`.
- **Суммарный объём партнёра** — `get_partner_total_quantity(partner_id)` выполняет запрос `TOTAL_QUANTITY_SQL` с
  `LEFT JOIN` и `SUM(quantity)`. Если продаж нет, `SUM` даёт `NULL`, и функция возвращает 0; для несуществующего партнёра
  запрос не возвращает строк, и функция возвращает `None`.
- **Партнёр со скидкой** — `get_partner_with_discount(partner_id)` объединяет карточку партнёра (`SELECT_PARTNER_SQL`), сумму
  продаж и скидку (`calculate_partner_discount`) в один словарь: поля партнёра (`partner_id`, `partner_type_id`,
  `partner_type`, `name`, `inn`, `director_name`, `phone`, `email`, `address`, `rating`) плюс `total_quantity` и
  `discount_percent`. Несуществующий партнёр даёт `None`.
- **Список всех партнёров** — `list_partners(search)` получает суммы одним запросом `LIST_PARTNERS_SQL` с тем же `LEFT JOIN`
  и `GROUP BY` (не по запросу на каждого партнёра); необязательный поиск идёт параметром `pattern` внутри постоянного текста.
- Значения передаются параметрами (`%s`, `%(имя)s`), текст каждого запроса — постоянная строка (это проверяет аудит, см. задание
  «Модульное тестирование (Unit Testing) и аудит безопасности»).

Запрос суммы продаж одного партнёра (`TOTAL_QUANTITY_SQL`):

```sql
SELECT SUM(s.quantity) AS total_quantity
FROM partners AS p
LEFT JOIN sales_history AS s ON s.partner_id = p.partner_id
WHERE p.partner_id = %s
GROUP BY p.partner_id
```

Запрос списка с суммами (`LIST_PARTNERS_SQL`):

```sql
SELECT p.partner_id,
       pt.name AS partner_type,
       p.name,
       p.inn,
       p.director_name,
       p.phone,
       p.email,
       p.address,
       p.rating,
       SUM(s.quantity) AS total_quantity
FROM partners AS p
JOIN partner_types AS pt ON pt.partner_type_id = p.partner_type_id
LEFT JOIN sales_history AS s ON s.partner_id = p.partner_id
WHERE %(pattern)s::text IS NULL
   OR p.name ILIKE %(pattern)s::text
   OR p.inn ILIKE %(pattern)s::text
   OR p.email ILIKE %(pattern)s::text
   OR p.director_name ILIKE %(pattern)s::text
   OR p.phone ILIKE %(pattern)s::text
GROUP BY p.partner_id, pt.name
ORDER BY p.name, p.partner_id
```

Объединение запроса и функции скидки:

```python
def with_discount(row: dict[str, Any]) -> dict[str, Any]:
    """Дополнить строку партнёра суммой продаж (без продаж — 0) и процентом скидки."""
    total_quantity = row.get("total_quantity")
    result = dict(row)
    result["total_quantity"] = int(total_quantity) if total_quantity is not None else 0
    result["discount_percent"] = calculate_partner_discount(total_quantity)
    return result


def get_partner_with_discount(partner_id: int, dsn: str | None = None) -> dict[str, Any] | None:
    """Данные партнёра, дополненные суммой продаж и текущим процентом скидки."""
    partner = get_partner(partner_id, dsn)
    if partner is None:
        return None
    total_quantity = get_partner_total_quantity(partner_id, dsn)
    return with_discount({**partner, "total_quantity": total_quantity})
```

## Где в репозитории

- [app/db.py](../../../app/db.py) — подключение, `session()`, исключения слоя данных;
- [app/repository.py](../../../app/repository.py) — `TOTAL_QUANTITY_SQL`, `LIST_PARTNERS_SQL`, `get_partner_total_quantity`, `get_partner_with_discount`, `list_partners`;
- [app/discount.py](../../../app/discount.py) — функция скидки из предыдущего задания;
- [scripts/console_run.py](../../../scripts/console_run.py) — консольный запуск (команда `partner`);
- [tests/test_repository.py](../../../tests/test_repository.py) — тесты слоя запросов; [tests/conftest.py](../../../tests/conftest.py) — фикстуры базы.

## Как проверить

Нужна база с настоящими данными (набор задания «Инфраструктура данных и ETL (База данных в 3NF)», 68810): `createdb partners`, `psql -d partners -f db/schema.sql -f db/seed_reference.sql`,
`export PARTNERS_DSN=...`, `uv run python -m app.etl --set 68810` (подробности — в [README репозитория](../../../README.md);
одной командой — `scripts/dev_db.sh reset`).

```bash
uv run python scripts/console_run.py partner
```

<!-- вывод: результат-консоли-партнёр.txt -->
```console
$ uv run python scripts/console_run.py partner
Данные партнёра, дополненные суммой продаж и скидкой
№ 1: ООО Вектор, ИНН 7701234567, email vector@mail.ru, продано 2 шт., скидка 0%
№ 3: АО Технолоджис, ИНН 5003456789, email info@techno.ru, продано 3 шт., скидка 0%
№ 4: ООО Альфа, ИНН 7704567890, email alpha@gmail.com, продано 10 шт., скидка 0%
№ 999: партнёр не найден
```
<!-- /вывод -->

Партнёр № 999 не существует, и функция честно отвечает «партнёр не найден». У настоящих партнёров из файла продаж — от 1 до 10 штук
(здесь 2, 3 и 10), поэтому **все они получают 0%**: до первой ступени (10 000 шт.) данные не доходят. Ступени 5, 10 и 15 %
доказаны не этим выводом, а тестами `tests/test_repository.py`: фикстура `boundary_db` (в `tests/conftest.py`) берёт настоящих партнёров
из файла в одноразовой схеме базы и достраивает им отгрузки до граничных объёмов — партнёры № 1–5 получают 9999, 10000, 49999, 50000
и 299999 шт.; добавленный партнёр № 6 «Граничный объём» получает 300000 шт., а добавленный партнёр № 7 «Без продаж» не имеет продаж
вовсе. Тест `test_boundary_partners` проверяет для каждого из них и сумму, и скидку,
`test_partner_without_sales_shows_zero_and_does_not_crash` — партнёра без продаж.

```bash
uv run pytest tests/test_repository.py -v
```

Вывод — начало (список, ступени скидки, граничные партнёры, партнёр с данными и несуществующий партнёр) и конец; полный — в
[результат-тестов-репозитория.txt](результат-тестов-репозитория.txt):

<!-- вывод: результат-тестов-репозитория.txt голова=19 хвост=4 -->
```console
$ uv run pytest tests/test_repository.py -v
============================= test session starts ==============================
platform darwin -- Python 3.12.13, pytest-9.2.0, pluggy-1.7.0 -- /Users/igor/projects/college/partners-desktop/.venv/bin/python
rootdir: /Users/igor/projects/college/partners-desktop
configfile: pyproject.toml
plugins: cov-7.1.0
collecting ... collected 43 items

tests/test_repository.py::test_list_is_sorted_by_name_and_carries_discounts PASSED [  2%]
tests/test_repository.py::test_list_carries_every_discount_step PASSED   [  4%]
tests/test_repository.py::test_partner_without_sales_shows_zero_and_does_not_crash PASSED [  6%]
tests/test_repository.py::test_boundary_partners[1-9999-0] PASSED        [  9%]
tests/test_repository.py::test_boundary_partners[2-10000-5] PASSED       [ 11%]
tests/test_repository.py::test_boundary_partners[3-49999-5] PASSED       [ 13%]
tests/test_repository.py::test_boundary_partners[4-50000-10] PASSED      [ 16%]
tests/test_repository.py::test_boundary_partners[5-299999-10] PASSED     [ 18%]
tests/test_repository.py::test_boundary_partners[6-300000-15] PASSED     [ 20%]
tests/test_repository.py::test_partner_with_discount_contains_the_partner_data PASSED [ 23%]
tests/test_repository.py::test_unknown_partner_gives_none PASSED         [ 25%]
...
tests/test_repository.py::test_reference_lists PASSED                    [ 97%]
tests/test_repository.py::test_unavailable_database_raises_a_readable_error PASSED [100%]

============================== 43 passed in 0.99s ==============================
```
<!-- /вывод -->

Тот же запрос питает главное окно. Снимок сделан сценарием `scripts/screenshots.py`: его шаг 2 добавляет отгрузки в одноразовую
схему и доводит объёмы до порогов; на самих настоящих данных все карточки показывали бы 0%. Так что ступени 5, 10 и 15 % на снимке —
результат добавленных отгрузок, а не настоящих продаж (таблица «карточка — объём — скидка» есть в задании «Разработка ядра
бизнес-логики (Расчет скидки)»).

![Главное окно: скидки, посчитанные запросом со списком партнёров](02-главное-окно-скидки-по-объёму.png)

## Результаты в этой папке

- [результат-консоли-партнёр.txt](результат-консоли-партнёр.txt) — вывод консольного запуска: партнёры со скидкой и несуществующий № 999;
- [результат-тестов-репозитория.txt](результат-тестов-репозитория.txt) — полный вывод тестов слоя запросов;
- [02-главное-окно-скидки-по-объёму.png](02-главное-окно-скидки-по-объёму.png) — главное окно со скидками, посчитанными по сумме продаж.

## Примечания

- Вместо API на JavaScript выбран первый вариант задания — прямое подключение native-драйвером: приложение настольное, клиентской
  стороны на JavaScript в нём нет.
- Партнёр без продаж получает 0% и не вызывает ошибки: `LEFT JOIN` оставляет его в выборке, а `NULL` из `SUM` обрабатывается
  двумя путями. В `list_partners` функция скидки получает `None` (суммарный объём в словаре `with_discount` становится 0); в
  `get_partner_with_discount` функция получает уже 0, потому что `get_partner_total_quantity` превращает `NULL` в 0. В обоих случаях
  скидка равна 0%.
- В настоящих данных партнёра без продаж нет, поэтому этот случай проверяется на партнёре, добавленном фикстурой `boundary_db`;
  тесты работают в одноразовой схеме базы и не затрагивают рабочие данные.
