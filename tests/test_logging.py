"""Журнал app.log: дата, время и понятный текст ошибки."""

import contextlib
import logging
import re
import subprocess
import sys
from pathlib import Path

from app import repository
from app.db import DatabaseError
from app.logging_setup import default_log_path, install_exception_hook, setup_logging
from app.ui.main_window import MainWindow

ROOT = Path(__file__).resolve().parent.parent
LINE_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} (INFO|WARNING|ERROR|CRITICAL) \S+: .+$"
)


def test_log_lines_have_date_time_level_and_text(tmp_path):
    path = setup_logging(tmp_path / "logs" / "app.log", console=False)
    logging.getLogger("app.test").error("Не удалось сохранить партнёра: %s", "нет связи")
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert LINE_PATTERN.match(lines[0])
    assert lines[0].endswith("ERROR app.test: Не удалось сохранить партнёра: нет связи")


def test_repeated_setup_does_not_duplicate_lines(tmp_path):
    path = tmp_path / "app.log"
    setup_logging(path, console=False)
    setup_logging(path, console=False)
    logging.getLogger("app.test").warning("один раз")
    assert path.read_text(encoding="utf-8").count("один раз") == 1


def test_console_handler_is_optional(tmp_path):
    setup_logging(tmp_path / "a.log", console=True)
    assert len(logging.getLogger("app").handlers) == 2
    setup_logging(tmp_path / "a.log", console=False)
    assert len(logging.getLogger("app").handlers) == 1


def test_default_path_comes_from_environment_or_repository_root(monkeypatch, tmp_path):
    monkeypatch.setenv("PARTNERS_LOG", str(tmp_path / "custom.log"))
    assert default_log_path() == tmp_path / "custom.log"
    monkeypatch.delenv("PARTNERS_LOG")
    assert default_log_path() == ROOT / "app.log"


def test_uncaught_exceptions_are_logged_with_traceback(tmp_path, monkeypatch):
    path = setup_logging(tmp_path / "app.log", console=False)
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    install_exception_hook()
    try:
        raise RuntimeError("неожиданная поломка")
    except RuntimeError:
        sys.excepthook(*sys.exc_info())
    text = path.read_text(encoding="utf-8")
    assert "CRITICAL" in text
    assert "Необработанная ошибка приложения: неожиданная поломка" in text
    assert "Traceback" in text


def test_keyboard_interrupt_is_left_to_the_previous_hook(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: calls.append(args[0]))
    install_exception_hook()
    sys.excepthook(KeyboardInterrupt, KeyboardInterrupt(), None)
    assert calls == [KeyboardInterrupt]


def test_validation_failure_and_database_outage_are_logged(qapp, demo_db, messages, isolated_log):
    window = MainWindow()
    window.add_button.click()
    card = window.edit_window
    card.edits["name"].setText("Журнал")
    card.edits["inn"].setText("7700000055")
    card.edits["email"].setText("log@example.com")
    card.type_combo.setCurrentIndex(0)
    card.edits["rating"].setText("-1")
    card.save_button.click()
    text = isolated_log.read_text(encoding="utf-8")
    assert (
        "Карточка партнёра не сохранена, поле «rating»: Рейтинг не может быть отрицательным" in text
    )
    assert all(LINE_PATTERN.match(line) for line in text.splitlines() if line.startswith("20"))


def test_database_errors_are_logged_by_the_data_layer(app_db, isolated_log, monkeypatch):
    monkeypatch.setenv("PARTNERS_DSN", "postgresql://partners@127.0.0.1:1/partners")
    with contextlib.suppress(DatabaseError):
        repository.list_partners()
    assert "ERROR app.db: Не удалось подключиться к базе данных" in isolated_log.read_text(
        encoding="utf-8"
    )


def test_application_entry_point_starts_and_writes_the_log(app_db, tmp_path):
    log_path = tmp_path / "entry.log"
    code = (
        "from PySide6.QtWidgets import QApplication\n"
        "QApplication.exec = lambda *args: 0\n"
        "import app.__main__ as entry\n"
        "raise SystemExit(entry.main())\n"
    )
    environment = {
        "PATH": "/usr/bin:/bin",
        "QT_QPA_PLATFORM": "offscreen",
        "PARTNERS_DSN": app_db,
        "PARTNERS_LOG": str(log_path),
    }
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "Приложение запущено" in log_path.read_text(encoding="utf-8")
