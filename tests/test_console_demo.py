"""Консольная демонстрация: каждая команда печатает ожидаемые строки."""

import pytest

from scripts import console_demo


@pytest.fixture(autouse=True)
def keep_repository_log_clean(monkeypatch):
    monkeypatch.setattr(console_demo, "setup_logging", lambda **_: None)


def run(argv, capsys):
    assert console_demo.main(argv) == 0
    return capsys.readouterr().out


def test_discount_table(capsys):
    text = run(["discount"], capsys)
    assert "9999 | 0 %" in text
    assert "10000 | 5 %" in text
    assert "49999 | 5 %" in text
    assert "50000 | 10 %" in text
    assert "300000 | 15 %" in text
    assert "нет продаж | 0 %" in text


def test_partner_with_discount_for_known_and_unknown_partners(real_db, capsys):
    text = run(["partner"], capsys)
    assert (
        "№ 1: ООО Вектор, ИНН 7701234567, email vector@mail.ru, продано 2 шт., скидка 0 %" in text
    )
    assert "№ 3: АО Технолоджис" in text
    assert "продано 10 шт., скидка 0 %" in text
    assert "№ 999: партнёр не найден" in text


def test_materials_cases(real_db, capsys):
    text = run(["materials"], capsys)
    assert "(1, 1, 10, 2.0, 3.0) -> 73" in text
    assert "(1, 2, 10, 2.0, 3.0) -> 74" in text
    assert text.count("-> -1") == 6


def test_history_rows(real_db, capsys):
    text = run(["history"], capsys)
    assert "Наименование продукции" in text
    assert len(text.strip().splitlines()) == 2 + 1
    assert 'Монитор 27"' in text


def test_unavailable_database_is_reported(monkeypatch, capsys):
    monkeypatch.setenv("PARTNERS_DSN", "postgresql://partners@127.0.0.1:1/partners")
    assert console_demo.main(["partner"]) == 1
    assert "Ошибка базы данных" in capsys.readouterr().err


def test_unknown_command_is_refused():
    with pytest.raises(SystemExit):
        console_demo.main(["nothing"])
