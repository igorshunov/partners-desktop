"""Слой запросов: список с скидкой, карточка, CRUD, история, ограничения целостности."""

from datetime import date
from decimal import Decimal

import pytest

from app import repository
from app.db import (
    DatabaseUnavailableError,
    DataIntegrityError,
    DuplicatePartnerError,
    PartnerHasSalesError,
    PartnerNotFoundError,
    connect,
)
from app.models import PartnerData
from tests.conftest import BOUNDARY_TOTALS


def make_data(**overrides):
    values = {
        "partner_type_id": 2,
        "name": "Новая компания",
        "inn": "7700000001",
        "email": "new@example.com",
        "rating": 3,
        "director_name": "Директор Д. Д.",
        "phone": "+7 495 000 00 01",
        "address": "г. Москва",
    }
    values.update(overrides)
    return PartnerData(**values)


# --- Список и скидка ------------------------------------------------------------------------


def test_list_is_sorted_by_name_and_carries_discounts(real_db):
    partners = repository.list_partners()
    names = [partner["name"] for partner in partners]
    assert names == ["Альфа", "Вектор", "Петров А.В.", "Сидоров И.И.", "Технолоджис"]
    assert names == sorted(names, key=str.casefold)
    assert {partner["discount_percent"] for partner in partners} == {0}
    totals = {partner["name"]: partner["total_quantity"] for partner in partners}
    assert totals == {
        "Альфа": 10,
        "Вектор": 2,
        "Петров А.В.": 1,
        "Сидоров И.И.": 1,
        "Технолоджис": 3,
    }


def test_list_carries_every_discount_step(boundary_db):
    by_id = {partner["partner_id"]: partner for partner in repository.list_partners()}
    assert {pid: p["discount_percent"] for pid, p in by_id.items()} == {
        pid: discount for pid, (_total, discount) in BOUNDARY_TOTALS.items()
    }


def test_partner_without_sales_shows_zero_and_does_not_crash(boundary_db):
    partner = repository.get_partner_with_discount(7)
    assert partner["total_quantity"] == 0
    assert partner["discount_percent"] == 0
    listed = next(row for row in repository.list_partners() if row["partner_id"] == 7)
    assert listed["total_quantity"] == 0
    assert listed["discount_percent"] == 0


@pytest.mark.parametrize(
    ("partner_id", "total", "discount"),
    [(pid, total, discount) for pid, (total, discount) in BOUNDARY_TOTALS.items() if total],
)
def test_boundary_partners(boundary_db, partner_id, total, discount):
    partner = repository.get_partner_with_discount(partner_id)
    assert partner["total_quantity"] == total
    assert partner["discount_percent"] == discount
    assert repository.get_partner_total_quantity(partner_id) == total


def test_partner_with_discount_contains_the_partner_data(real_db):
    partner = repository.get_partner_with_discount(1)
    assert partner["name"] == "Вектор"
    assert partner["partner_type"] == "ООО"
    assert partner["email"] == "vector@mail.ru"
    assert partner["inn"] == "7701234567"
    assert partner["total_quantity"] == 2
    assert partner["discount_percent"] == 0


def test_unknown_partner_gives_none(real_db):
    assert repository.get_partner(999) is None
    assert repository.get_partner_total_quantity(999) is None
    assert repository.get_partner_with_discount(999) is None


# --- Поиск ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("query", "expected_ids"),
    [
        ("вектор", {1}),
        ("ВЕКТОР", {1}),
        ("7704567890", {4}),
        ("gmail", {4}),
        ("Сидоров", {5}),
        ("   ", set(range(1, 6))),
        ("", set(range(1, 6))),
        (None, set(range(1, 6))),
        ("нет такого партнёра", set()),
    ],
)
def test_search_finds_partners_by_text(real_db, query, expected_ids):
    found = {partner["partner_id"] for partner in repository.list_partners(query)}
    assert found == expected_ids


@pytest.mark.parametrize(("query", "expected_ids"), [("+7 812", {3}), ("999 111", {1})])
def test_search_by_phone(import_db, query, expected_ids):
    found = {partner["partner_id"] for partner in repository.list_partners(query)}
    assert found == expected_ids


@pytest.mark.parametrize("wildcard", ["%", "_", "\\", "%%", "_%_", "100%"])
def test_like_wildcards_in_search_are_plain_text(real_db, wildcard):
    assert repository.list_partners(wildcard) == []


def test_escape_like_escapes_the_three_special_characters():
    assert repository.escape_like(r"a%b_c\d") == r"a\%b\_c\\d"


# --- CRUD -----------------------------------------------------------------------------------


def test_create_update_delete_cycle(real_db):
    partner_id = repository.create_partner(make_data())
    assert partner_id == 6
    saved = repository.get_partner(partner_id)
    assert saved["name"] == "Новая компания"
    assert saved["partner_type"] == "ООО"

    repository.update_partner(partner_id, make_data(name="Переименована", rating=9, phone=None))
    changed = repository.get_partner(partner_id)
    assert (changed["name"], changed["rating"], changed["phone"]) == ("Переименована", 9, None)
    assert changed["inn"] == "7700000001"

    repository.delete_partner(partner_id)
    assert repository.get_partner(partner_id) is None


