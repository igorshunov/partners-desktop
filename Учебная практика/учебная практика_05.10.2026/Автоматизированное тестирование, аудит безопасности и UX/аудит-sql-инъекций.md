# Аудит безопасности: защита от SQL-инъекций

Документ отвечает на требование заданий «Модульное тестирование (Unit Testing) и аудит безопасности»
и «Автоматизированное тестирование, аудит безопасности и UX»: все запросы к базе данных
параметризованы, прямая конкатенация строк в SQL не используется.

## Вывод

В коде приложения (пакет `app`) найдено вызовов, выполняющих SQL: <!--n-->20<!--/n--> (`execute()` и `copy()`).
Во всех них текст запроса — готовая константа, объявленная на уровне модуля; значения,
которые вводит пользователь, передаются отдельным аргументом (`%s`, `%(имя)s`) и драйвер
`psycopg` отправляет их на сервер отдельно от текста запроса. Ни f-строк, ни `+`, ни `%`,
ни `.format()` при сборке SQL нет. Динамические части запроса (необязательный поиск и границы
периода) решены условиями внутри постоянного текста — `%(pattern)s::text IS NULL OR ...`,
а не склейкой строк.

Единственное место, где рядом с запросом собирается строка, — `list_partners` в `app/repository.py`: шаблон
поиска `%текст%` (после экранирования `%`, `_` и `\` функцией `escape_like`) собирается f-строкой и передаётся
запросу как **значение** параметра `pattern`; в текст SQL оно не попадает.

Проверка воспроизводима и встроена в тесты:

- `uv run python scripts/audit_sql.py` разбирает исходники (модуль `ast`), находит каждый вызов
  `execute()` / `executemany()` / `copy()` и помечает небезопасным любой, чей текст не является
  константой; код возврата 1 при находке.
- `tests/test_security.py::test_every_sql_call_in_the_code_base_uses_a_constant_text` запускает этот
  аудит в составе `pytest`: если кто-то добавит запрос через f-строку, тесты станут красными.
- `tests/test_security.py::test_audit_flags_string_building` проверяет сам аудит на заведомо плохом
  коде (f-строка, `+`, `.format()` — все три признаются небезопасными).

## Все запросы кода с параметрами

<!-- calls:start -->
| № | Файл:строка | Вызов | Константа с SQL | Параметры | Результат |
|---|---|---|---|---|---|
| 1 | `app/etl.py:702` | `copy()` | `COPY_SQL` | `—` | текст — константа, значений нет |
| 2 | `app/etl.py:754` | `execute()` | `TRUNCATE_SQL` | `—` | текст — константа, значений нет |
| 3 | `app/etl.py:755` | `execute()` | `SELECT_PARTNER_TYPES_SQL` | `—` | текст — константа, значений нет |
| 4 | `app/etl.py:757` | `execute()` | `SELECT_MAX_PARTNER_ID_SQL` | `—` | текст — константа, значений нет |
| 5 | `app/etl.py:758` | `execute()` | `SELECT_MAX_PRODUCT_ID_SQL` | `—` | текст — константа, значений нет |
| 6 | `app/etl.py:759` | `execute()` | `SELECT_MAX_SALE_ID_SQL` | `—` | текст — константа, значений нет |
| 7 | `app/etl.py:781` | `execute()` | `RESET_SEQUENCE_SQL` | `—` | текст — константа, значений нет |
| 8 | `app/etl.py:784` | `execute()` | `COUNT_SQL` | `—` | текст — константа, значений нет |
| 9 | `app/materials.py:62` | `execute()` | `SELECT_COEFFICIENT_SQL` | `(product_type_id,)` | текст — константа, значения передаются параметрами |
| 10 | `app/materials.py:65` | `execute()` | `SELECT_DEFECT_PERCENT_SQL` | `(material_type_id,)` | текст — константа, значения передаются параметрами |
| 11 | `app/repository.py:148` | `execute()` | `LIST_PARTNERS_SQL` | `{'pattern': pattern}` | текст — константа, значения передаются параметрами |
| 12 | `app/repository.py:155` | `execute()` | `SELECT_PARTNER_SQL` | `(partner_id,)` | текст — константа, значения передаются параметрами |
| 13 | `app/repository.py:161` | `execute()` | `TOTAL_QUANTITY_SQL` | `(partner_id,)` | текст — константа, значения передаются параметрами |
| 14 | `app/repository.py:207` | `execute()` | `INSERT_PARTNER_SQL` | `partner_values(data)` | текст — константа, значения передаются параметрами |
| 15 | `app/repository.py:218` | `execute()` | `UPDATE_PARTNER_SQL` | `(*partner_values(data), partner_id)` | текст — константа, значения передаются параметрами |
| 16 | `app/repository.py:235` | `execute()` | `DELETE_PARTNER_SQL` | `(partner_id,)` | текст — константа, значения передаются параметрами |
| 17 | `app/repository.py:251` | `execute()` | `LIST_PARTNER_TYPES_SQL` | `—` | текст — константа, значений нет |
| 18 | `app/repository.py:263` | `execute()` | `PARTNER_HISTORY_SQL` | `parameters` | текст — константа, значения передаются параметрами |
| 19 | `app/repository.py:268` | `execute()` | `LIST_PRODUCT_TYPES_SQL` | `—` | текст — константа, значений нет |
| 20 | `app/repository.py:273` | `execute()` | `LIST_MATERIAL_TYPES_SQL` | `—` | текст — константа, значений нет |
<!-- calls:end -->

## Что вводит пользователь и как оно доходит до базы

| Поле ввода | Где | Что происходит с текстом |
|---|---|---|
| Поиск по списку | главное окно | текст очищается от лишних пробелов, служебные символы `%`, `_`, `\` экранируются (`escape_like`), результат передаётся параметром `pattern` в `LIST_PARTNERS_SQL` |
| Наименование, адрес, ФИО директора | карточка партнёра | проверка длины, затем параметр `INSERT_PARTNER_SQL` / `UPDATE_PARTNER_SQL`; хранится как обычный текст |
| ИНН, email, телефон, рейтинг | карточка партнёра | строгие форматы (цифры, `имя@домен.зона`, допустимые символы, целое число); текст со вставкой SQL не проходит проверку и до базы не доходит; на второй линии защиты стоят `CHECK`-ограничения таблицы |
| Тип партнёра | карточка партнёра | выбор из списка; в базу уходит целый идентификатор, проверенный по справочнику |
| Количество, параметр 1, параметр 2 | калькулятор материалов | разбор в число; нечисловой текст даёт ответ `-1` и сообщение, SQL не выполняется |
| Типы продукции и материала | калькулятор материалов | выбор из списка, идентификаторы передаются параметрами `SELECT_COEFFICIENT_SQL`, `SELECT_DEFECT_PERCENT_SQL` |
| Период истории | окно истории продаж | элементы выбора даты, в запрос уходят объекты `date` параметрами |
| Файлы импорта | `python -m app.etl` | строки очищаются и загружаются потоком `COPY ... FROM STDIN`: данные идут отдельно от текста команды |
| Строка подключения | переменная `PARTNERS_DSN` | настройка администратора, а не пользовательский ввод; в SQL не попадает |

## Тесты на инъекции

`tests/test_security.py` подаёт десять строк-ловушек (`' OR '1'='1`, `'; DROP TABLE partners; --`,
`' UNION SELECT inn, email FROM partners --`, `Robert'); DROP TABLE partners;--`, `%' OR 1=1 --`,
`\'; SELECT pg_sleep(5); --` и другие) в каждое место, доступное пользователю, и проверяет:

