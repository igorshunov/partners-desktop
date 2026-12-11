"""Стресс-проверки: большой объём данных и частые повторы операций интерфейса."""

import time

import psycopg
import pytest

from app import repository
from app.discount import calculate_partner_discount
from app.materials import calculate_material_consumption
from app.ui.main_window import MainWindow

PARTNERS = 3000
SALES = 150_000
PRINT_PREFIX = "СТРЕСС"

FILL_PARTNERS_SQL = """
INSERT INTO partners (partner_type_id, name, inn, email, rating)
SELECT 1 + (n %% 6), 'Партнёр ' || lpad(n::text, 5, '0'),
       lpad(n::text, 10, '0'), 'p' || n || '@example.com', n %% 11
FROM generate_series(1, %s) AS n
"""
FILL_PRODUCTS_SQL = """
INSERT INTO products (name, price) SELECT 'Товар ' || n, 100 + n FROM generate_series(1, 50) AS n
"""
FILL_SALES_SQL = """
INSERT INTO sales_history (partner_id, product_id, quantity, sale_date, amount)
SELECT 1 + (n %% (%s - 100)), 1 + (n %% 50), 1 + (n %% 997),
       DATE '2024-01-01' + (n %% 900), (1 + (n %% 997)) * 100.00
FROM generate_series(1, %s) AS n
"""

pytestmark = pytest.mark.stress


@pytest.fixture
def big_db(app_db):
    with psycopg.connect(app_db, autocommit=True) as connection:
        connection.execute(FILL_PARTNERS_SQL, (PARTNERS,))
        connection.execute(FILL_PRODUCTS_SQL)
        connection.execute(FILL_SALES_SQL, (PARTNERS, SALES))
    return app_db


def test_list_of_thousands_of_partners_is_built_quickly(big_db, qapp, messages, capsys):
    started = time.perf_counter()
    partners = repository.list_partners()
    query_seconds = time.perf_counter() - started
    assert len(partners) == PARTNERS
    assert all(0 <= partner["discount_percent"] <= 15 for partner in partners)
    silent = [partner for partner in partners if partner["total_quantity"] == 0]
    assert len(silent) == 100
    assert all(partner["discount_percent"] == 0 for partner in silent)
    started = time.perf_counter()
    window = MainWindow()
    window_seconds = time.perf_counter() - started
    assert window.partner_list.count() == PARTNERS
    window.close()
    with capsys.disabled():
        print(
            f"\n{PRINT_PREFIX}: партнёров {PARTNERS}, продаж {SALES}; "
            f"запрос списка {query_seconds:.2f} с, окно со списком {window_seconds:.2f} с"
        )
    assert query_seconds < 10
    assert window_seconds < 15


def test_history_of_a_busy_partner_and_search_on_a_big_table(big_db):
    started = time.perf_counter()
    history = repository.list_partner_history(1)
    found = repository.list_partners("Партнёр 00042")
    elapsed = time.perf_counter() - started
    assert len(history) >= 40
    assert [partner["name"] for partner in found] == ["Партнёр 00042"]
    assert elapsed < 10


def test_thousands_of_discount_and_material_calls_do_not_crash(reference_ids):
    totals = [None, 0, 9999, 10000, 49999, 50000, 299999, 300000, 10**7]
    expected = [0, 0, 0, 5, 5, 10, 10, 15, 15]
    for _ in range(2000):
        assert [calculate_partner_discount(total) for total in totals] == expected
    product, material = reference_ids["product_1_5"], reference_ids["material_2"]
    for index in range(1, 301):
        assert calculate_material_consumption(product, material, index, 2.0, 3.0) >= 1
        assert calculate_material_consumption(product, material, -index, 2.0, 3.0) == -1


def test_opening_and_closing_cards_many_times_keeps_the_window_alive(real_db, qapp, messages):
    window = MainWindow()
    for _ in range(60):
        window.add_button.click()
        card = window.edit_window
        card.back_button.click()
        window.partner_list.setCurrentRow(2)
        window.edit_button.click()
        window.edit_window.back_button.click()
        window.history_button.click()
        window.history_window.back_button.click()
    assert messages.messages == []
    assert window.partner_list.count() == 5
    window.close()
