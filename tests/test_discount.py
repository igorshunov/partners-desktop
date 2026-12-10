"""Скидка партнёра: граничные значения из задания и крайние случаи."""

import pytest

from app.discount import DISCOUNT_STEPS, calculate_partner_discount


@pytest.mark.parametrize(
    ("total_quantity", "expected"),
    [(9999, 0), (10000, 5), (49999, 5), (50000, 10), (300000, 15)],
)
def test_boundary_values_from_the_task(total_quantity, expected):
    assert calculate_partner_discount(total_quantity) == expected


@pytest.mark.parametrize(
    ("total_quantity", "expected"),
    [
        (0, 0),
        (1, 0),
        (9998, 0),
        (10001, 5),
        (25000, 5),
        (50001, 10),
        (299999, 10),
        (300001, 15),
        (10**9, 15),
    ],
)
def test_values_around_and_between_the_boundaries(total_quantity, expected):
    assert calculate_partner_discount(total_quantity) == expected


def test_partner_without_sales_gets_zero_percent():
    assert calculate_partner_discount(None) == 0


def test_negative_total_is_treated_as_no_discount():
    assert calculate_partner_discount(-5) == 0


def test_result_is_an_integer_percent():
    assert all(isinstance(calculate_partner_discount(n), int) for n in (0, 10000, 50000, 300000))


def test_steps_are_ordered_from_largest_threshold():
    thresholds = [threshold for threshold, _ in DISCOUNT_STEPS]
    assert thresholds == sorted(thresholds, reverse=True)
