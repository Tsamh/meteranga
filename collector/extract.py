"""Appels HTTP à l'API OpenWeather (offre gratuite)."""
import logging
import time

import requests

logger = logging.getLogger(__name__)

BASE_URL = "https://api.openweathermap.org/data/2.5"
TIMEOUT_S = 10
BACKOFF_S = (1, 2, 4)  # une attente avant chacune des 3 nouvelles tentatives


class InvalidApiKeyError(Exception):
    """La clé API est refusée (HTTP 401) : inutile de réessayer."""


class ExtractError(Exception):
    """L'appel a échoué pour une destination."""


def _get(endpoint: str, lat: float, lon: float, api_key: str, session, sleep) -> dict:
    http = session or requests
    url = f"{BASE_URL}/{endpoint}"
    params = {"lat": lat, "lon": lon, "appid": api_key, "units": "metric", "lang": "fr"}
    last_error = ""
    for attempt in range(len(BACKOFF_S) + 1):
        try:
            resp = http.get(url, params=params, timeout=TIMEOUT_S)
        except requests.RequestException as exc:
            # Pas str(exc) : le message peut contenir l'URL avec la clé API.
            last_error = f"erreur réseau ({type(exc).__name__})"
        else:
            if resp.status_code == 200:
                try:
                    return resp.json()
                except ValueError as exc:
                    raise ExtractError(f"/{endpoint} : réponse JSON invalide") from exc
            if resp.status_code == 401:
                raise InvalidApiKeyError("Clé API OpenWeather refusée (HTTP 401)")
            if resp.status_code != 429 and resp.status_code < 500:
                raise ExtractError(f"/{endpoint} : HTTP {resp.status_code}")
            last_error = f"HTTP {resp.status_code}"
        if attempt < len(BACKOFF_S):
            wait = BACKOFF_S[attempt]
            logger.warning(
                "/%s (lat=%s, lon=%s) : %s, nouvelle tentative dans %ss",
                endpoint, lat, lon, last_error, wait,
            )
            sleep(wait)
    raise ExtractError(f"/{endpoint} : échec après {len(BACKOFF_S) + 1} appels ({last_error})")


def fetch_current_weather(lat: float, lon: float, api_key: str, *, session=None, sleep=time.sleep) -> dict:
    return _get("weather", lat, lon, api_key, session, sleep)


def fetch_forecast(lat: float, lon: float, api_key: str, *, session=None, sleep=time.sleep) -> dict:
    return _get("forecast", lat, lon, api_key, session, sleep)
