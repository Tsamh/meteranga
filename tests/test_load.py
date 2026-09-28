from datetime import datetime, timedelta, timezone
from decimal import Decimal

import psycopg
import pytest

import load
from config import Destination

pytestmark = pytest.mark.integration

DAKAR = Destination("Dakar", "Dakar", 14.6937, -17.44406)
SALY = Destination("Saly", "Thiès", 14.4493, -17.0185)
CLEAR = {"code": 800, "main": "Clear", "description": "ciel dégagé", "icon": "01d"}
RAIN = {"code": 500, "main": "Rain", "description": "légère pluie", "icon": "10d"}


def _tomorrow_at(hour: int) -> datetime:
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return today + timedelta(days=1, hours=hour)


def _current(observed_at, **overrides):
    rec = {
        "observed_at": observed_at, "temp_c": 29.4, "feels_like_c": 33.1,
        "temp_min_c": 29.0, "temp_max_c": 30.0, "humidity_pct": 70,
        "pressure_hpa": 1011, "wind_speed_ms": 5.1, "wind_deg": 300,
        "clouds_pct": 40, "rain_1h_mm": 0.0, "visibility_m": 10000,
        "condition_code": 800, "sunrise": None, "sunset": None,
    }
    rec.update(overrides)
    return rec


def _forecast(forecast_for, temp_c=28.0, code=800, pop=0.1, rain=0.0):
    return {
        "forecast_for": forecast_for, "temp_c": temp_c, "feels_like_c": temp_c + 2,
        "humidity_pct": 70, "wind_speed_ms": 4.0, "clouds_pct": 20,
        "pop": pop, "rain_3h_mm": rain, "condition_code": code,
    }


def _count(conn, table):
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def _setup(db):
    ids = load.upsert_destinations(db, [DAKAR, SALY])
    run_id = load.start_run(db, datetime.now(timezone.utc))
    return ids, run_id


def test_upsert_destinations_is_idempotent_and_updates(db):
    ids = load.upsert_destinations(db, [DAKAR, SALY])
    assert set(ids) == {"Dakar", "Saly"}
    moved = Destination("Dakar", "Dakar", 14.7, -17.4)
    ids2 = load.upsert_destinations(db, [moved])
    assert ids2["Dakar"] == ids["Dakar"]
    assert _count(db, "destinations") == 2
    lat = db.execute("SELECT latitude FROM destinations WHERE name='Dakar'").fetchone()[0]
    assert lat == Decimal("14.70000")


def test_start_and_finish_run(db):
    started = datetime.now(timezone.utc)
    run_id = load.start_run(db, started)
    assert db.execute("SELECT status FROM collection_runs WHERE id=%s", (run_id,)).fetchone()[0] == "running"
    load.finish_run(db, run_id, status="partial", destinations_ok=8, destinations_failed=1,
                    finished_at=started + timedelta(seconds=5), error_message="Podor: HTTP 503")
    row = db.execute(
        "SELECT status, destinations_ok, destinations_failed, error_message, finished_at "
        "FROM collection_runs WHERE id=%s", (run_id,)
    ).fetchone()
    assert row == ("partial", 8, 1, "Podor: HTTP 503", started + timedelta(seconds=5))


def test_load_destination_data_is_idempotent(db):
    ids, run_id = _setup(db)
    fetched_at = datetime.now(timezone.utc)
    kwargs = dict(
        destination_id=ids["Dakar"], run_id=run_id, fetched_at=fetched_at, city_id=2253354,
        conditions=[CLEAR, RAIN],
        current=_current(fetched_at - timedelta(minutes=10)),
        forecasts=[_forecast(_tomorrow_at(12)), _forecast(_tomorrow_at(15), code=500)],
    )
    load.load_destination_data(db, **kwargs)
    load.load_destination_data(db, **kwargs)
    assert _count(db, "current_weather") == 1
    assert _count(db, "forecasts") == 2
    assert _count(db, "weather_conditions") == 2
    city = db.execute("SELECT openweather_city_id FROM destinations WHERE id=%s", (ids["Dakar"],)).fetchone()[0]
    assert city == 2253354


def test_load_destination_data_without_current(db):
    ids, run_id = _setup(db)
    load.load_destination_data(
        db, destination_id=ids["Saly"], run_id=run_id, fetched_at=datetime.now(timezone.utc),
        city_id=None, conditions=[CLEAR], current=None, forecasts=[_forecast(_tomorrow_at(12))],
    )
    assert _count(db, "current_weather") == 0
    assert _count(db, "forecasts") == 1


def test_check_violation_rolls_back_whole_destination(db):
    ids, run_id = _setup(db)
    now = datetime.now(timezone.utc)
    with pytest.raises(psycopg.errors.CheckViolation):
        load.load_destination_data(
            db, destination_id=ids["Dakar"], run_id=run_id, fetched_at=now, city_id=1,
            conditions=[CLEAR], current=_current(now),
            forecasts=[_forecast(_tomorrow_at(12), pop=1.5)],
        )
    assert _count(db, "current_weather") == 0
    assert _count(db, "weather_conditions") == 0
    # la connexion reste utilisable après l'échec
    assert _count(db, "destinations") == 2


def test_views_return_latest_values(db):
    ids, run_id = _setup(db)
    t1 = datetime.now(timezone.utc) - timedelta(hours=1)
    t2 = datetime.now(timezone.utc)
    base = dict(destination_id=ids["Dakar"], run_id=run_id, city_id=None, conditions=[CLEAR, RAIN])
    load.load_destination_data(
        db, **base, fetched_at=t1, current=_current(t1, temp_c=27.0),
        forecasts=[_forecast(_tomorrow_at(12), temp_c=20.0)],
    )
    load.load_destination_data(
        db, **base, fetched_at=t2, current=_current(t2, temp_c=31.0),
        forecasts=[
            _forecast(_tomorrow_at(12), temp_c=25.0, code=500, pop=0.4, rain=1.0),
            _forecast(_tomorrow_at(15), temp_c=31.0, code=500, pop=0.7, rain=2.5),
            _forecast(_tomorrow_at(18), temp_c=28.0, code=800, pop=0.1),
        ],
    )

    latest = db.execute("SELECT destination, temp_c, condition_description FROM v_latest_weather").fetchall()
    assert latest == [("Dakar", Decimal("31.00"), "ciel dégagé")]

    slot = db.execute(
        "SELECT temp_c, fetched_at FROM v_latest_forecast WHERE forecast_for = %s", (_tomorrow_at(12),)
    ).fetchone()
    assert slot == (Decimal("25.00"), t2)

    summary = db.execute(
        "SELECT destination, day, temp_min_c, temp_max_c, max_pop, total_rain_mm, dominant_condition "
        "FROM v_daily_forecast_summary"
    ).fetchall()
    assert summary == [
        ("Dakar", _tomorrow_at(0).date(), Decimal("25.00"), Decimal("31.00"),
         Decimal("0.70"), Decimal("3.50"), "légère pluie"),
    ]
