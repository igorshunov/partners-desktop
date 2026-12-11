"""Форматирование значений для показа пользователю (по-русски)."""

from datetime import date
from decimal import Decimal

NBSP = " "


def format_quantity(value: int) -> str:
    """12345 -> «12 345» (неразрывный пробел между разрядами)."""
    return f"{value:,}".replace(",", NBSP)


def format_money(value: Decimal) -> str:
    """29583925 -> «29 583 925,00»."""
    return f"{value:,.2f}".replace(",", NBSP).replace(".", ",")


def format_date(value: date) -> str:
    """Дата в привычном виде ДД.ММ.ГГГГ."""
    return value.strftime("%d.%m.%Y")


def format_decimal(value: Decimal) -> str:
    """1.2000 -> «1,2»: без лишних нулей, с десятичной запятой."""
    return f"{value.normalize():f}".replace(".", ",")


def format_discount(percent: int) -> str:
    """Скидка в том виде, как в руководстве по стилю: «10%»."""
    return f"{percent}%"