- в текстовые поля (наименование, адрес, директор) ловушка записывается и читается обратно
  дословно, число строк в таблицах не меняется, таблицы на месте;
- в поле поиска ловушка ищется как текст: ничего не находится, пока не сохранён партнёр с таким же
  названием, после чего находится ровно он один;
- в поля с форматом (ИНН, email, телефон, рейтинг) ловушка отклоняется проверкой с сообщением
  об ошибке, в базу не попадает; в уровне репозитория (в обход проверки) её не принимают
  `CHECK`-ограничения, а в текстовый столбец она записывается как текст;
- в поля калькулятора ловушка даёт ошибку ввода, а переданная в функцию расчёта вместо идентификатора
  или числа возвращает `-1`;
- строки-ловушки из файла импорта загружаются как обычный текст.

## Тексты запросов

<!-- texts:start -->
#### `COPY_SQL`

```sql
-- partners
COPY partners (partner_id, partner_type_id, name, inn, director_name, phone, email, address, rating) FROM STDIN

-- products
COPY products (product_id, product_type_id, name, price) FROM STDIN

-- sales_history
COPY sales_history (sale_id, partner_id, product_id, quantity, sale_date, amount) FROM STDIN
```

#### `TRUNCATE_SQL`

```sql
TRUNCATE sales_history, products, partners RESTART IDENTITY
```

