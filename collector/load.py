"""Chargement dans PostgreSQL : SQL écrit à la main, upserts idempotents."""
from datetime import datetime

import psycopg

from config import Destination

UPSERT_DESTINATION = """
    INSERT INTO destinations (name, region, latitude, longitude)
    VALUES (%(name)s, %(region)s, %(latitude)s, %(longitude)s)
    ON CONFLICT (name) DO UPDATE
       SET region = EXCLUDED.region,
           latitude = EXCLUDED.latitude,
           longitude = EXCLUDED.longitude
    RETURNING id
"""

UPSERT_CONDITION = """
    INSERT INTO weather_conditions (code, main, description, icon)
    VALUES (%(code)s, %(main)s, %(description)s, %(icon)s)
    ON CONFLICT (code) DO UPDATE
       SET main = EXCLUDED.main,
           description = EXCLUDED.description,
           icon = EXCLUDED.icon
"""

INSERT_CURRENT = """
    INSERT INTO current_weather (
        destination_id, observed_at, temp_c, feels_like_c, temp_min_c, temp_max_c,
        humidity_pct, pressure_hpa, wind_speed_ms, wind_deg, clouds_pct, rain_1h_mm,
        visibility_m, condition_code, sunrise, sunset, run_id
    ) VALUES (
        %(destination_id)s, %(observed_at)s, %(temp_c)s, %(feels_like_c)s, %(temp_min_c)s, %(temp_max_c)s,
        %(humidity_pct)s, %(pressure_hpa)s, %(wind_speed_ms)s, %(wind_deg)s, %(clouds_pct)s, %(rain_1h_mm)s,
        %(visibility_m)s, %(condition_code)s, %(sunrise)s, %(sunset)s, %(run_id)s
    )
    ON CONFLICT (destination_id, observed_at) DO NOTHING
"""

INSERT_FORECAST = """
    INSERT INTO forecasts (
        destination_id, forecast_for, fetched_at, temp_c, feels_like_c, humidity_pct,
        wind_speed_ms, clouds_pct, pop, rain_3h_mm, condition_code, run_id
    ) VALUES (
        %(destination_id)s, %(forecast_for)s, %(fetched_at)s, %(temp_c)s, %(feels_like_c)s, %(humidity_pct)s,
        %(wind_speed_ms)s, %(clouds_pct)s, %(pop)s, %(rain_3h_mm)s, %(condition_code)s, %(run_id)s
    )
    ON CONFLICT (destination_id, forecast_for, fetched_at) DO NOTHING
"""


def connect(dsn: str) -> psycopg.Connection:
    return psycopg.connect(dsn, autocommit=True)


def start_run(conn: psycopg.Connection, started_at: datetime) -> int:
    return conn.execute(
        "INSERT INTO collection_runs (started_at, status) VALUES (%s, 'running') RETURNING id",
        (started_at,),
    ).fetchone()[0]


def finish_run(
    conn: psycopg.Connection,
    run_id: int,
    *,
    status: str,
    destinations_ok: int,
    destinations_failed: int,
    finished_at: datetime,
    error_message: str | None = None,
) -> None:
    conn.execute(
        """
        UPDATE collection_runs
           SET finished_at = %s, status = %s, destinations_ok = %s,
               destinations_failed = %s, error_message = %s
         WHERE id = %s
        """,
        (finished_at, status, destinations_ok, destinations_failed, error_message, run_id),
    )


def upsert_destinations(conn: psycopg.Connection, destinations: list[Destination]) -> dict[str, int]:
    ids = {}
    with conn.transaction():
        for d in destinations:
            row = conn.execute(
                UPSERT_DESTINATION,
                {"name": d.name, "region": d.region, "latitude": d.latitude, "longitude": d.longitude},
            ).fetchone()
            ids[d.name] = row[0]
    return ids


def load_destination_data(
    conn: psycopg.Connection,
    *,
    destination_id: int,
    run_id: int,
    fetched_at: datetime,
    city_id: int | None,
    conditions: list[dict],
    current: dict | None,
    forecasts: list[dict],
) -> None:
    """Charge toutes les données d'une destination dans une seule transaction."""
    with conn.transaction(), conn.cursor() as cur:
        if city_id is not None:
            cur.execute(
                "UPDATE destinations SET openweather_city_id = %s WHERE id = %s",
                (city_id, destination_id),
            )
        if conditions:
            cur.executemany(UPSERT_CONDITION, conditions)
        if current is not None:
            cur.execute(INSERT_CURRENT, {**current, "destination_id": destination_id, "run_id": run_id})
        if forecasts:
            cur.executemany(
                INSERT_FORECAST,
                [
                    {**f, "destination_id": destination_id, "run_id": run_id, "fetched_at": fetched_at}
                    for f in forecasts
                ],
            )