def test_optional_fields_may_be_empty(real_db):
    partner_id = repository.create_partner(
        make_data(
            director_name=None, phone=None, address=None, inn="7700000002", email="n2@example.com"
        )
    )
    saved = repository.get_partner(partner_id)
    assert saved["director_name"] is None
    assert saved["address"] is None


def test_duplicate_inn_and_email_are_reported_by_field(real_db):
    with pytest.raises(DuplicatePartnerError) as by_inn:
        repository.create_partner(make_data(inn="7701234567"))
    assert by_inn.value.field == "inn"
    assert "ИНН" in str(by_inn.value)
    with pytest.raises(DuplicatePartnerError) as by_email:
        repository.create_partner(make_data(email="vector@mail.ru"))
    assert by_email.value.field == "email"
    with pytest.raises(DuplicatePartnerError):
        repository.update_partner(2, make_data(inn="7701234567", email="petrov@yandex.ru"))
    assert len(repository.list_partners()) == 5


def test_update_of_a_vanished_partner_is_reported(real_db):
    with pytest.raises(PartnerNotFoundError, match="Партнёр не найден"):
        repository.update_partner(999, make_data())


def test_database_constraints_are_reported_as_integrity_errors(real_db):
    with pytest.raises(DataIntegrityError, match="нарушено ограничение"):
        repository.create_partner(make_data(partner_type_id=999))
    with pytest.raises(DataIntegrityError):
        repository.create_partner(make_data(inn="bad"))
    with pytest.raises(DataIntegrityError):
        repository.update_partner(1, make_data(partner_type_id=999, inn="7701234567"))


def test_partner_with_sales_cannot_be_deleted(real_db):
    with pytest.raises(PartnerHasSalesError, match="история продаж"):
        repository.delete_partner(1)
    assert repository.get_partner(1) is not None


def test_partner_without_sales_can_be_deleted_and_missing_one_is_reported(boundary_db):
    repository.delete_partner(7)
    assert repository.get_partner(7) is None
    with pytest.raises(PartnerNotFoundError):
        repository.delete_partner(7)


def test_removed_rows_do_not_break_referential_integrity(real_db):
    with connect(real_db) as connection:
        orphans = connection.execute(
            "SELECT COUNT(*) AS n FROM sales_history s "
            "LEFT JOIN products p USING (product_id) WHERE p.product_id IS NULL"
        ).fetchone()
    assert orphans["n"] == 0


# --- История и справочники ------------------------------------------------------------------


def test_history_has_product_quantity_date_and_sum(real_db):
    history = repository.list_partner_history(4)
    assert len(history) == 1
    row = history[0]
    assert row["product_name"] == 'Монитор 27"'
    assert row["quantity"] == 10
    assert row["sale_date"] == date(2023, 10, 28)
    assert row["price"] == Decimal("18200.00")
    assert row["sale_sum"] == Decimal("182000.00") == row["quantity"] * row["price"]


def test_history_is_sorted_from_new_to_old_and_sum_comes_from_the_file(boundary_db):
    history = repository.list_partner_history(2)
    assert [row["sale_date"] for row in history] == [date(2023, 11, 1), date(2023, 10, 26)]
    assert history[1]["sale_sum"] == Decimal("45000.50")
    assert sum(row["quantity"] for row in history) == 10000


def test_history_period_limits_are_inclusive_and_optional(boundary_db):
    everything = repository.list_partner_history(1)
    middle = sorted(row["sale_date"] for row in everything)[len(everything) // 2]
    from_middle = repository.list_partner_history(1, date_from=middle)
    until_middle = repository.list_partner_history(1, date_to=middle)
    exact_day = repository.list_partner_history(1, date_from=middle, date_to=middle)
    assert all(row["sale_date"] >= middle for row in from_middle)
    assert all(row["sale_date"] <= middle for row in until_middle)
    assert exact_day
    assert all(row["sale_date"] == middle for row in exact_day)
    assert len(from_middle) + len(until_middle) == len(everything) + len(exact_day)
    assert repository.list_partner_history(1, date(1999, 1, 1), date(1999, 12, 31)) == []


def test_history_of_unknown_or_silent_partner_is_empty(boundary_db):
    assert repository.list_partner_history(999) == []
    assert repository.list_partner_history(7) == []


def test_reference_lists(real_db):
    assert [row["name"] for row in repository.list_partner_types()] == [
        "ЗАО",
        "ООО",
        "ИП",
        "ОАО",
        "ПАО",
        "АО",
        "ТК",
    ]
    assert repository.list_product_types()[0]["name"] == "Тип продукции 1"
    assert repository.list_material_types()[0]["defect_percent"] is not None


# --- Недоступная СУБД -----------------------------------------------------------------------


def test_unavailable_database_raises_a_readable_error(monkeypatch, isolated_log):
    monkeypatch.setenv("PARTNERS_DSN", "postgresql://partners@127.0.0.1:1/partners")
    with pytest.raises(DatabaseUnavailableError, match="Проверьте, что сервер PostgreSQL запущен"):
        repository.list_partners()
    assert "Не удалось подключиться к базе данных" in isolated_log.read_text(encoding="utf-8")
