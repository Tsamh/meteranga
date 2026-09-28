import contextlib
from datetime import datetime, timezone
from pathlib import Path

import pytest

import config
import extract
import load
import main
from config import Destination, Settings

SETTINGS = Settings(api_key="k", db_dsn="", collect_interval_min=60, destinations_file=Path("x"))
DESTS = [
    Destination("Dakar", "Dakar", 14.69, -17.44),
    Destination("Saly", "Thiès", 14.44, -17.01),
    Destination("Podor", "Saint-Louis", 16.65, -14.95),
]
NOW = datetime(2026, 9, 28, 12, 0, tzinfo=timezone.utc)
WEATHER = {"id": 1, "dt": 1759068000, "main": {"temp": 30}, "weather": [{"id": 800}]}
FORECAST = {"list": [{"dt": 1759071600, "main": {"temp": 29}, "weather": [{"id": 800}]}]}


@pytest.mark.parametrize(
    "ok,failed,expected",
    [(3, 0, "success"), (2, 1, "partial"), (0, 3, "failed"), (0, 0, "success")],
)
def test_compute_status(ok, failed, expected):
    assert main.compute_status(ok, failed) == expected


@pytest.fixture
def fake_load(monkeypatch):
    calls = {"loaded": [], "finished": None}
    monkeypatch.setattr(load, "start_run", lambda conn, started_at: 42)
    monkeypatch.setattr(
        load, "upsert_destinations", lambda conn, dests: {d.name: i + 1 for i, d in enumerate(dests)}
    )
    monkeypatch.setattr(load, "load_destination_data", lambda conn, **kw: calls["loaded"].append(kw))
    monkeypatch.setattr(load, "finish_run", lambda conn, run_id, **kw: calls.update(finished={"run_id": run_id, **kw}))
    return calls


def _patch_extract(monkeypatch, weather_fn, forecast_fn):
    monkeypatch.setattr(extract, "fetch_current_weather", weather_fn)
    monkeypatch.setattr(extract, "fetch_forecast", forecast_fn)


def test_run_collection_success(monkeypatch, fake_load):
    _patch_extract(monkeypatch, lambda *a, **k: WEATHER, lambda *a, **k: FORECAST)
    sleeps = []
    status = main.run_collection(SETTINGS, None, DESTS, sleep=sleeps.append, now=lambda: NOW)
    assert status == "success"
    assert len(fake_load["loaded"]) == 3
    first = fake_load["loaded"][0]
    assert first["destination_id"] == 1
    assert first["run_id"] == 42
    assert first["fetched_at"] == NOW
    assert first["city_id"] == 1
    assert first["current"]["temp_c"] == 30.0
    assert len(first["forecasts"]) == 1
    assert [c["code"] for c in first["conditions"]] == [800]
    assert sleeps == [0.2, 0.2]  # pause entre destinations, pas avant la première
    assert fake_load["finished"] == {
        "run_id": 42, "status": "success", "destinations_ok": 3,
        "destinations_failed": 0, "finished_at": NOW, "error_message": None,
    }


def test_run_collection_partial_isolates_failures(monkeypatch, fake_load):
    def weather(lat, lon, api_key, **kwargs):
        if lat == 14.44:
            raise extract.ExtractError("/weather : HTTP 503")
        return WEATHER

    _patch_extract(monkeypatch, weather, lambda *a, **k: FORECAST)
    status = main.run_collection(SETTINGS, None, DESTS, sleep=lambda s: None, now=lambda: NOW)
    assert status == "partial"
    assert len(fake_load["loaded"]) == 2
    assert fake_load["finished"]["destinations_ok"] == 2
    assert fake_load["finished"]["destinations_failed"] == 1
    assert fake_load["finished"]["error_message"] == "Saly: /weather : HTTP 503"


def test_run_collection_invalid_key_stops_run(monkeypatch, fake_load):
    def weather(*a, **k):
        raise extract.InvalidApiKeyError("Clé API OpenWeather refusée (HTTP 401)")

    _patch_extract(monkeypatch, weather, lambda *a, **k: FORECAST)
    status = main.run_collection(SETTINGS, None, DESTS, sleep=lambda s: None, now=lambda: NOW)
    assert status == "failed"
    assert fake_load["loaded"] == []
    assert fake_load["finished"]["status"] == "failed"
    assert "401" in fake_load["finished"]["error_message"]


def test_run_collection_db_error_counts_as_failure(monkeypatch, fake_load):
    _patch_extract(monkeypatch, lambda *a, **k: WEATHER, lambda *a, **k: FORECAST)

    def boom(conn, **kw):
        raise RuntimeError("contrainte violée")

    monkeypatch.setattr(load, "load_destination_data", boom)
    status = main.run_collection(SETTINGS, None, DESTS, sleep=lambda s: None, now=lambda: NOW)
    assert status == "failed"
    assert fake_load["finished"]["destinations_failed"] == 3


def test_run_collection_unexpected_error_closes_run_as_failed(monkeypatch, fake_load):
    def boom(conn, dests):
        raise RuntimeError("connexion perdue")

    monkeypatch.setattr(load, "upsert_destinations", boom)
    with pytest.raises(RuntimeError):
        main.run_collection(SETTINGS, None, DESTS, sleep=lambda s: None, now=lambda: NOW)
    assert fake_load["finished"]["status"] == "failed"
    assert fake_load["finished"]["error_message"] == "Erreur inattendue : RuntimeError"


def test_collect_once_returns_failed_when_connect_raises(monkeypatch):
    def boom(dsn):
        raise RuntimeError("base injoignable")

    monkeypatch.setattr(load, "connect", boom)
    assert main.collect_once(SETTINGS, DESTS) == "failed"


def test_collect_once_returns_run_status(monkeypatch):
    monkeypatch.setattr(load, "connect", lambda dsn: contextlib.nullcontext(object()))
    monkeypatch.setattr(main, "run_collection", lambda settings, conn, dests: "partial")
    assert main.collect_once(SETTINGS, DESTS) == "partial"


@pytest.mark.parametrize("status,code", [("success", 0), ("partial", 0), ("failed", 1)])
def test_main_once_exit_code(monkeypatch, status, code):
    monkeypatch.setattr(config, "load_settings", lambda: SETTINGS)
    monkeypatch.setattr(config, "load_destinations", lambda path: [])
    monkeypatch.setattr(main, "collect_once", lambda settings, dests: status)
    assert main.main(["--once"]) == code
