"""Проверка данных формы партнёра до отправки в базу.

Каждая функция разбора возвращает очищенное значение или поднимает ValidationError
с текстом для пользователя: что не так и как исправить.
"""

import re
from collections.abc import Collection, Mapping

from app.models import PartnerData

MAX_RATING = 2_147_483_647
MAX_LENGTHS = {
    "name": 200,
    "director_name": 150,
    "phone": 30,
    "email": 254,
    "address": 300,
}
FIELD_TITLES = {
    "name": "Наименование",
    "partner_type": "Тип партнёра",
    "rating": "Рейтинг",
    "address": "Адрес",
    "director_name": "ФИО директора",
    "phone": "Телефон",
    "email": "Email",
    "inn": "ИНН",
}
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
INN_PATTERN = re.compile(r"^([0-9]{10}|[0-9]{12})$")
PHONE_ALLOWED_PATTERN = re.compile(r"^\+?[0-9\s()\-]+$")
WHITESPACE_PATTERN = re.compile(r"\s+")


class ValidationError(Exception):
    """Данные не прошли проверку; field — ключ поля формы, message — текст для пользователя."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field
        self.message = message


def clean_text(value: object) -> str:
    """Убрать пробелы по краям и повторяющиеся пробелы внутри (включая неразрывные)."""
    if value is None:
        return ""
    # PostgreSQL не хранит символ NUL в тексте, поэтому он удаляется сразу.
    return WHITESPACE_PATTERN.sub(" ", str(value).replace("\x00", "")).strip()


def parse_rating(text: str) -> int:
    """Рейтинг: целое число не меньше нуля."""
    try:
        rating = int(clean_text(text))
    except ValueError:
        raise ValidationError(
            "rating",
            "Рейтинг должен быть целым числом от 0. "
            "Пожалуйста, удалите буквы, знаки препинания и пробелы и повторите попытку.",
        ) from None
    if rating < 0:
        raise ValidationError(
            "rating",
            "Рейтинг не может быть отрицательным. "
            "Введите целое число от 0 (например, 5) и повторите попытку.",
        )
    if rating > MAX_RATING:
        raise ValidationError(
            "rating",
            f"Рейтинг слишком большой. Введите целое число от 0 до {MAX_RATING}.",
        )
    return rating


def parse_required_text(field: str, text: str) -> str:
    """Обязательное текстовое поле: не пустое и не длиннее столбца в базе."""
    value = clean_text(text)
    title = FIELD_TITLES[field]
    if not value:
        raise ValidationError(
            field, f"Поле «{title}» не заполнено. Введите значение и повторите попытку."
        )
    return check_length(field, value)


def parse_optional_text(field: str, text: str) -> str | None:
    """Необязательное текстовое поле: пустое значение превращается в NULL."""
    value = clean_text(text)
    if not value:
        return None
    return check_length(field, value)


def check_length(field: str, value: str) -> str:
    limit = MAX_LENGTHS.get(field)
    if limit is not None and len(value) > limit:
        raise ValidationError(
            field,
            f"Поле «{FIELD_TITLES[field]}» слишком длинное: {len(value)} символов при "
            f"допустимых {limit}. Сократите текст и повторите попытку.",
        )
    return value


def parse_inn(text: str) -> str:
    """ИНН: 10 цифр (организация) или 12 цифр (ИП)."""
    value = re.sub(r"[\s\-]", "", clean_text(text))
    if not value:
        raise ValidationError("inn", "Поле «ИНН» не заполнено. Введите 10 или 12 цифр.")
    if not INN_PATTERN.match(value):
        raise ValidationError(
            "inn",
            "ИНН должен состоять ровно из 10 цифр (организация) или 12 цифр (ИП). "
            "Уберите буквы и лишние знаки и повторите попытку.",
        )
    return value


def parse_email(text: str) -> str:
    """Email: обязательный, приводится к нижнему регистру, вида имя@домен.зона."""
    value = clean_text(text).lower()
    if not value:
        raise ValidationError(
            "email", "Поле «Email» не заполнено. Введите адрес вида name@company.ru."
        )
    if not EMAIL_PATTERN.match(value):
        raise ValidationError(
            "email",
            "Email указан в неверном формате. Введите адрес вида name@company.ru "
            "(один знак @ и точка в домене, без пробелов).",
        )
    return check_length("email", value)


def normalise_phone(text: str) -> str | None:
    """Телефон: необязательный; 10–15 цифр; российские номера приводятся к +7 (XXX) XXX-XX-XX."""
    value = clean_text(text)
    if not value:
        return None
    if not PHONE_ALLOWED_PATTERN.match(value):
        raise ValidationError(
            "phone",
            "Телефон содержит недопустимые символы. Используйте цифры, пробелы, скобки, "
            "дефис и знак + (например, +7 (999) 123-45-67).",
        )
    digits = re.sub(r"\D", "", value)
    if not 10 <= len(digits) <= 15:
        raise ValidationError(
            "phone",
            "В номере телефона должно быть от 10 до 15 цифр. "
            "Проверьте номер (например, +7 (999) 123-45-67) и повторите попытку.",
        )
    if len(digits) == 11 and digits[0] in "78":
        digits = digits[1:]
    if len(digits) == 10:
        return f"+7 ({digits[:3]}) {digits[3:6]}-{digits[6:8]}-{digits[8:]}"
    return check_length("phone", value)


def validate_partner_form(
    values: Mapping[str, str], valid_type_ids: Collection[int], partner_type_id: object
) -> PartnerData:
    """Собрать PartnerData из значений формы или поднять ValidationError для первого же поля."""
    name = parse_required_text("name", values.get("name", ""))
    if partner_type_id not in valid_type_ids:
        raise ValidationError(
            "partner_type",
            "Не выбран тип партнёра. Выберите значение из выпадающего списка и повторите попытку.",
        )
    inn = parse_inn(values.get("inn", ""))
    email = parse_email(values.get("email", ""))
    rating = parse_rating(values.get("rating", ""))
    phone = normalise_phone(values.get("phone", ""))
    return PartnerData(
        partner_type_id=int(partner_type_id),
        name=name,
        inn=inn,
        email=email,
        rating=rating,
        director_name=parse_optional_text("director_name", values.get("director_name", "")),
        phone=phone,
        address=parse_optional_text("address", values.get("address", "")),
    )
