"""Запуск приложения:  python -m app"""

import logging
import sys

from PySide6.QtWidgets import QApplication

from app.logging_setup import install_exception_hook, setup_logging
from app.ui.main_window import MainWindow
from app.ui.style import apply_style

logger = logging.getLogger("app.main")


def main() -> int:
    log_path = setup_logging()
    install_exception_hook()
    logger.info("Приложение запущено, журнал: %s", log_path)
    application = QApplication(sys.argv)
    apply_style(application)
    window = MainWindow()
    window.show()
    return application.exec()


if __name__ == "__main__":
    sys.exit(main())
