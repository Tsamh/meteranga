"""Chargement de la configuration : variables d'environnement + destinations.yaml."""
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml
from psycopg.conninfo import make_conninfo

DEFAULT_DESTINATIONS_FILE = (
    Path(__file__).resolve().parent.parent / "config" / "destinations.yaml"
)


@dataclass(frozen=True)
class Destination:
    name: str
    region: str
    latitude: float
    longitude: float


@dataclass(frozen=True)
class Settings:
    api_key: str
    db_dsn: str
    collect_interval_min: int
    destinations_file: Path


def load_destinations(path: str | Path) -> list[Destination]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    try:
        return [
            Destination(
                name=d["name"],
                region=d["region"],
                latitude=float(d["latitude"]),
                longitude=float(d["longitude"]),
            )
            for d in data["destinations"]
        ]
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(
            f"Fichier de destinations invalide ({path}) : chaque entrée doit avoir "
            f"name, region, latitude et longitude ({type(exc).__name__}: {exc})"
        ) from exc


def _positive_int(env: Mapping[str, str], name: str, default: str) -> int:
    raw = env.get(name, default).strip()
    try:
        value = int(raw)
    except ValueError:
        value = 0
    if value <= 0:
        raise ValueError(f"{name} doit être un entier strictement positif (reçu : {raw!r})")
    return value


def load_settings(env: Mapping[str, str] = os.environ) -> Settings:
    api_key = env.get("OPENWEATHER_API_KEY", "").strip()
    if not api_key:
        raise ValueError("OPENWEATHER_API_KEY manquante : renseigne-la dans .env")
    dsn = make_conninfo(
        host=env.get("POSTGRES_HOST", "localhost"),
        port=env.get("POSTGRES_PORT", "5432"),
        dbname=env.get("POSTGRES_DB", "meteranga"),
        user=env.get("POSTGRES_USER", "meteranga"),
        password=env.get("POSTGRES_PASSWORD", "meteranga"),
    )
    return Settings(
        api_key=api_key,
        db_dsn=dsn,
        collect_interval_min=_positive_int(env, "COLLECT_INTERVAL_MIN", "60"),
        destinations_file=Path(env.get("DESTINATIONS_FILE", DEFAULT_DESTINATIONS_FILE)),
    )
