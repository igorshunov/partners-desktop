"""Ядро бизнес-логики: индивидуальная скидка партнёра по суммарному объёму покупок."""

# Пороги проверяются от большего к меньшему: (минимальный объём в штуках, скидка в процентах).
DISCOUNT_STEPS = (
    (300_000, 15),
    (50_000, 10),
    (10_000, 5),
)


def calculate_partner_discount(total_quantity: int | None) -> int:
    """Вернуть скидку партнёра в процентах по общему количеству купленных штук.

    До 10 000 шт. — 0 %, от 10 000 до 49 999 — 5 %, от 50 000 до 299 999 — 10 %,
    от 300 000 — 15 %. Отсутствие продаж (None, то есть SUM(quantity) IS NULL) — 0 %.
    """
    if total_quantity is None:
        return 0
    for threshold, percent in DISCOUNT_STEPS:
        if total_quantity >= threshold:
            return percent
    return 0
