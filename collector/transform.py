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


def _obj(item: dict, key: str) -> dict:
    """Renvoie un sous-objet JSON, ou {} s'il est absent ou vaut null."""
    value = item.get(key)
    return value if isinstance(value, dict) else {}


def _has_required(item: dict) -> bool:
    try:
        values = (item["dt"], item["main"]["temp"], item["weather"][0]["id"])
    except (KeyError, IndexError, TypeError):
        return False
    return all(v is not None for v in values)


def transform_current(payload: dict) -> dict | None:
    if not _has_required(payload):
        logger.warning("Observation ignorée : champ obligatoire manquant (dt, main.temp ou weather)")
        return None
    main = payload["main"]
    wind = _obj(payload, "wind")
    sys_ = _obj(payload, "sys")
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
        "clouds_pct": _obj(payload, "clouds").get("all"),
        "rain_1h_mm": float(_obj(payload, "rain").get("1h") or 0),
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
        wind = _obj(item, "wind")
        records.append(
            {
                "forecast_for": _ts(item["dt"]),
                "temp_c": float(main["temp"]),
                "feels_like_c": _float(main.get("feels_like")),
                "humidity_pct": main.get("humidity"),
                "wind_speed_ms": _float(wind.get("speed")),
                "clouds_pct": _obj(item, "clouds").get("all"),
                "pop": _float(item.get("pop")),
                "rain_3h_mm": float(_obj(item, "rain").get("3h") or 0),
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
