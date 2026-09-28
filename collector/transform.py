"""Transformation des réponses OpenWeather en enregistrements prêts pour la base.

Fonctions pures : aucun appel réseau ni base de données.
"""
import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


def _ts(value) -> datetime | None:
    return datetime.fromtimestamp(value, tz=timezone.utc) if value is not None else None


def _float(value) -> float | None:
    return float(value) if value is not None else None


def _has_required(item: dict) -> bool:
    try:
        item["dt"], item["main"]["temp"], item["weather"][0]["id"]
    except (KeyError, IndexError, TypeError):
        return False
    return True


def transform_current(payload: dict) -> dict | None:
    if not _has_required(payload):
        logger.warning("Observation ignorée : champ obligatoire manquant (dt, main.temp ou weather)")
        return None
    main = payload["main"]
    wind = payload.get("wind", {})
    sys_ = payload.get("sys", {})
    return {
        "observed_at": _ts(payload["dt"]),
        "temp_c": float(main["temp"]),
        "feels_like_c": _float(main.get("feels_like")),
        "temp_min_c": _float(main.get("temp_min")),
        "temp_max_c": _float(main.get("temp_max")),
        "humidity_pct": main.get("humidity"),
        "pressure_hpa": main.get("pressure"),
        "wind_speed_ms": _float(wind.get("speed")),
        "wind_deg": wind.get("deg"),
        "clouds_pct": payload.get("clouds", {}).get("all"),
        "rain_1h_mm": float(payload.get("rain", {}).get("1h", 0)),
        "visibility_m": payload.get("visibility"),
        "condition_code": payload["weather"][0]["id"],
        "sunrise": _ts(sys_.get("sunrise")),
        "sunset": _ts(sys_.get("sunset")),
    }


def transform_forecast(payload: dict) -> list[dict]:
    records = []
    for item in payload.get("list", []):
        if not _has_required(item):
            logger.warning("Créneau de prévision ignoré : champ obligatoire manquant (dt=%s)", item.get("dt"))
            continue
        main = item["main"]
        wind = item.get("wind", {})
        records.append(
            {
                "forecast_for": _ts(item["dt"]),
                "temp_c": float(main["temp"]),
                "feels_like_c": _float(main.get("feels_like")),
                "humidity_pct": main.get("humidity"),
                "wind_speed_ms": _float(wind.get("speed")),
                "clouds_pct": item.get("clouds", {}).get("all"),
                "pop": _float(item.get("pop")),
                "rain_3h_mm": float(item.get("rain", {}).get("3h", 0)),
                "condition_code": item["weather"][0]["id"],
            }
        )
    return records


def extract_conditions(current_payload: dict, forecast_payload: dict) -> list[dict]:
    conditions: dict[int, dict] = {}
    for item in [current_payload, *forecast_payload.get("list", [])]:
        weather = item.get("weather") or []
        if not weather or "id" not in weather[0]:
            continue
        w = weather[0]
        conditions.setdefault(
            w["id"],
            {"code": w["id"], "main": w.get("main"), "description": w.get("description"), "icon": w.get("icon")},
        )
    return list(conditions.values())


def city_id(current_payload: dict) -> int | None:
    return current_payload.get("id")
