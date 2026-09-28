import os
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

INIT_SQL = Path(__file__).resolve().parent.parent / "db" / "init.sql"
TEST_DB = "meteranga_test"


def _dsn(dbname: str) -> str:
    return make_conninfo(
        host=os.environ.get("POSTGRES_HOST", "localhost"),
        port=os.environ.get("POSTGRES_PORT", "5432"),
        user=os.environ.get("POSTGRES_USER", "meteranga"),
        password=os.environ.get("POSTGRES_PASSWORD", "meteranga"),
        dbname=dbname,
        connect_timeout=3,
    )


@pytest.fixture(scope="session")
def test_db_dsn():
    try:
        admin = psycopg.connect(_dsn("postgres"), autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("PostgreSQL injoignable : lance `docker compose up -d db`")
    admin.execute(f"DROP DATABASE IF EXISTS {TEST_DB}")
    admin.execute(f"CREATE DATABASE {TEST_DB}")
    dsn = _dsn(TEST_DB)
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(INIT_SQL.read_text(encoding="utf-8"))
    yield dsn
    admin.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
    admin.close()


@pytest.fixture
def db(test_db_dsn):
    import load

    conn = load.connect(test_db_dsn)
    conn.execute(
        "TRUNCATE forecasts, current_weather, collection_runs, weather_conditions, destinations "
        "RESTART IDENTITY CASCADE"
    )
    yield conn
    conn.close()
