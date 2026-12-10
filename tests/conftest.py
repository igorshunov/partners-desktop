"""Общие фикстуры: изолированная схема PostgreSQL для тестов и режим offscreen для Qt.

Тесты работают в отдельной схеме test_<случайный суффикс> той же базы, поэтому демонстрационные
данные не затрагиваются. Если СУБД недоступна, тесты с базой пропускаются с пояснением.
"""

import os
import uuid
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.*=false;default.warning=false")

import psycopg  # noqa: E402
import pytest  # noqa: E402
from psycopg import sql  # noqa: E402
from psycopg.conninfo import make_conninfo  # noqa: E402

from app.db import DEFAULT_DSN  # noqa: E402
from app.etl import DEMO_FILES, run_import  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_SQL = (ROOT / "db" / "schema.sql").read_text(encoding="utf-8")
SEED_SQL = (ROOT / "db" / "seed_demo.sql").read_text(encoding="utf-8")
TRUNCATE_ALL_SQL = (
    "TRUNCATE sales_history, products, partners, partner_types, product_types, material_types "
    "RESTART IDENTITY CASCADE"
)


@pytest.fixture(scope="session")
def db_dsn():
    """Строка подключения к временной схеме; схема удаляется после прогона."""
    base_dsn = os.environ.get("PARTNERS_DSN", DEFAULT_DSN)
    try:
        admin = psycopg.connect(base_dsn, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError as error:
        pytest.skip(
            f"PostgreSQL недоступен ({str(error).strip()}). "
            "Запустите scripts/dev_db.sh start и задайте PARTNERS_DSN."
        )
    schema = f"test_{uuid.uuid4().hex[:10]}"
    admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    dsn = make_conninfo(base_dsn, options=f"-c search_path={schema}")
    with psycopg.connect(dsn, autocommit=True) as connection:
        connection.execute(SCHEMA_SQL)
    yield dsn
    admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
    admin.close()


@pytest.fixture
def app_db(db_dsn, monkeypatch):
    """Чистая база со справочниками из seed_demo.sql; приложение читает её через PARTNERS_DSN."""
    monkeypatch.setenv("PARTNERS_DSN", db_dsn)
    with psycopg.connect(db_dsn, autocommit=True) as connection:
        connection.execute(TRUNCATE_ALL_SQL)
        connection.execute(SEED_SQL)
    return db_dsn


@pytest.fixture
def demo_db(app_db):
    """База со справочниками и очищенными демонстрационными данными (data/demo)."""
    run_import(DEMO_FILES["partners"], DEMO_FILES["products"], DEMO_FILES["sales"], dsn=app_db)
    return app_db


@pytest.fixture
def reference_ids(app_db):
    """Справочники с известными значениями для проверки расчёта материалов."""
    with psycopg.connect(app_db, autocommit=True) as connection:
        product_type = connection.execute(
            "INSERT INTO product_types (name, coefficient) VALUES ('Тест 1.5', 1.5) "
            "RETURNING product_type_id"
        ).fetchone()[0]
        unit_type = connection.execute(
            "INSERT INTO product_types (name, coefficient) VALUES ('Тест 1.0', 1.0) "
            "RETURNING product_type_id"
        ).fetchone()[0]
        no_defect = connection.execute(
            "INSERT INTO material_types (name, defect_percent) VALUES ('Без брака', 0) "
            "RETURNING material_type_id"
        ).fetchone()[0]
        two_percent = connection.execute(
            "INSERT INTO material_types (name, defect_percent) VALUES ('Брак 2 процента', 2) "
            "RETURNING material_type_id"
        ).fetchone()[0]
    return {
        "product_1_5": product_type,
        "product_1_0": unit_type,
        "material_0": no_defect,
        "material_2": two_percent,
    }


@pytest.fixture(autouse=True)
def isolated_log(tmp_path):
    """Журнал каждого теста пишется во временный файл, а не в app.log репозитория."""
    from app.logging_setup import setup_logging

    path = setup_logging(tmp_path / "app.log", console=False)
    yield path
    import logging

    for handler in list(logging.getLogger("app").handlers):
        logging.getLogger("app").removeHandler(handler)
        handler.close()


@pytest.fixture(scope="session")
def qapp():
    """Одно приложение Qt на весь прогон (платформа offscreen: окна на экран не выводятся)."""
    from PySide6.QtWidgets import QApplication

    from app.ui.style import apply_style

    application = QApplication.instance() or QApplication([])
    apply_style(application)
    yield application


@pytest.fixture
def messages(qapp):
    """Подменяет QMessageBox.exec и записывает все показанные сообщения."""
    from app.ui.testing import MessageRecorder

    with MessageRecorder() as recorder:
        yield recorder
