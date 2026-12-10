"""Журнал ошибок приложения: файл app.log с датой, временем и понятным текстом."""

import logging
import os
import sys
from pathlib import Path

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
LOG_FILE_NAME = "app.log"
PACKAGE_LOGGER_NAME = "app"

logger = logging.getLogger(__name__)


def default_log_path() -> Path:
    """Путь к журналу: переменная PARTNERS_LOG или app.log в корне репозитория."""
    configured = os.environ.get("PARTNERS_LOG")
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parent.parent / LOG_FILE_NAME


def setup_logging(log_path: Path | str | None = None, *, console: bool = True) -> Path:
    """Подключить запись журнала в файл (и в консоль). Повторный вызов заменяет обработчики."""
    target = Path(log_path) if log_path else default_log_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    package_logger = logging.getLogger(PACKAGE_LOGGER_NAME)
    package_logger.setLevel(logging.INFO)
    for handler in list(package_logger.handlers):
        package_logger.removeHandler(handler)
        handler.close()
    formatter = logging.Formatter(LOG_FORMAT, LOG_DATE_FORMAT)
    file_handler = logging.FileHandler(target, encoding="utf-8")
    file_handler.setFormatter(formatter)
    package_logger.addHandler(file_handler)
    if console:
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setFormatter(formatter)
        package_logger.addHandler(console_handler)
    return target


def install_exception_hook() -> None:
    """Записывать в журнал исключения, которые никто не перехватил."""
    previous_hook = sys.excepthook

    def log_uncaught(exc_type, exc_value, exc_traceback):
        if issubclass(exc_type, KeyboardInterrupt):
            previous_hook(exc_type, exc_value, exc_traceback)
            return
        logger.critical(
            "Необработанная ошибка приложения: %s",
            exc_value,
            exc_info=(exc_type, exc_value, exc_traceback),
        )

    sys.excepthook = log_uncaught
