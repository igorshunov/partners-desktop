"""Слой запросов: список с скидкой, карточка, CRUD, история, ограничения целостности."""

from datetime import date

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


def make_data(**overrides):
    values = {
        "partner_type_id": 2,
        "name": "Новая компания",
        "inn": "7700000001",
        "email": "new@example.com",
        "rating": 3,
        "director_name": "Директор Д. Д.",
        "phone": "+7 (495) 000-00-01",
        "address": "г. Москва",
    }
    values.update(overrides)
    return PartnerData(**values)


# --- Список и скидка ------------------------------------------------------------------------


def test_list_is_sorted_by_name_and_carries_discounts(demo_db):
    partners = repository.list_partners()
    names = [partner["name"] for partner in partners]
    assert len(partners) == 12
    assert names == sorted(names, key=str.casefold)
    by_id = {partner["partner_id"]: partner for partner in partners}
    expected = {1: 15, 2: 10, 3: 0, 4: 5, 5: 10, 6: 0, 7: 5, 8: 10, 9: 15, 10: 0, 11: 5, 12: 10}
    assert {pid: partner["discount_percent"] for pid, partner in by_id.items()} == expected


def test_partner_without_sales_shows_zero_and_does_not_crash(demo_db):
    partner = repository.get_partner_with_discount(3)
    assert partner["total_quantity"] == 0
    assert partner["discount_percent"] == 0
    listed = next(row for row in repository.list_partners() if row["partner_id"] == 3)
    assert listed["total_quantity"] == 0
    assert listed["discount_percent"] == 0


@pytest.mark.parametrize(
    ("partner_id", "total", "discount"),
    [(6, 9999, 0), (7, 10000, 5), (4, 49999, 5), (5, 50000, 10), (8, 299999, 10), (9, 300000, 15)],
)
def test_boundary_partners_from_the_demo_data(demo_db, partner_id, total, discount):
    partner = repository.get_partner_with_discount(partner_id)
    assert partner["total_quantity"] == total
    assert partner["discount_percent"] == discount
    assert repository.get_partner_total_quantity(partner_id) == total


def test_partner_with_discount_contains_the_partner_data(demo_db):
    partner = repository.get_partner_with_discount(1)
    assert partner["name"] == "Вектор"
    assert partner["partner_type"] == "ООО"
    assert partner["email"] == "info@vector.example.com"
    assert partner["discount_percent"] == 15


def test_unknown_partner_gives_none(demo_db):
    assert repository.get_partner(999) is None
    assert repository.get_partner_total_quantity(999) is None
    assert repository.get_partner_with_discount(999) is None


# --- Поиск ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("query", "expected_ids"),
    [
        ("вектор", {1}),
        ("ВЕКТОР", {1}),
        ("5405456704", {4}),
        ("ural.example", {5}),
        ("Соколов", {1}),
        ("(495)", {1, 7}),
        ("   ", set(range(1, 13))),
        ("", set(range(1, 13))),
        (None, set(range(1, 13))),
        ("нет такого партнёра", set()),
    ],
)
def test_search_finds_partners_by_text(demo_db, query, expected_ids):
    found = {partner["partner_id"] for partner in repository.list_partners(query)}
    assert found == expected_ids


@pytest.mark.parametrize("wildcard", ["%", "_", "\\", "%%", "_%_", "100%"])
def test_like_wildcards_in_search_are_plain_text(demo_db, wildcard):
    assert repository.list_partners(wildcard) == []


def test_escape_like_escapes_the_three_special_characters():
    assert repository.escape_like(r"a%b_c\d") == r"a\%b\_c\\d"


# --- CRUD -----------------------------------------------------------------------------------


def test_create_update_delete_cycle(demo_db):
    partner_id = repository.create_partner(make_data())
    assert partner_id == 13
    saved = repository.get_partner(partner_id)
    assert saved["name"] == "Новая компания"
    assert saved["partner_type"] == "ИП" or saved["partner_type_id"] == 2

    repository.update_partner(partner_id, make_data(name="Переименована", rating=9, phone=None))
    changed = repository.get_partner(partner_id)
    assert (changed["name"], changed["rating"], changed["phone"]) == ("Переименована", 9, None)
    assert changed["inn"] == "7700000001"

    repository.delete_partner(partner_id)
    assert repository.get_partner(partner_id) is None


