"""Слой подключения: сообщения об ошибках СУБД и преобразование исключений драйвера."""

import psycopg
import pytest

from app.db import DatabaseError, DatabaseUnavailableError, connect, get_dsn, session


def test_dsn_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("PARTNERS_DSN", "postgresql://u@h:1/d")
    assert get_dsn() == "postgresql://u@h:1/d"
    monkeypatch.delenv("PARTNERS_DSN")
    assert get_dsn() == "postgresql://partners@127.0.0.1:55432/partners"


def test_connection_returns_dict_rows(app_db):
    with connect() as connection:
        assert connection.execute("SELECT 1 AS one").fetchone() == {"one": 1}


def test_unreachable_server_gives_a_readable_error():
    with pytest.raises(DatabaseUnavailableError, match="PARTNERS_DSN"):
        connect("postgresql://partners@127.0.0.1:1/partners")


def test_lost_connection_during_work_is_reported_as_unavailable(app_db, isolated_log):
    with (
        pytest.raises(DatabaseUnavailableError, match="Соединение с базой данных потеряно"),
        session(),
    ):
        raise psycopg.OperationalError("server closed the connection")
    assert "Потеряно соединение" in isolated_log.read_text(encoding="utf-8")


def test_other_driver_errors_become_database_errors(app_db, isolated_log):
    with pytest.raises(DatabaseError, match="app.log"), session() as connection:
        connection.execute("SELEKT 1")
    assert "Ошибка выполнения запроса" in isolated_log.read_text(encoding="utf-8")


def test_session_rolls_back_on_error(app_db):
    with pytest.raises(DatabaseError), session() as connection:
        connection.execute("INSERT INTO partner_types (name) VALUES ('Временный')")
        connection.execute("SELEKT 1")
    with session() as connection:
        found = connection.execute(
            "SELECT COUNT(*) AS n FROM partner_types WHERE name = 'Временный'"
        ).fetchone()
    assert found["n"] == 0
