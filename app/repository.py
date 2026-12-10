"""Запросы приложения к базе данных.

Все запросы — постоянные строки с параметрами %s / %(имя)s; значения передаются отдельно
вторым аргументом execute(), поэтому ввод пользователя никогда не становится частью SQL.
"""

import logging
from datetime import date
from typing import Any

from psycopg import errors

from app.db import (
    DataIntegrityError,
    DuplicatePartnerError,
    PartnerHasSalesError,
    PartnerNotFoundError,
    session,
)
from app.discount import calculate_partner_discount
from app.models import PartnerData
from app.validation import clean_text

logger = logging.getLogger(__name__)

# Партнёры с суммой продаж. LEFT JOIN оставляет партнёров без продаж: для них SUM() даёт NULL.
LIST_PARTNERS_SQL = """
SELECT p.partner_id,
       pt.name AS partner_type,
       p.name,
       p.inn,
       p.director_name,
       p.phone,
       p.email,
       p.address,
       p.rating,
       SUM(s.quantity) AS total_quantity
FROM partners AS p
JOIN partner_types AS pt ON pt.partner_type_id = p.partner_type_id
LEFT JOIN sales_history AS s ON s.partner_id = p.partner_id
WHERE %(pattern)s::text IS NULL
   OR p.name ILIKE %(pattern)s::text
   OR p.inn ILIKE %(pattern)s::text
   OR p.email ILIKE %(pattern)s::text
   OR p.director_name ILIKE %(pattern)s::text
   OR p.phone ILIKE %(pattern)s::text
GROUP BY p.partner_id, pt.name
ORDER BY p.name, p.partner_id
"""

SELECT_PARTNER_SQL = """
SELECT p.partner_id,
       p.partner_type_id,
       pt.name AS partner_type,
       p.name,
       p.inn,
       p.director_name,
       p.phone,
       p.email,
       p.address,
       p.rating
FROM partners AS p
JOIN partner_types AS pt ON pt.partner_type_id = p.partner_type_id
WHERE p.partner_id = %s
"""

# Суммарный объём продаж одного партнёра за весь период (SUM + LEFT JOIN).
TOTAL_QUANTITY_SQL = """
SELECT SUM(s.quantity) AS total_quantity
FROM partners AS p
LEFT JOIN sales_history AS s ON s.partner_id = p.partner_id
WHERE p.partner_id = %s
GROUP BY p.partner_id
"""

INSERT_PARTNER_SQL = """
INSERT INTO partners
    (partner_type_id, name, inn, director_name, phone, email, address, rating)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
RETURNING partner_id
"""

UPDATE_PARTNER_SQL = """
UPDATE partners
SET partner_type_id = %s,
    name = %s,
    inn = %s,
    director_name = %s,
    phone = %s,
    email = %s,
    address = %s,
    rating = %s
WHERE partner_id = %s
"""

DELETE_PARTNER_SQL = "DELETE FROM partners WHERE partner_id = %s"

LIST_PARTNER_TYPES_SQL = "SELECT partner_type_id, name FROM partner_types ORDER BY partner_type_id"

# История реализации партнёра; границы периода необязательны (NULL — без ограничения).
PARTNER_HISTORY_SQL = """
SELECT s.sale_id,
       pr.name AS product_name,
       s.quantity,
       s.sale_date,
       pr.price,
       s.quantity * pr.price AS sale_sum
FROM sales_history AS s
JOIN products AS pr ON pr.product_id = s.product_id
WHERE s.partner_id = %(partner_id)s
  AND (%(date_from)s::date IS NULL OR s.sale_date >= %(date_from)s::date)
  AND (%(date_to)s::date IS NULL OR s.sale_date <= %(date_to)s::date)
ORDER BY s.sale_date DESC, pr.name, s.sale_id
"""

LIST_PRODUCT_TYPES_SQL = (
    "SELECT product_type_id, name, coefficient FROM product_types ORDER BY product_type_id"
)
LIST_MATERIAL_TYPES_SQL = (
    "SELECT material_type_id, name, defect_percent FROM material_types ORDER BY material_type_id"
)

CONSTRAINT_FIELDS = {
    "partners_inn_key": ("inn", "Партнёр с таким ИНН уже есть в базе. Проверьте ИНН."),
    "partners_email_key": ("email", "Партнёр с таким email уже есть в базе. Укажите другой email."),
}