def test_optional_fields_may_be_empty(demo_db):
    partner_id = repository.create_partner(
        make_data(
            director_name=None, phone=None, address=None, inn="7700000002", email="n2@example.com"
        )
    )
    saved = repository.get_partner(partner_id)
    assert saved["director_name"] is None
    assert saved["address"] is None


def test_duplicate_inn_and_email_are_reported_by_field(demo_db):
    with pytest.raises(DuplicatePartnerError) as by_inn:
        repository.create_partner(make_data(inn="5001234501"))
    assert by_inn.value.field == "inn"
    assert "ИНН" in str(by_inn.value)
    with pytest.raises(DuplicatePartnerError) as by_email:
        repository.create_partner(make_data(email="info@vector.example.com"))
    assert by_email.value.field == "email"
    with pytest.raises(DuplicatePartnerError):
        repository.update_partner(
            2, make_data(inn="5001234501", email="office@severput.example.com")
        )
    assert len(repository.list_partners()) == 12


def test_update_of_a_vanished_partner_is_reported(demo_db):
    with pytest.raises(PartnerNotFoundError, match="Партнёр не найден"):
        repository.update_partner(999, make_data())


def test_database_constraints_are_reported_as_integrity_errors(demo_db):
    with pytest.raises(DataIntegrityError, match="нарушено ограничение"):
        repository.create_partner(make_data(partner_type_id=999))
    with pytest.raises(DataIntegrityError):
        repository.create_partner(make_data(inn="bad"))
    with pytest.raises(DataIntegrityError):
        repository.update_partner(1, make_data(partner_type_id=999, inn="5001234501"))


def test_partner_with_sales_cannot_be_deleted(demo_db):
    with pytest.raises(PartnerHasSalesError, match="история продаж"):
        repository.delete_partner(1)
    assert repository.get_partner(1) is not None


def test_partner_without_sales_can_be_deleted_and_missing_one_is_reported(demo_db):
    repository.delete_partner(3)
    assert repository.get_partner(3) is None
    with pytest.raises(PartnerNotFoundError):
        repository.delete_partner(3)


def test_removed_rows_do_not_break_referential_integrity(demo_db):
    with connect(demo_db) as connection:
        orphans = connection.execute(
            "SELECT COUNT(*) AS n FROM sales_history s "
            "LEFT JOIN products p USING (product_id) WHERE p.product_id IS NULL"
        ).fetchone()
    assert orphans["n"] == 0


# --- История и справочники ------------------------------------------------------------------


def test_history_has_product_quantity_date_and_sum(demo_db):
    history = repository.list_partner_history(4)
    assert history
    assert sum(row["quantity"] for row in history) == 49999
    for row in history:
        assert row["sale_sum"] == row["quantity"] * row["price"]
        assert isinstance(row["sale_date"], date)
        assert row["product_name"]
    dates = [row["sale_date"] for row in history]
    assert dates == sorted(dates, reverse=True)


def test_history_period_limits_are_inclusive_and_optional(demo_db):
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


def test_history_of_unknown_or_silent_partner_is_empty(demo_db):
    assert repository.list_partner_history(999) == []
    assert repository.list_partner_history(3) == []


def test_reference_lists(demo_db):
    assert [row["name"] for row in repository.list_partner_types()][:3] == ["ЗАО", "ООО", "ИП"]
    assert repository.list_product_types()[0]["name"] == "Ламинат"
    assert repository.list_material_types()[0]["defect_percent"] is not None


# --- Недоступная СУБД -----------------------------------------------------------------------


def test_unavailable_database_raises_a_readable_error(monkeypatch, isolated_log):
    monkeypatch.setenv("PARTNERS_DSN", "postgresql://partners@127.0.0.1:1/partners")
    with pytest.raises(DatabaseUnavailableError, match="Проверьте, что сервер PostgreSQL запущен"):
        repository.list_partners()
    assert "Не удалось подключиться к базе данных" in isolated_log.read_text(encoding="utf-8")
