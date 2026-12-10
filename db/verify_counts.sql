-- verify_counts.sql — проверка импорта: по одному запросу SELECT COUNT(*) на каждую таблицу.
-- Числа сравниваются с отчётом импорта (python -m app.etl): «загружено» должно совпасть с COUNT(*).
--
-- Запуск:  psql -d partners -f db/verify_counts.sql

SELECT COUNT(*) AS partner_types_rows FROM partner_types;
SELECT COUNT(*) AS product_types_rows FROM product_types;
SELECT COUNT(*) AS material_types_rows FROM material_types;
SELECT COUNT(*) AS partners_rows FROM partners;
SELECT COUNT(*) AS products_rows FROM products;
SELECT COUNT(*) AS sales_history_rows FROM sales_history;
