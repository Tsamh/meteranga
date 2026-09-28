-- Schéma meteranga : météo des destinations touristiques du Sénégal.
-- Exécuté automatiquement par postgres au premier démarrage du volume.

CREATE TABLE destinations (
    id                  SERIAL PRIMARY KEY,
    name                TEXT NOT NULL UNIQUE,
    region              TEXT NOT NULL,
    latitude            NUMERIC(8,5) NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude           NUMERIC(8,5) NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    openweather_city_id INT
);

CREATE TABLE weather_conditions (
    code        INT PRIMARY KEY,
    main        TEXT,
    description TEXT,
    icon        TEXT
);

CREATE TABLE collection_runs (
    id                  SERIAL PRIMARY KEY,
    started_at          TIMESTAMPTZ NOT NULL,
    finished_at         TIMESTAMPTZ,
    status              TEXT NOT NULL CHECK (status IN ('running', 'success', 'partial', 'failed')),
    destinations_ok     INT NOT NULL DEFAULT 0,
    destinations_failed INT NOT NULL DEFAULT 0,
    error_message       TEXT
);

CREATE TABLE current_weather (
    id             BIGSERIAL PRIMARY KEY,
    destination_id INT NOT NULL REFERENCES destinations(id),
    observed_at    TIMESTAMPTZ NOT NULL,
    temp_c         NUMERIC(5,2) NOT NULL,
    feels_like_c   NUMERIC(5,2),
    temp_min_c     NUMERIC(5,2),
    temp_max_c     NUMERIC(5,2),
    humidity_pct   SMALLINT CHECK (humidity_pct BETWEEN 0 AND 100),
    pressure_hpa   SMALLINT,
    wind_speed_ms  NUMERIC(5,2),
    wind_deg       SMALLINT,
    clouds_pct     SMALLINT CHECK (clouds_pct BETWEEN 0 AND 100),
    rain_1h_mm     NUMERIC(6,2) NOT NULL DEFAULT 0,
    visibility_m   INT,
    condition_code INT NOT NULL REFERENCES weather_conditions(code),
    sunrise        TIMESTAMPTZ,
    sunset         TIMESTAMPTZ,
    run_id         INT NOT NULL REFERENCES collection_runs(id),
    ingested_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (destination_id, observed_at)
);

CREATE TABLE forecasts (
    id             BIGSERIAL PRIMARY KEY,
    destination_id INT NOT NULL REFERENCES destinations(id),
    forecast_for   TIMESTAMPTZ NOT NULL,
    fetched_at     TIMESTAMPTZ NOT NULL,
    temp_c         NUMERIC(5,2) NOT NULL,
    feels_like_c   NUMERIC(5,2),
    humidity_pct   SMALLINT CHECK (humidity_pct BETWEEN 0 AND 100),
    wind_speed_ms  NUMERIC(5,2),
    clouds_pct     SMALLINT CHECK (clouds_pct BETWEEN 0 AND 100),
    pop            NUMERIC(3,2) CHECK (pop BETWEEN 0 AND 1),
    rain_3h_mm     NUMERIC(6,2) NOT NULL DEFAULT 0,
    condition_code INT NOT NULL REFERENCES weather_conditions(code),
    run_id         INT NOT NULL REFERENCES collection_runs(id),
    UNIQUE (destination_id, forecast_for, fetched_at)
);

CREATE INDEX idx_current_weather_dest_time ON current_weather (destination_id, observed_at DESC);
CREATE INDEX idx_forecasts_dest_slot ON forecasts (destination_id, forecast_for);

-- Dernière observation connue par destination.
CREATE VIEW v_latest_weather AS
SELECT DISTINCT ON (cw.destination_id)
    cw.destination_id,
    d.name            AS destination,
    d.region,
    cw.observed_at,
    cw.temp_c,
    cw.feels_like_c,
    cw.humidity_pct,
    cw.wind_speed_ms,
    cw.clouds_pct,
    cw.rain_1h_mm,
    wc.main           AS condition,
    wc.description    AS condition_description,
    wc.icon
FROM current_weather cw
JOIN destinations d        ON d.id = cw.destination_id
JOIN weather_conditions wc ON wc.code = cw.condition_code
ORDER BY cw.destination_id, cw.observed_at DESC;

-- Prévision la plus récente pour chaque créneau futur.
CREATE VIEW v_latest_forecast AS
SELECT DISTINCT ON (f.destination_id, f.forecast_for)
    f.destination_id,
    d.name            AS destination,
    f.forecast_for,
    f.fetched_at,
    f.temp_c,
    f.feels_like_c,
    f.humidity_pct,
    f.wind_speed_ms,
    f.clouds_pct,
    f.pop,
    f.rain_3h_mm,
    f.condition_code,
    wc.description    AS condition_description
FROM forecasts f
JOIN destinations d        ON d.id = f.destination_id
JOIN weather_conditions wc ON wc.code = f.condition_code
WHERE f.forecast_for >= now()
ORDER BY f.destination_id, f.forecast_for, f.fetched_at DESC;

-- Résumé journalier par destination (heure de Dakar = UTC).
CREATE VIEW v_daily_forecast_summary AS
SELECT
    s.destination_id,
    s.destination,
    s.day,
    s.temp_min_c,
    s.temp_max_c,
    s.max_pop,
    s.total_rain_mm,
    s.dominant_condition_code,
    wc.description AS dominant_condition
FROM (
    SELECT
        destination_id,
        destination,
        (forecast_for AT TIME ZONE 'Africa/Dakar')::date      AS day,
        MIN(temp_c)                                           AS temp_min_c,
        MAX(temp_c)                                           AS temp_max_c,
        MAX(pop)                                              AS max_pop,
        SUM(rain_3h_mm)                                       AS total_rain_mm,
        MODE() WITHIN GROUP (ORDER BY condition_code)         AS dominant_condition_code
    FROM v_latest_forecast
    GROUP BY destination_id, destination, (forecast_for AT TIME ZONE 'Africa/Dakar')::date
) s
JOIN weather_conditions wc ON wc.code = s.dominant_condition_code;
