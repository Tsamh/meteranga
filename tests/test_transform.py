import copy
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

import transform

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def weather():
    return json.loads((FIXTURES / "weather_dakar.json").read_text(encoding="utf-8"))


@pytest.fixture
def forecast():
    return json.loads((FIXTURES / "forecast_dakar.json").read_text(encoding="utf-8"))


def test_transform_current_full_record(weather):
    rec = transform.transform_current(weather)
    assert rec == {
        "observed_at": datetime(2025, 9, 28, 14, 0, tzinfo=timezone.utc),
        "temp_c": 29.4,
        "feels_like_c": 33.1,
        "temp_min_c": 29.4,
        "temp_max_c": 29.4,
        "humidity_pct": 70,
        "pressure_hpa": 1011,
        "wind_speed_ms": 5.14,
        "wind_deg": 300,
        "clouds_pct": 40,
        "rain_1h_mm": 0.0,
        "visibility_m": 10000,
        "condition_code": 802,
        "sunrise": datetime(2025, 9, 28, 7, 0, tzinfo=timezone.utc),
        "sunset": datetime(2025, 9, 28, 19, 6, tzinfo=timezone.utc),
    }


def test_transform_current_rain_and_missing_optionals(weather):
    weather["rain"] = {"1h": 2.5}
    del weather["visibility"]
    del weather["wind"]["deg"]
    rec = transform.transform_current(weather)
    assert rec["rain_1h_mm"] == 2.5
    assert rec["visibility_m"] is None
    assert rec["wind_deg"] is None


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p.pop("dt"),
        lambda p: p["main"].pop("temp"),
        lambda p: p.update(weather=[]),
    ],
)
def test_transform_current_skips_missing_required(weather, mutate, caplog):
    mutate(weather)
    assert transform.transform_current(weather) is None
    assert "ignorée" in caplog.text


def test_transform_forecast_records(forecast):
    recs = transform.transform_forecast(forecast)
    assert len(recs) == 2  # le 3e créneau n'a pas de main.temp
    first, second = recs
    assert first == {
        "forecast_for": datetime(2025, 9, 28, 15, 0, tzinfo=timezone.utc),
        "temp_c": 29.1,
        "feels_like_c": 32.6,
        "humidity_pct": 71,
        "wind_speed_ms": 5.3,
        "clouds_pct": 40,
        "pop": 0.0,
        "rain_3h_mm": 0.0,
        "condition_code": 802,
    }
    assert second["rain_3h_mm"] == 1.37
    assert second["pop"] == 0.62
    assert second["condition_code"] == 500


def test_transform_forecast_40_slots(forecast):
    template = forecast["list"][0]
    items = []
    for i in range(40):
        item = copy.deepcopy(template)
        item["dt"] = template["dt"] + i * 10800
        items.append(item)
    recs = transform.transform_forecast({"list": items})
    assert len(recs) == 40
    assert recs[-1]["forecast_for"] == datetime(2025, 10, 3, 12, 0, tzinfo=timezone.utc)


def test_transform_forecast_missing_pop_is_none(forecast):
    del forecast["list"][0]["pop"]
    assert transform.transform_forecast(forecast)[0]["pop"] is None


def test_extract_conditions_dedup_in_order(weather, forecast):
    conditions = transform.extract_conditions(weather, forecast)
    assert [c["code"] for c in conditions] == [802, 500, 800]
    assert conditions[1] == {
        "code": 500, "main": "Rain", "description": "légère pluie", "icon": "10n"
    }


def test_extract_conditions_ignores_items_without_weather(weather, forecast):
    weather["weather"] = []
    forecast["list"] = [{"dt": 1}]
    assert transform.extract_conditions(weather, forecast) == []


def test_city_id(weather):
    assert transform.city_id(weather) == 2253354
    assert transform.city_id({}) is None


def test_transform_current_tolerates_null_nested_objects(weather):
    weather["rain"] = None
    weather["wind"] = None
    weather["clouds"] = None
    weather["sys"] = None
    rec = transform.transform_current(weather)
    assert rec["rain_1h_mm"] == 0.0
    assert rec["wind_speed_ms"] is None
    assert rec["clouds_pct"] is None
    assert rec["sunrise"] is None


def test_transform_current_ignores_null_temperature(weather):
    weather["main"]["temp"] = None
    assert transform.transform_current(weather) is None


def test_transform_forecast_tolerates_null_rain(forecast):
    forecast["list"][0]["rain"] = None
    forecast["list"][0]["wind"] = None
    recs = transform.transform_forecast(forecast)
    assert recs[0]["rain_3h_mm"] == 0.0
    assert recs[0]["wind_speed_ms"] is None
