"""Point d'entrée du collector meteranga.

    python main.py --once   # une seule collecte
    python main.py          # collecte immédiate puis toutes les COLLECT_INTERVAL_MIN minutes
"""
import argparse
import logging
import sys
import time
from datetime import datetime, timezone

import schedule

import config
import extract
import load
import transform
from config import Destination, Settings

logger = logging.getLogger("meteranga")

PAUSE_BETWEEN_DESTINATIONS_S = 0.2


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def compute_status(ok: int, failed: int) -> str:
    if failed == 0:
        return "success"
    return "failed" if ok == 0 else "partial"


def run_collection(
    settings: Settings,
    conn,
    destinations: list[Destination],
    *,
    session=None,
    sleep=time.sleep,
    now=_utcnow,
) -> str:
    started_at = now()
    run_id = load.start_run(conn, started_at)
    try:
        return _collect(settings, conn, destinations, run_id, started_at, session, sleep, now)
    except Exception as exc:
        try:
            load.finish_run(
                conn, run_id, status="failed", destinations_ok=0, destinations_failed=0,
                finished_at=now(), error_message=f"Erreur inattendue : {type(exc).__name__}",
            )
        except Exception as finish_exc:
            logger.error("Run %s : clôture impossible (%s)", run_id, type(finish_exc).__name__)
        raise


def _collect(settings, conn, destinations, run_id, started_at, session, sleep, now) -> str:
    ids = load.upsert_destinations(conn, destinations)
    logger.info("Run %s : collecte de %d destinations", run_id, len(destinations))
    ok, errors = 0, []

    try:
        for i, dest in enumerate(destinations):
            if i:
                sleep(PAUSE_BETWEEN_DESTINATIONS_S)
            try:
                current_payload = extract.fetch_current_weather(
                    dest.latitude, dest.longitude, settings.api_key, session=session, sleep=sleep
                )
                forecast_payload = extract.fetch_forecast(
                    dest.latitude, dest.longitude, settings.api_key, session=session, sleep=sleep
                )
                forecasts = transform.transform_forecast(forecast_payload)
                load.load_destination_data(
                    conn,
                    destination_id=ids[dest.name],
                    run_id=run_id,
                    fetched_at=started_at,
                    city_id=transform.city_id(current_payload),
                    conditions=transform.extract_conditions(current_payload, forecast_payload),
                    current=transform.transform_current(current_payload),
                    forecasts=forecasts,
                )
            except extract.InvalidApiKeyError:
                raise
            except Exception as exc:
                errors.append(f"{dest.name}: {exc}")
                logger.error("%s : échec (%s)", dest.name, exc)
            else:
                ok += 1
                logger.info("%s : OK (%d créneaux de prévision)", dest.name, len(forecasts))
    except extract.InvalidApiKeyError as exc:
        logger.error("Run %s interrompu : %s", run_id, exc)
        load.finish_run(
            conn, run_id, status="failed", destinations_ok=ok, destinations_failed=len(errors),
            finished_at=now(), error_message=str(exc),
        )
        return "failed"

    status = compute_status(ok, len(errors))
    load.finish_run(
        conn, run_id, status=status, destinations_ok=ok, destinations_failed=len(errors),
        finished_at=now(), error_message="; ".join(errors) or None,
    )
    logger.info("Run %s terminé : %s (%d OK, %d en échec)", run_id, status, ok, len(errors))
    return status


def collect_once(settings: Settings, destinations: list[Destination]) -> str:
    """Une collecte sur une connexion neuve ; ne lève jamais, renvoie "failed" en cas d'erreur."""
    try:
        with load.connect(settings.db_dsn) as conn:
            return run_collection(settings, conn, destinations)
    except Exception as exc:
        logger.error("Collecte interrompue : %s (%s)", type(exc).__name__, exc)
        return "failed"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Collecteur météo meteranga")
    parser.add_argument("--once", action="store_true", help="une seule collecte puis sortie")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s - %(message)s", stream=sys.stdout
    )
    settings = config.load_settings()
    destinations = config.load_destinations(settings.destinations_file)

    if args.once:
        return 0 if collect_once(settings, destinations) != "failed" else 1
    collect_once(settings, destinations)
    logger.info("Prochaine collecte dans %d min", settings.collect_interval_min)
    schedule.every(settings.collect_interval_min).minutes.do(collect_once, settings, destinations)
    while True:
        schedule.run_pending()
        time.sleep(30)


if __name__ == "__main__":
    raise SystemExit(main())
