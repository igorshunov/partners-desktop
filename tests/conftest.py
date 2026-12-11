"""Общие фикстуры: изолированная схема PostgreSQL для тестов и режим offscreen для Qt.

Тесты работают в отдельной схеме test_<случайный суффикс> той же базы, поэтому рабочая база
приложения не затрагивается. Если СУБД недоступна, тесты с базой пропускаются с пояснением.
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
from app.etl import run_source_set  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_SQL = (ROOT / "db" / "schema.sql").read_text(encoding="utf-8")
SEED_SQL = (ROOT / "db" / "seed_reference.sql").read_text(encoding="utf-8")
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
    """Чистая база со справочниками из seed_reference.sql; PARTNERS_DSN указывает на неё."""
    monkeypatch.setenv("PARTNERS_DSN", db_dsn)
    with psycopg.connect(db_dsn, autocommit=True) as connection:
        connection.execute(TRUNCATE_ALL_SQL)
        connection.execute(SEED_SQL)
    return db_dsn


@pytest.fixture
def real_db(app_db):
    """База со справочниками и данными задания 68810 (рабочая база приложения)."""
    run_source_set("68810", dsn=app_db)
    return app_db


@pytest.fixture
def import_db(app_db):
    """База со справочниками и данными задания 59885 (второй набор файлов курса)."""
    run_source_set("59885", dsn=app_db)
    return app_db


def add_sale(dsn, partner_id, quantity, sale_date="2023-11-01", product_id=101):
    """Добавить отгрузку по цене продукции из справочника; вернуть номер строки продаж."""
    with psycopg.connect(dsn, autocommit=True) as connection:
        return connection.execute(
            "INSERT INTO sales_history (partner_id, product_id, quantity, sale_date, amount) "
            "SELECT %s, product_id, %s, %s, %s * price FROM products WHERE product_id = %s "
            "RETURNING sale_id",
            (partner_id, quantity, sale_date, quantity, product_id),
        ).fetchone()[0]


# Номер партнёра -> (общий объём продаж, скидка в процентах): границы ступеней скидки.
BOUNDARY_TOTALS = {
    1: (9999, 0),
    2: (10000, 5),
    3: (49999, 5),
    4: (50000, 10),
    5: (299999, 10),
    6: (300000, 15),
    7: (0, 0),
}


@pytest.fixture
def boundary_db(real_db):
    """Настоящие партнёры 68810 с добавленными отгрузками до границ ступеней скидки.

    Реальные объёмы (1-10 шт.) все дают скидку 0 %, поэтому недостающее количество добавлено
    отгрузками; партнёр 6 добавлен с объёмом 300 000, партнёр 7 — без продаж.
    """
    with psycopg.connect(real_db, autocommit=True) as connection:
        connection.execute(
            "INSERT INTO partners (partner_type_id, name, inn, email) VALUES "
            "(2, 'Граничный объём', '7700000300', 'boundary@example.com'), "
            "(2, 'Без продаж', '7700000000', 'silent@example.com')"
        )
        for partner_id, (target, _discount) in BOUNDARY_TOTALS.items():
            current = connection.execute(
                "SELECT COALESCE(SUM(quantity), 0) FROM sales_history WHERE partner_id = %s",
                (partner_id,),
            ).fetchone()[0]
            if target > current:
                add_sale(real_db, partner_id, target - current)
    return real_db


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
