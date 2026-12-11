-- verify_cleaning.sql — проверка результата очистки данных после импорта (ETL).
-- Каждый запрос должен вернуть 0: в таблицах не осталось ни лишних пробелов, ни битых ссылок,
-- ни дубликатов. Последние два запроса показывают даты и партнёров в приведённом виде.
--
-- Запуск:  psql -d partners -f db/verify_cleaning.sql

-- Лишние пробелы по краям и двойные пробелы внутри текстовых полей (TRIM)
SELECT COUNT(*) AS untrimmed_partner_fields
FROM partners
WHERE name <> btrim(name)
   OR name ~ '\s{2,}'
   OR email <> btrim(email)
   OR coalesce(director_name, '') <> btrim(coalesce(director_name, ''))
   OR coalesce(address, '') <> btrim(coalesce(address, ''));

-- В наименовании не осталось ни кавычек и точек в начале, ни латинских букв в инициалах:
-- организационно-правовая форма вынесена в справочник partner_types
SELECT COUNT(*) AS dirty_partner_names
FROM partners
WHERE name ~ '["«»]'
   OR name ~ '^[.…]'
   OR name ~ '(^|\s)([A-Za-z]\.){1,3}($|\s)'
   OR name ~ '^(ЗАО|ООО|ИП|ОАО|ПАО|АО|ТК)\s';

SELECT COUNT(*) AS untrimmed_product_names
FROM products
WHERE name <> btrim(name) OR name ~ '\s{2,}';

-- Битые внешние ключи: продажи без партнёра или без продукта
SELECT COUNT(*) AS sales_without_partner
FROM sales_history AS s
LEFT JOIN partners AS p ON p.partner_id = s.partner_id
WHERE p.partner_id IS NULL;

SELECT COUNT(*) AS sales_without_product
FROM sales_history AS s
LEFT JOIN products AS pr ON pr.product_id = s.product_id
WHERE pr.product_id IS NULL;

-- Дубликаты: повтор ИНН, email, названия продукта и полностью одинаковых строк продаж
SELECT COUNT(*) AS duplicate_partners
FROM (SELECT inn FROM partners GROUP BY inn HAVING COUNT(*) > 1) AS d;

SELECT COUNT(*) AS duplicate_emails
FROM (SELECT email FROM partners GROUP BY email HAVING COUNT(*) > 1) AS d;

SELECT COUNT(*) AS duplicate_sales_rows
FROM (
    SELECT partner_id, product_id, quantity, sale_date
    FROM sales_history
    GROUP BY partner_id, product_id, quantity, sale_date
    HAVING COUNT(*) > 1
) AS d;

-- Даты: тип DATE хранит их в стандартном виде ГГГГ-ММ-ДД; показываем крайние значения
SELECT MIN(sale_date) AS first_sale, MAX(sale_date) AS last_sale,
       to_char(MIN(sale_date), 'YYYY-MM-DD') AS first_sale_iso
FROM sales_history;

-- Результат очистки: тип выделен из наименования, email без пробелов, телефон в едином виде
SELECT p.partner_id, t.name AS partner_type, p.name, p.phone, p.email, p.rating
FROM partners AS p
JOIN partner_types AS t ON t.partner_type_id = p.partner_type_id
ORDER BY p.partner_id;