#### `SELECT_PARTNER_TYPES_SQL`

```sql
SELECT partner_type_id, name FROM partner_types
```

#### `SELECT_MAX_PARTNER_ID_SQL`

```sql
SELECT COALESCE(MAX(partner_id), 0) AS max_id FROM partners
```

#### `SELECT_MAX_PRODUCT_ID_SQL`

```sql
SELECT COALESCE(MAX(product_id), 0) AS max_id FROM products
```

#### `SELECT_MAX_SALE_ID_SQL`

```sql
SELECT COALESCE(MAX(sale_id), 0) AS max_id FROM sales_history
```

#### `RESET_SEQUENCE_SQL`

```sql
SELECT setval(pg_get_serial_sequence('partners', 'partner_id'), (SELECT COALESCE(MAX(partner_id), 0) + 1 FROM partners), false)

SELECT setval(pg_get_serial_sequence('products', 'product_id'), (SELECT COALESCE(MAX(product_id), 0) + 1 FROM products), false)

SELECT setval(pg_get_serial_sequence('sales_history', 'sale_id'), (SELECT COALESCE(MAX(sale_id), 0) + 1 FROM sales_history), false)
```

#### `COUNT_SQL`

```sql
-- partners
SELECT COUNT(*) AS row_count FROM partners

-- products
SELECT COUNT(*) AS row_count FROM products

-- sales_history
SELECT COUNT(*) AS row_count FROM sales_history
```

#### `SELECT_COEFFICIENT_SQL`

```sql
SELECT coefficient FROM product_types WHERE product_type_id = %s
```

#### `SELECT_DEFECT_PERCENT_SQL`

```sql
SELECT defect_percent FROM material_types WHERE material_type_id = %s
```

#### `LIST_PARTNERS_SQL`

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

#### `SELECT_PARTNER_SQL`

```sql
SELECT p.partner_id,
       p.partner_type_id,
       pt.name AS partner_type,
       p.name,
       p.inn,
       p.director_name,
       p.phone,
       p.email,
       p.address,
       p.rating
FROM partners AS p
JOIN partner_types AS pt ON pt.partner_type_id = p.partner_type_id
WHERE p.partner_id = %s
```

#### `TOTAL_QUANTITY_SQL`

```sql
SELECT SUM(s.quantity) AS total_quantity
FROM partners AS p
LEFT JOIN sales_history AS s ON s.partner_id = p.partner_id
WHERE p.partner_id = %s
GROUP BY p.partner_id
```

#### `INSERT_PARTNER_SQL`

```sql
INSERT INTO partners
    (partner_type_id, name, inn, director_name, phone, email, address, rating)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
RETURNING partner_id
```

#### `UPDATE_PARTNER_SQL`

```sql
UPDATE partners
SET partner_type_id = %s,
    name = %s,
    inn = %s,
    director_name = %s,
    phone = %s,
    email = %s,
    address = %s,
    rating = %s
WHERE partner_id = %s
```

#### `DELETE_PARTNER_SQL`

```sql
DELETE FROM partners WHERE partner_id = %s
```

#### `LIST_PARTNER_TYPES_SQL`

```sql
SELECT partner_type_id, name FROM partner_types ORDER BY partner_type_id
```

#### `PARTNER_HISTORY_SQL`

```sql
SELECT s.sale_id,
       pr.name AS product_name,
       s.quantity,
       s.sale_date,
       pr.price,
       s.amount AS sale_sum
FROM sales_history AS s
JOIN products AS pr ON pr.product_id = s.product_id
WHERE s.partner_id = %(partner_id)s
  AND (%(date_from)s::date IS NULL OR s.sale_date >= %(date_from)s::date)
  AND (%(date_to)s::date IS NULL OR s.sale_date <= %(date_to)s::date)
ORDER BY s.sale_date DESC, pr.name, s.sale_id
```

#### `LIST_PRODUCT_TYPES_SQL`

```sql
SELECT product_type_id, name, coefficient FROM product_types ORDER BY product_type_id
```

#### `LIST_MATERIAL_TYPES_SQL`

```sql
SELECT material_type_id, name, defect_percent FROM material_types ORDER BY material_type_id
```
<!-- texts:end -->
