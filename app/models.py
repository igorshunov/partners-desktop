"""Простые структуры данных, которыми обмениваются слои приложения."""

from dataclasses import dataclass


@dataclass(frozen=True)
class PartnerData:
    """Проверенные данные карточки партнёра, готовые к записи в базу."""

    partner_type_id: int
    name: str
    inn: str
    email: str
    rating: int
    director_name: str | None = None
    phone: str | None = None
    address: str | None = None
