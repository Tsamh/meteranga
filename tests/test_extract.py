import pytest
import requests
import responses
from responses import matchers

import extract

WEATHER_URL = f"{extract.BASE_URL}/weather"
FORECAST_URL = f"{extract.BASE_URL}/forecast"
KEY = "secret-key-123"


@pytest.fixture
def sleeps():
    return []


def fake_sleep(sleeps):
    return sleeps.append


@responses.activate
def test_fetch_current_weather_sends_expected_params(sleeps):
    responses.add(
        responses.GET,
        WEATHER_URL,
        json={"ok": True},
        match=[
            matchers.query_param_matcher(
                {"lat": "14.6937", "lon": "-17.44406", "appid": KEY,
                 "units": "metric", "lang": "fr"}
            )
        ],
    )
    result = extract.fetch_current_weather(14.6937, -17.44406, KEY, sleep=fake_sleep(sleeps))
    assert result == {"ok": True}
    assert sleeps == []


@responses.activate
def test_fetch_forecast_hits_forecast_endpoint(sleeps):
    responses.add(responses.GET, FORECAST_URL, json={"list": []})
    assert extract.fetch_forecast(1, 2, KEY, sleep=fake_sleep(sleeps)) == {"list": []}


@responses.activate
def test_retries_on_429_then_succeeds(sleeps):
    responses.add(responses.GET, WEATHER_URL, status=429)
    responses.add(responses.GET, WEATHER_URL, json={"ok": 1})
    assert extract.fetch_current_weather(1, 2, KEY, sleep=fake_sleep(sleeps)) == {"ok": 1}
    assert sleeps == [1]


@responses.activate
def test_gives_up_after_three_retries_on_5xx(sleeps):
    for _ in range(4):
        responses.add(responses.GET, WEATHER_URL, status=503)
    with pytest.raises(extract.ExtractError, match="HTTP 503"):
        extract.fetch_current_weather(1, 2, KEY, sleep=fake_sleep(sleeps))
    assert len(responses.calls) == 4
    assert sleeps == [1, 2, 4]


@responses.activate
def test_401_raises_invalid_key_without_retry(sleeps):
    responses.add(responses.GET, WEATHER_URL, status=401)
    with pytest.raises(extract.InvalidApiKeyError):
        extract.fetch_current_weather(1, 2, KEY, sleep=fake_sleep(sleeps))
    assert len(responses.calls) == 1
    assert sleeps == []


@responses.activate
def test_other_4xx_fails_without_retry(sleeps):
    responses.add(responses.GET, WEATHER_URL, status=404)
    with pytest.raises(extract.ExtractError, match="HTTP 404"):
        extract.fetch_current_weather(1, 2, KEY, sleep=fake_sleep(sleeps))
    assert len(responses.calls) == 1


@responses.activate
def test_network_error_retried_and_key_never_in_message(sleeps):
    for _ in range(4):
        responses.add(
            responses.GET,
            WEATHER_URL,
            body=requests.ConnectionError(f"boom {WEATHER_URL}?appid={KEY}"),
        )
    with pytest.raises(extract.ExtractError) as exc_info:
        extract.fetch_current_weather(1, 2, KEY, sleep=fake_sleep(sleeps))
    assert KEY not in str(exc_info.value)
    assert "ConnectionError" in str(exc_info.value)
    assert sleeps == [1, 2, 4]


@responses.activate
def test_invalid_json_raises_extract_error(sleeps):
    responses.get(WEATHER_URL, body="pas du json", status=200)
    with pytest.raises(extract.ExtractError, match="JSON invalide"):
        extract.fetch_current_weather(14.7, -17.4, KEY, sleep=fake_sleep(sleeps))
