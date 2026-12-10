# Интеграция с БД и агрегация данных (SQL + Backend)

[← к описанию репозитория](../../../README.md)

## Задание

Подключить базу данных к коду (ORM или native-драйвер) и написать функцию, которая SQL-запросом с группировкой (`SUM(quantity)` и `LEFT JOIN`) получает из `sales_history` суммарный объём продаж партнёра; объединить запрос с функцией расчёта скидки: на выходе — словарь с данными партнёра и его текущим процентом скидки.

## Что сделано

- Подключение — native-драйвер **psycopg 3** (`app/db.py`); строка подключения берётся из переменной окружения
  `PARTNERS_DSN`; результаты запросов возвращаются словарями.
- `get_partner_total_quantity(partner_id)` выполняет запрос с `LEFT JOIN` и `SUM(quantity)`; если продаж нет,
  `SUM` даёт `NULL`, и функция возвращает 0, а для несуществующего партнёра — `None`.
- `get_partner_with_discount(partner_id)` объединяет карточку партнёра, сумму продаж и скидку
  (`calculate_partner_discount`) в один словарь: поля партнёра плюс `total_quantity` и `discount_percent`.
- Список всех партнёров (`list_partners`) получает суммы одним запросом с тем же `LEFT JOIN` и группировкой.
- Значения передаются параметрами `%s`, текст запроса — постоянная строка.

Запрос суммы продаж партнёра:

```sql
SELECT SUM(s.quantity) AS total_quantity
FROM partners AS p
LEFT JOIN sales_history AS s ON s.partner_id = p.partner_id
WHERE p.partner_id = %s
GROUP BY p.partner_id
```

## Где в репозитории

- [app/db.py](../../../app/db.py) — подключение;
- [app/repository.py](../../../app/repository.py) — `get_partner_total_quantity`, `get_partner_with_discount`, `list_partners`;
- [tests/test_repository.py](../../../tests/test_repository.py) — тесты (в том числе граничные партнёры демо-данных).

## Как проверить

Нужна база с демонстрационными данными: `scripts/dev_db.sh reset` и переменная окружения `PARTNERS_DSN` (см. [README репозитория](../../../README.md)).

```console
$ uv run python scripts/console_demo.py partner
Данные партнёра, дополненные суммой продаж и скидкой
№ 1: ООО Вектор, ИНН 5001234501, email info@vector.example.com, продано 312400 шт., скидка 15 %
№ 3: ИП Орлов П. С., ИНН 164401234503, email orlov@example.org, продано 0 шт., скидка 0 %
№ 4: ООО Сибирский торг, ИНН 5405456704, email torg@sibtorg.example.com, продано 49999 шт., скидка 5 %
№ 999: партнёр не найден
```

Партнёр № 3 без продаж получает 0 % и программа не падает; несуществующий № 999 даёт «не найден».
Тесты репозитория: `40 passed in 0.75s`.

## Результаты в этой папке

- [результат-консоли-партнёр.txt](результат-консоли-партнёр.txt) — вывод консольной демонстрации;
- [результат-тестов-репозитория.txt](результат-тестов-репозитория.txt) — вывод тестов слоя запросов.
