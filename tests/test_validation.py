"""Проверка формы партнёра: рейтинг, обязательные поля, форматы."""

import pytest

from app.validation import (
    ValidationError,
    normalise_phone,
    parse_email,
    parse_inn,
    parse_optional_text,
    parse_rating,
    parse_required_text,
    validate_partner_form,
)

VALID_FORM = {
    "name": "  Вектор  ",
    "inn": "5001234501",
    "email": " Info@Vector.Example.com ",
    "rating": "7",
    "director_name": " Соколов  А. И. ",
    "phone": "8 (495) 100-20-01",
    "address": "",
}


@pytest.mark.parametrize(
    ("text", "expected"), [("0", 0), (" 15 ", 15), ("+3", 3), ("2147483647", 2147483647)]
)
def test_rating_accepts_whole_non_negative_numbers(text, expected):
    assert parse_rating(text) == expected


@pytest.mark.parametrize("text", ["", "abc", "5.5", "5,5", "1 000", "7!"])
def test_rating_rejects_non_integers(text):
    with pytest.raises(ValidationError) as error:
        parse_rating(text)
    assert error.value.field == "rating"
    assert "целым числом от 0" in error.value.message


def test_rating_rejects_negative_and_huge_numbers():
    with pytest.raises(ValidationError, match="отрицательным"):
        parse_rating("-1")
    with pytest.raises(ValidationError, match="слишком большой"):
        parse_rating("2147483648")


def test_required_text_must_not_be_empty_or_too_long():
    assert parse_required_text("name", "  Альфа  ") == "Альфа"
    with pytest.raises(ValidationError, match="«Наименование» не заполнено"):
        parse_required_text("name", "   ")
    with pytest.raises(ValidationError, match="слишком длинное: 201 символов при допустимых 200"):
        parse_required_text("name", "а" * 201)


def test_optional_text_becomes_none_when_empty():
    assert parse_optional_text("address", "  ") is None
    assert parse_optional_text("address", " ул. Мира ") == "ул. Мира"
    with pytest.raises(ValidationError, match="«Адрес» слишком длинное"):
        parse_optional_text("address", "а" * 301)


@pytest.mark.parametrize("text", ["5001234501", "164401234503", " 5001-2345 01 "])
def test_inn_accepts_ten_or_twelve_digits(text):
    assert len(parse_inn(text)) in (10, 12)


@pytest.mark.parametrize("text", ["", "123", "50012345011", "77A0123456", "50012345012345"])
def test_inn_rejects_other_values(text):
    with pytest.raises(ValidationError) as error:
        parse_inn(text)
    assert error.value.field == "inn"


def test_email_is_lowercased_and_checked():
    assert parse_email(" Info@Vector.Example.com ") == "info@vector.example.com"
    for bad in ("", "no-at.example.com", "a@b", "a b@c.ru", "a@@b.ru"):
        with pytest.raises(ValidationError) as error:
            parse_email(bad)
        assert error.value.field == "email"
    with pytest.raises(ValidationError, match="слишком длинное"):
        parse_email("a" * 250 + "@b.ru")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", None),
        ("   ", None),
        ("+7 (495) 100-20-01", "+7 495 100 20 01"),
        ("8 (495) 100-20-01", "+7 495 100 20 01"),
        ("+78125554433", "+7 812 555 44 33"),
        ("89001234567", "+7 900 123 45 67"),
        ("495 100 20 01", "+7 495 100 20 01"),
        ("+375 29 123-45-67", "+375 29 123-45-67"),
    ],
)
def test_phone_is_normalised(text, expected):
    assert normalise_phone(text) == expected


@pytest.mark.parametrize("text", ["12-34", "телефон", "+7 (495) 100-20-01 доб. 5", "1" * 16])
def test_phone_rejects_bad_values(text):
    with pytest.raises(ValidationError) as error:
        normalise_phone(text)
    assert error.value.field == "phone"


def test_phone_longer_than_the_column_is_rejected():
    with pytest.raises(ValidationError, match="слишком длинное"):
        normalise_phone("+" + "1" + " " * 0 + "2" * 14 + "-" * 20)


def test_valid_form_is_converted_to_partner_data():
    data = validate_partner_form(VALID_FORM, {1, 2}, 2)
    assert data.partner_type_id == 2
    assert data.name == "Вектор"
    assert data.email == "info@vector.example.com"
    assert data.director_name == "Соколов А. И."
    assert data.phone == "+7 495 100 20 01"
    assert data.address is None
    assert data.rating == 7


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"name": ""}, "name"),
        ({"email": ""}, "email"),
        ({"email": "bad"}, "email"),
        ({"rating": "-2"}, "rating"),
        ({"rating": "x"}, "rating"),
        ({"inn": "1"}, "inn"),
        ({"phone": "1"}, "phone"),
    ],
)
def test_invalid_form_names_the_field(change, field):
    with pytest.raises(ValidationError) as error:
        validate_partner_form({**VALID_FORM, **change}, {1, 2}, 1)
    assert error.value.field == field


@pytest.mark.parametrize("chosen_type", [None, 99, "ООО"])
def test_unselected_partner_type_is_rejected(chosen_type):
    with pytest.raises(ValidationError) as error:
        validate_partner_form(VALID_FORM, {1, 2}, chosen_type)
    assert error.value.field == "partner_type"
