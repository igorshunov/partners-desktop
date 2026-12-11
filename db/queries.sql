-- queries.sql — три запроса, которые будет выполнять приложение (проверка бизнес-требований).
-- Скрипт запускается целиком:  psql -d partners -f db/queries.sql
-- В приложении те же запросы выполняются с параметрами %s (app/repository.py); здесь на месте
-- параметров стоят примеры значений, которые можно заменить на свои.

-- 1. Список партнёров по названию и общее количество их доставок (LEFT JOIN + COUNT).
--    Партнёры без доставок остаются в списке с нулём.
SELECT p.partner_id,
       pt.name AS partner_type,
       p.name,
       COUNT(s.sale_id) AS deliveries_count
FROM partners AS p
JOIN partner_types AS pt ON pt.partner_type_id = p.partner_type_id
LEFT JOIN sales_history AS s ON s.partner_id = p.partner_id
GROUP BY p.partner_id, pt.name, p.name
ORDER BY p.name, p.partner_id;

-- 2. Транзакция: новый партнёр и запись о его первой тестовой доставке — всё или ничего.
--    ON CONFLICT делает запрос повторяемым: повторный запуск обновляет партнёра по ИНН
--    (добавление/обновление), а первая доставка записывается только один раз.
BEGIN;

INSERT INTO partners (partner_type_id, name, inn, director_name, phone, email, address, rating)
VALUES ((SELECT partner_type_id FROM partner_types WHERE name = 'ООО'),
        'Тестовый партнёр', '7700000099', 'Тестов Т. Т.', '+7 495 000 00 99',
        'test.partner@example.com', 'г. Москва, ул. Проверочная, д. 1', 5)
ON CONFLICT (inn) DO UPDATE
SET name = EXCLUDED.name,
    director_name = EXCLUDED.director_name,
    phone = EXCLUDED.phone,
    email = EXCLUDED.email,
    address = EXCLUDED.address,
    rating = EXCLUDED.rating
RETURNING partner_id, name, inn;

INSERT INTO sales_history (partner_id, product_id, quantity, sale_date, amount)
SELECT p.partner_id, first_product.product_id, 10, CURRENT_DATE, 10 * first_product.price
FROM partners AS p
CROSS JOIN (SELECT product_id, price FROM products ORDER BY product_id LIMIT 1) AS first_product
WHERE p.inn = '7700000099'
  AND NOT EXISTS (SELECT 1 FROM sales_history AS s WHERE s.partner_id = p.partner_id)
RETURNING sale_id, partner_id, product_id, quantity, sale_date, amount;

COMMIT;

-- 3. История реализации партнёра за период: продукция, даты, объёмы в штуках и суммы.
--    Образец: партнёр № 1 (ООО Вектор), период с 01.10.2023 по 31.12.2023.
--    delivery_sum — сумма одной поставки (столбец amount), period_total_sum — итог за период.
SELECT pr.name AS product_name,
       s.sale_date,
       s.quantity AS quantity_pcs,
       pr.price,
       s.amount AS delivery_sum,
       SUM(s.amount) OVER () AS period_total_sum
FROM sales_history AS s
JOIN products AS pr ON pr.product_id = s.product_id
WHERE s.partner_id = 1
  AND s.sale_date BETWEEN DATE '2023-10-01' AND DATE '2023-12-31'
ORDER BY s.sale_date, pr.name;
