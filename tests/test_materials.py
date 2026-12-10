"""Расчёт материалов: пять сценариев задания и устойчивость к неверному вводу."""

import math
from decimal import Decimal

import psycopg
import pytest

from app.db import DatabaseUnavailableError
from app.materials import (
    INVALID_RESULT,
    calculate_material_consumption,
    compute_consumption,
    explain_material_error,
)

# --- Пять сценариев задания -----------------------------------------------------------------


def test_1_standard_calculation_with_known_result(reference_ids):
    # 2.0 * 3.0 * 1.5 (коэффициент) * 10 шт. = 90, брака нет -> ровно 90
    result = calculate_material_consumption(
        reference_ids["product_1_5"], reference_ids["material_0"], 10, 2.0, 3.0
    )
    assert result == 90


def test_2_fractional_result_is_rounded_strictly_up(reference_ids):
    # 90 * (1 + 2 / 100) = 91.8 -> 92, а не 91 (округление вверх, не к ближайшему)
    result = calculate_material_consumption(
        reference_ids["product_1_5"], reference_ids["material_2"], 10, 2.0, 3.0
    )
    assert result == 92


def test_2_even_a_tiny_fraction_goes_up(reference_ids):
    # 1.0 * 1.0 * 1.0 * 1 шт. = 1, брак 2 % -> 1.02 -> 2
    result = calculate_material_consumption(
        reference_ids["product_1_0"], reference_ids["material_2"], 1, 1.0, 1.0
    )
    assert result == 2


def test_3_nonexistent_type_ids_return_minus_one(reference_ids):
    assert calculate_material_consumption(9999, reference_ids["material_0"], 10, 2.0, 3.0) == -1
    assert calculate_material_consumption(reference_ids["product_1_5"], 9999, 10, 2.0, 3.0) == -1
    assert calculate_material_consumption(9999, 9999, 10, 2.0, 3.0) == -1


def test_4_negative_parameters_return_minus_one(reference_ids):
    product, material = reference_ids["product_1_5"], reference_ids["material_0"]
    assert calculate_material_consumption(product, material, 10, -2.0, 3.0) == -1
    assert calculate_material_consumption(product, material, 10, 2.0, -3.0) == -1
    assert calculate_material_consumption(product, material, 10, -2.0, -3.0) == -1


def test_5_zero_or_negative_quantity_returns_minus_one(reference_ids):
    product, material = reference_ids["product_1_5"], reference_ids["material_0"]
    assert calculate_material_consumption(product, material, 0, 2.0, 3.0) == -1
    assert calculate_material_consumption(product, material, -7, 2.0, 3.0) == -1


# --- Дополнительные проверки ----------------------------------------------------------------


def test_demo_reference_values_from_the_seed(app_db):
    # Ламинат (1.2) и древесно-волокнистая плита (0.30 %): 2*3*1.2*10*1.003 = 72.216 -> 73
    assert calculate_material_consumption(1, 1, 10, 2.0, 3.0) == 73


def test_float_noise_does_not_add_an_extra_unit(reference_ids):
    # В двоичных числах 1.1 * 1.1 * 100 = 121.00000000000001; точный ответ — 121
    assert 1.1 * 1.1 * 100 > 121
    result = calculate_material_consumption(
        reference_ids["product_1_0"], reference_ids["material_0"], 100, 1.1, 1.1
    )
    assert result == 121


@pytest.mark.parametrize("bad_value", [0, 0.0, float("nan"), float("inf"), "2.5", None, True])
def test_unusable_parameters_return_minus_one(reference_ids, bad_value):
    product, material = reference_ids["product_1_5"], reference_ids["material_0"]
    assert calculate_material_consumption(product, material, 10, bad_value, 3.0) == -1
    assert calculate_material_consumption(product, material, 10, 2.0, bad_value) == -1


@pytest.mark.parametrize("bad_quantity", [2.5, "10", None, True])
def test_non_integer_quantity_returns_minus_one(reference_ids, bad_quantity):
    product, material = reference_ids["product_1_5"], reference_ids["material_0"]
    assert calculate_material_consumption(product, material, bad_quantity, 2.0, 3.0) == -1


@pytest.mark.parametrize("bad_id", ["1", None, 1.0, True])
def test_non_integer_ids_return_minus_one(reference_ids, bad_id):
    assert calculate_material_consumption(bad_id, reference_ids["material_0"], 1, 1.0, 1.0) == -1
    assert calculate_material_consumption(reference_ids["product_1_5"], bad_id, 1, 1.0, 1.0) == -1


def test_integer_parameters_and_huge_values_do_not_crash(reference_ids):
    product, material = reference_ids["product_1_0"], reference_ids["material_0"]
    assert calculate_material_consumption(product, material, 3, 2, 5) == 30
    assert calculate_material_consumption(product, material, 10**9, 10**6, 10**6) == 10**21


def test_explicit_connection_is_used(app_db, reference_ids):
    with psycopg.connect(app_db, row_factory=psycopg.rows.dict_row) as connection:
        result = calculate_material_consumption(
            reference_ids["product_1_5"], reference_ids["material_0"], 10, 2.0, 3.0, connection
        )
    assert result == 90


def test_database_outage_is_not_masked_as_minus_one(monkeypatch):
    monkeypatch.setenv("PARTNERS_DSN", "postgresql://partners@127.0.0.1:1/partners")
    with pytest.raises(DatabaseUnavailableError):
        calculate_material_consumption(1, 1, 10, 2.0, 3.0)


def test_rejected_calculation_is_written_to_the_log(reference_ids, isolated_log):
    calculate_material_consumption(9999, reference_ids["material_0"], 10, 2.0, 3.0)
    assert "Расчёт материалов отклонён" in isolated_log.read_text(encoding="utf-8")
    assert INVALID_RESULT == -1


# --- Объяснение причины -1 ------------------------------------------------------------------


def test_explanations_name_the_reason(reference_ids):
    product, material = reference_ids["product_1_5"], reference_ids["material_0"]
    assert explain_material_error(product, material, 10, 2.0, 3.0) == ""
    assert "Тип продукции" in explain_material_error(9999, material, 10, 2.0, 3.0)
    assert "Тип материала" in explain_material_error(product, 9999, 10, 2.0, 3.0)
    assert "Количество" in explain_material_error(product, material, 0, 2.0, 3.0)
    assert "Параметры" in explain_material_error(product, material, 10, -1.0, 3.0)
    assert "Идентификаторы" in explain_material_error("x", material, 10, 2.0, 3.0)


# --- Чистая формула (без базы) --------------------------------------------------------------


def test_pure_formula_matches_the_task_definition():
    coefficient, defect = Decimal("1.2"), Decimal("0.30")
    expected = math.ceil(2.0 * 3.0 * 1.2 * 10 * (1 + 0.30 / 100))
    assert compute_consumption(coefficient, defect, 10, 2.0, 3.0) == expected == 73


def test_pure_formula_accepts_decimal_parameters():
    assert compute_consumption(Decimal("1"), Decimal("0"), 4, Decimal("0.25"), Decimal("1")) == 1
