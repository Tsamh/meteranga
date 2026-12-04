# 🌤️ meteranga

> *Météo + Teranga* : la météo des destinations touristiques du Sénégal, collectée automatiquement et prête à l'emploi.

## Contexte métier

Une entreprise du secteur du tourisme veut automatiser la collecte des données météo de ses destinations au Sénégal pour affiner ses recommandations clients. Les données sont structurées dans PostgreSQL et exposées par des vues que les équipes mobiles peuvent interroger directement.

Destinations suivies : Dakar, Saint-Louis, Saly, Cap Skirring, Touba, Kaolack, Lompoul, Kédougou, Podor (modifiable dans `config/destinations.yaml`).

## Architecture

```mermaid
flowchart LR
    API[(OpenWeather API<br/>/weather + /forecast)] -->|JSON| E[extract.py<br/>requests + retries]
    E --> T[transform.py<br/>normalisation]
    T --> L[load.py<br/>psycopg - upserts]
    L --> DB[(PostgreSQL 16)]
    DB --> V[Vues<br/>v_latest_weather<br/>v_daily_forecast_summary]
    S[main.py<br/>schedule - toutes les heures] --> E
    subgraph Docker Compose
        E
        T
        L
        S
        DB
    end
```

Chaque collecte est tracée dans `collection_runs`. Chaque destination est chargée dans sa propre transaction, si bien qu'une ville en échec n'empêche pas les autres d'être chargées.

## Modèle de données

```mermaid
erDiagram
    destinations ||--o{ current_weather : "observée à"
    destinations ||--o{ forecasts : "prévue pour"
    weather_conditions ||--o{ current_weather : "condition"
    weather_conditions ||--o{ forecasts : "condition"
    collection_runs ||--o{ current_weather : "produit"
    collection_runs ||--o{ forecasts : "produit"

    destinations {
        int id PK
        text name UK
        text region
        numeric latitude
        numeric longitude
        int openweather_city_id
    }
    weather_conditions {
        int code PK
        text main
        text description
        text icon
    }
    current_weather {
        bigint id PK
        int destination_id FK
        timestamptz observed_at
        numeric temp_c
        smallint humidity_pct
        numeric rain_1h_mm
        int condition_code FK
        int run_id FK
    }
    forecasts {
        bigint id PK
        int destination_id FK
        timestamptz forecast_for
        timestamptz fetched_at
        numeric temp_c
        numeric pop
        numeric rain_3h_mm
        int condition_code FK
        int run_id FK
    }
    collection_runs {
        int id PK
        timestamptz started_at
        timestamptz finished_at
        text status
        int destinations_ok
        int destinations_failed
    }
```

Les prévisions sont historisées : chaque collecte ajoute sa version, avec une clé unique `(destination, créneau, fetched_at)`. On pourra donc mesurer plus tard la fiabilité des prévisions.

## Démarrage

Prérequis : Docker et une [clé API OpenWeather gratuite](https://home.openweathermap.org/api_keys).

```bash
cp .env.example .env          # puis renseigner OPENWEATHER_API_KEY
docker compose up -d --build  # Postgres + collecteur (collecte toutes les 60 min)
docker compose logs -f collector
```

Pour une seule collecte : `docker compose run --rm collector python main.py --once`

## Exemples de requêtes

```sql
-- Météo actuelle de chaque destination
SELECT destination, temp_c, condition_description, observed_at
FROM v_latest_weather ORDER BY temp_c DESC;

-- Où aller ce week-end sans pluie ?
SELECT destination, day, temp_max_c, max_pop, dominant_condition
FROM v_daily_forecast_summary
WHERE extract(isodow FROM day) IN (6, 7) AND max_pop < 0.3
ORDER BY temp_max_c DESC;

-- Santé du pipeline
SELECT id, started_at, status, destinations_ok, destinations_failed, error_message
FROM collection_runs ORDER BY id DESC LIMIT 10;
```

Connexion : `docker compose exec db psql -U meteranga -d meteranga`

## Tests

```bash
python -m venv .venv && source .venv/Scripts/activate   # Windows Git Bash
pip install -r requirements-dev.txt
docker compose up -d db          # pour les tests d'intégration
python -m pytest -v              # tests unitaires + intégration
python -m pytest -m "not integration"   # sans base de données
```

## Technologies

| Rôle | Choix |
|------|-------|
| Langage | Python 3.12 |
| Appels API | requests (retries avec backoff) |
| Base de données | PostgreSQL 16, SQL écrit à la main avec psycopg 3 |
| Planification | schedule |
| Conteneurs | Docker Compose (collecteur non-root + Postgres) |
| Tests | pytest, responses |
