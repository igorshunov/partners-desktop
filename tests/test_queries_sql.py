"""db/queries.sql: скрипт выполняется целиком, транзакция даёт партнёра и одну первую доставку."""

from pathlib import Path

import psycopg
from psycopg.rows import dict_row

QUERIES_SQL = (Path(__file__).resolve().parent.parent / "db" / "queries.sql").read_text(
    encoding="utf-8"
)
TEST_INN = "7700000099"


def run_script(dsn):
    with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as connection:
        connection.execute(QUERIES_SQL)
        partner = connection.execute(
            "SELECT partner_id, name FROM partners WHERE inn = %s", (TEST_INN,)
        ).fetchone()
        deliveries = connection.execute(
            "SELECT COUNT(*) AS n FROM sales_history WHERE partner_id = %s",
            (partner["partner_id"],),
        ).fetchone()
    return partner, deliveries["n"]


def test_script_has_the_three_required_queries():
    code = "\n".join(line for line in QUERIES_SQL.splitlines() if not line.strip().startswith("--"))
    assert code.count("LEFT JOIN") == 1
    assert "COUNT(s.sale_id)" in code
    assert "BEGIN;" in code
    assert "COMMIT;" in code
    assert "ORDER BY p.name" in code
    assert "BETWEEN" in code
    assert code.count("SELECT p.partner_id,") == 1


def test_script_runs_and_creates_partner_with_first_delivery(demo_db):
    partner, deliveries = run_script(demo_db)
    assert partner["name"] == "Тестовый партнёр"
    assert deliveries == 1


def test_script_is_repeatable(demo_db):
    run_script(demo_db)
    partner, deliveries = run_script(demo_db)
    assert partner["name"] == "Тестовый партнёр"
    assert deliveries == 1