def escape_like(text: str) -> str:
    """Экранировать служебные символы LIKE, чтобы поиск воспринимал ввод как обычный текст."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def with_discount(row: dict[str, Any]) -> dict[str, Any]:
    """Дополнить строку партнёра суммой продаж (без продаж — 0) и процентом скидки."""
    total_quantity = row.get("total_quantity")
    result = dict(row)
    result["total_quantity"] = int(total_quantity) if total_quantity is not None else 0
    result["discount_percent"] = calculate_partner_discount(total_quantity)
    return result


def list_partners(search: str | None = None, dsn: str | None = None) -> list[dict[str, Any]]:
    """Список партнёров по названию с суммой продаж и скидкой; search — необязательный поиск."""
    text = clean_text(search)
    pattern = f"%{escape_like(text)}%" if text else None
    with session(dsn) as connection:
        rows = connection.execute(LIST_PARTNERS_SQL, {"pattern": pattern}).fetchall()
    return [with_discount(row) for row in rows]


def get_partner(partner_id: int, dsn: str | None = None) -> dict[str, Any] | None:
    """Карточка партнёра или None, если такого идентификатора нет."""
    with session(dsn) as connection:
        return connection.execute(SELECT_PARTNER_SQL, (partner_id,)).fetchone()


def get_partner_total_quantity(partner_id: int, dsn: str | None = None) -> int | None:
    """Суммарный объём продаж партнёра в штуках: 0, если продаж нет; None, если партнёра нет."""
    with session(dsn) as connection:
        row = connection.execute(TOTAL_QUANTITY_SQL, (partner_id,)).fetchone()
    if row is None:
        return None
    return int(row["total_quantity"] or 0)


def get_partner_with_discount(partner_id: int, dsn: str | None = None) -> dict[str, Any] | None:
    """Данные партнёра, дополненные суммой продаж и текущим процентом скидки."""
    partner = get_partner(partner_id, dsn)
    if partner is None:
        return None
    total_quantity = get_partner_total_quantity(partner_id, dsn)
    return with_discount({**partner, "total_quantity": total_quantity})


def partner_values(data: PartnerData) -> tuple[Any, ...]:
    return (
        data.partner_type_id,
        data.name,
        data.inn,
        data.director_name,
        data.phone,
        data.email,
        data.address,
        data.rating,
    )


def translate_integrity_error(error: errors.IntegrityError, partner_id: int | None) -> Exception:
    """Превратить нарушение ограничения БД в исключение с понятным текстом."""
    constraint = error.diag.constraint_name or ""
    if isinstance(error, errors.UniqueViolation) and constraint in CONSTRAINT_FIELDS:
        field, message = CONSTRAINT_FIELDS[constraint]
        logger.warning("Партнёр не сохранён (id=%s): дубликат поля %s", partner_id, field)
        return DuplicatePartnerError(field, message)
    logger.error("Партнёр не сохранён (id=%s): нарушено ограничение %s", partner_id, constraint)
    return DataIntegrityError(
        "Данные не сохранены: нарушено ограничение целостности базы. "
        "Проверьте значения полей и повторите попытку."
    )


def create_partner(data: PartnerData, dsn: str | None = None) -> int:
    """Добавить партнёра и вернуть его идентификатор."""
    with session(dsn) as connection:
        try:
            row = connection.execute(INSERT_PARTNER_SQL, partner_values(data)).fetchone()
        except errors.IntegrityError as error:
            raise translate_integrity_error(error, None) from error
    logger.info("Добавлен партнёр id=%s", row["partner_id"])
    return row["partner_id"]


def update_partner(partner_id: int, data: PartnerData, dsn: str | None = None) -> None:
    """Обновить карточку партнёра; PartnerNotFoundError, если запись уже удалена."""
    with session(dsn) as connection:
        try:
            cursor = connection.execute(UPDATE_PARTNER_SQL, (*partner_values(data), partner_id))
        except errors.IntegrityError as error:
            raise translate_integrity_error(error, partner_id) from error
        updated_rows = cursor.rowcount
    if updated_rows == 0:
        logger.error("Обновление партнёра id=%s невозможно: запись не найдена", partner_id)
        raise PartnerNotFoundError(
            "Партнёр не найден: возможно, его уже удалили. "
            "Закройте карточку, обновите список и повторите попытку."
        )
    logger.info("Обновлён партнёр id=%s", partner_id)


def delete_partner(partner_id: int, dsn: str | None = None) -> None:
    """Удалить партнёра без истории продаж; иначе PartnerHasSalesError (ON DELETE RESTRICT)."""
    with session(dsn) as connection:
        try:
            cursor = connection.execute(DELETE_PARTNER_SQL, (partner_id,))
        except (errors.ForeignKeyViolation, errors.RestrictViolation) as error:
            logger.warning("Удаление партнёра id=%s отклонено: есть история продаж", partner_id)
            raise PartnerHasSalesError(
                "Партнёра нельзя удалить: за ним числится история продаж. "
                "Сначала удалите связанные отгрузки либо оставьте партнёра в списке."
            ) from error
        deleted_rows = cursor.rowcount
    if deleted_rows == 0:
        raise PartnerNotFoundError("Партнёр не найден: возможно, его уже удалили. Обновите список.")
    logger.info("Удалён партнёр id=%s", partner_id)


def list_partner_types(dsn: str | None = None) -> list[dict[str, Any]]:
    """Значения выпадающего списка «Тип партнёра»."""
    with session(dsn) as connection:
        return connection.execute(LIST_PARTNER_TYPES_SQL).fetchall()


def list_partner_history(
    partner_id: int,
    date_from: date | None = None,
    date_to: date | None = None,
    dsn: str | None = None,
) -> list[dict[str, Any]]:
    """История реализации партнёра: продукция, количество, дата и сумма; новые сначала."""
    parameters = {"partner_id": partner_id, "date_from": date_from, "date_to": date_to}
    with session(dsn) as connection:
        return connection.execute(PARTNER_HISTORY_SQL, parameters).fetchall()


def list_product_types(dsn: str | None = None) -> list[dict[str, Any]]:
    with session(dsn) as connection:
        return connection.execute(LIST_PRODUCT_TYPES_SQL).fetchall()


def list_material_types(dsn: str | None = None) -> list[dict[str, Any]]:
    with session(dsn) as connection:
        return connection.execute(LIST_MATERIAL_TYPES_SQL).fetchall()
