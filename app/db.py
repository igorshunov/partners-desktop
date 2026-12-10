"""Подключение к PostgreSQL и исключения слоя данных.

Строка подключения берётся из переменной окружения PARTNERS_DSN. Все запросы приложения
выполняются с параметрами (%s), значения никогда не подставляются в текст SQL.
"""

import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

DEFAULT_DSN = "postgresql://partners@127.0.0.1:55432/partners"
CONNECT_TIMEOUT_SECONDS = 5

logger = logging.getLogger(__name__)


class DatabaseError(Exception):
    """Ошибка работы с базой данных; текст пригоден для показа пользователю."""


class DatabaseUnavailableError(DatabaseError):
    """СУБД недоступна: сервер выключен, неверный адрес или порт."""


class DuplicatePartnerError(DatabaseError):
    """Партнёр с таким ИНН или email уже есть; field — "inn" или "email"."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field


class PartnerHasSalesError(DatabaseError):
    """Партнёра нельзя удалить: на него ссылается история продаж."""


class DataIntegrityError(DatabaseError):
    """Данные нарушают ограничение базы (формат ИНН, ссылка на несуществующий тип и т. п.)."""


class PartnerNotFoundError(DatabaseError):
    """Партнёр не найден: запись удалена другим пользователем или идентификатор неверен."""


def get_dsn() -> str:
    """Строка подключения: PARTNERS_DSN или значение по умолчанию."""
    return os.environ.get("PARTNERS_DSN", DEFAULT_DSN)


def connect(dsn: str | None = None) -> psycopg.Connection:
    """Открыть соединение; результат запросов — словари (dict_row)."""
    try:
        return psycopg.connect(
            dsn or get_dsn(),
            row_factory=dict_row,
            connect_timeout=CONNECT_TIMEOUT_SECONDS,
        )
    except psycopg.OperationalError as error:
        logger.error("Не удалось подключиться к базе данных: %s", str(error).strip())
        raise DatabaseUnavailableError(
            "Не удалось подключиться к базе данных. Проверьте, что сервер PostgreSQL запущен "
            "и строка подключения PARTNERS_DSN указана верно, затем повторите попытку."
        ) from error


@contextmanager
def session(dsn: str | None = None) -> Iterator[psycopg.Connection]:
    """Соединение на одну операцию: commit при успехе, rollback при ошибке, затем закрытие.

    Ошибки драйвера превращаются в DatabaseError с понятным текстом и записью в журнал.
    """
    connection = connect(dsn)
    try:
        with connection:
            yield connection
    except DatabaseError:
        raise
    except psycopg.OperationalError as error:
        logger.error("Потеряно соединение с базой данных: %s", str(error).strip())
        raise DatabaseUnavailableError(
            "Соединение с базой данных потеряно. Проверьте, что сервер PostgreSQL запущен, "
            "и повторите операцию."
        ) from error
    except psycopg.Error as error:
        logger.error("Ошибка выполнения запроса к базе данных: %s", str(error).strip())
        raise DatabaseError(
            "Операция с базой данных не выполнена. Повторите попытку; "
            "если ошибка повторяется, сообщите администратору (подробности записаны в app.log)."
        ) from error
