"""Расчёт расхода материала на партию продукции с учётом брака.

Формула: расход = ceil(количество × param_1 × param_2 × коэффициент типа продукции
× (1 + процент брака / 100)). Коэффициент и процент брака читаются из справочников БД
(таблицы product_types и material_types). При неверных данных функция возвращает -1.
"""

import logging
import math
from decimal import Decimal, localcontext

import psycopg

from app.db import session

INVALID_RESULT = -1
DECIMAL_PRECISION = 60

SELECT_COEFFICIENT_SQL = "SELECT coefficient FROM product_types WHERE product_type_id = %s"
SELECT_DEFECT_PERCENT_SQL = "SELECT defect_percent FROM material_types WHERE material_type_id = %s"

logger = logging.getLogger(__name__)


class MaterialInputError(ValueError):
    """Входные данные расчёта неверны; текст объясняет, что исправить."""


def is_whole_number(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def is_positive_real(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, int | float | Decimal):
        return False
    return Decimal(str(value)).is_finite() and value > 0


def check_arguments(
    product_type_id: object,
    material_type_id: object,
    quantity: object,
    param_1: object,
    param_2: object,
) -> None:
    """Проверить аргументы без обращения к базе; при ошибке поднять MaterialInputError."""
    if not is_whole_number(product_type_id) or not is_whole_number(material_type_id):
        raise MaterialInputError("Идентификаторы типов продукции и материала должны быть целыми.")
    if not is_whole_number(quantity) or quantity <= 0:
        raise MaterialInputError("Количество продукции должно быть целым числом больше нуля.")
    if not is_positive_real(param_1) or not is_positive_real(param_2):
        raise MaterialInputError(
            "Параметры продукции должны быть положительными числами (отрицательные, "
            "нулевые и нечисловые значения не допускаются)."
        )


def fetch_reference_values(
    connection: psycopg.Connection, product_type_id: int, material_type_id: int
) -> tuple[Decimal, Decimal]:
    """Прочитать коэффициент типа продукции и процент брака материала из справочников."""
    coefficient_row = connection.execute(SELECT_COEFFICIENT_SQL, (product_type_id,)).fetchone()
    if coefficient_row is None:
        raise MaterialInputError(f"Тип продукции с идентификатором {product_type_id} не найден.")
    defect_row = connection.execute(SELECT_DEFECT_PERCENT_SQL, (material_type_id,)).fetchone()
    if defect_row is None:
        raise MaterialInputError(f"Тип материала с идентификатором {material_type_id} не найден.")
    return coefficient_row["coefficient"], defect_row["defect_percent"]


def load_reference_values(
    product_type_id: object,
    material_type_id: object,
    quantity: object,
    param_1: object,
    param_2: object,
    connection: psycopg.Connection | None,
) -> tuple[Decimal, Decimal]:
    check_arguments(product_type_id, material_type_id, quantity, param_1, param_2)
    if connection is not None:
        return fetch_reference_values(connection, product_type_id, material_type_id)
    with session() as own_connection:
        return fetch_reference_values(own_connection, product_type_id, material_type_id)


def compute_consumption(
    coefficient: Decimal,
    defect_percent: Decimal,
    quantity: int,
    param_1: float | Decimal,
    param_2: float | Decimal,
) -> int:
    """Чистая формула расчёта; все аргументы уже проверены."""
    with localcontext() as context:
        context.prec = DECIMAL_PRECISION
        # Параметры идут через str(): Decimal(1.1) тянет двоичную погрешность float
        # (1.1 * 1.1 * 100 даёт 121.00000000000001), и ceil ошибся бы на единицу.
        base_per_unit = Decimal(str(param_1)) * Decimal(str(param_2)) * coefficient
        net_consumption = base_per_unit * quantity
        gross_consumption = net_consumption * (1 + defect_percent / 100)
        return math.ceil(gross_consumption)


def calculate_material_consumption(
    product_type_id: int,
    material_type_id: int,
    quantity: int,
    param_1: float,
    param_2: float,
    connection: psycopg.Connection | None = None,
) -> int:
    """Рассчитать расход материала; вернуть -1 при несуществующих типах, неверных параметрах
    или количестве не больше нуля.

    Недоступность СУБД не маскируется под -1: поднимается DatabaseUnavailableError.
    """
    try:
        coefficient, defect_percent = load_reference_values(
            product_type_id, material_type_id, quantity, param_1, param_2, connection
        )
    except MaterialInputError as error:
        logger.warning("Расчёт материалов отклонён: %s", error)
        return INVALID_RESULT
    return compute_consumption(coefficient, defect_percent, quantity, param_1, param_2)


def explain_material_error(
    product_type_id: object,
    material_type_id: object,
    quantity: object,
    param_1: object,
    param_2: object,
    connection: psycopg.Connection | None = None,
) -> str:
    """Причина, по которой расчёт вернул -1; пустая строка, если данные верны."""
    try:
        load_reference_values(
            product_type_id, material_type_id, quantity, param_1, param_2, connection
        )
    except MaterialInputError as error:
        return str(error)
    return ""
