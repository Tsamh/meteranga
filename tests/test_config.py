from pathlib import Path

import pytest

import config


def test_load_destinations_reads_repo_yaml():
    destinations = config.load_destinations(config.DEFAULT_DESTINATIONS_FILE)
    assert len(destinations) == 9
    dakar = destinations[0]
    assert dakar == config.Destination(
        name="Dakar", region="Dakar", latitude=14.6937, longitude=-17.44406
    )
    assert all(isinstance(d.latitude, float) for d in destinations)


def test_load_destinations_custom_file(tmp_path: Path):
    f = tmp_path / "d.yaml"
    f.write_text(
        "destinations:\n  - {name: Saly, region: Thiès, latitude: 14.4, longitude: -17}\n",
        encoding="utf-8",
    )
    assert config.load_destinations(f) == [
        config.Destination("Saly", "Thiès", 14.4, -17.0)
    ]


def test_load_settings_defaults():
    settings = config.load_settings({"OPENWEATHER_API_KEY": "abc"})
    assert settings.api_key == "abc"
    assert settings.collect_interval_min == 60
    assert settings.destinations_file == config.DEFAULT_DESTINATIONS_FILE
    assert "host=localhost" in settings.db_dsn
    assert "port=5432" in settings.db_dsn
    assert "dbname=meteranga" in settings.db_dsn


def test_load_settings_overrides():
    settings = config.load_settings(
        {
            "OPENWEATHER_API_KEY": "abc",
            "POSTGRES_HOST": "db",
            "POSTGRES_PORT": "6543",
            "POSTGRES_DB": "x",
            "POSTGRES_USER": "u",
            "POSTGRES_PASSWORD": "p",
            "COLLECT_INTERVAL_MIN": "15",
            "DESTINATIONS_FILE": "/config/destinations.yaml",
        }
    )
    assert settings.collect_interval_min == 15
    assert settings.destinations_file == Path("/config/destinations.yaml")
    assert "host=db" in settings.db_dsn and "port=6543" in settings.db_dsn
    assert "user=u" in settings.db_dsn and "dbname=x" in settings.db_dsn


@pytest.mark.parametrize("env", [{}, {"OPENWEATHER_API_KEY": "   "}])
def test_load_settings_requires_api_key(env):
    with pytest.raises(ValueError, match="OPENWEATHER_API_KEY"):
        config.load_settings(env)


@pytest.mark.parametrize("value", ["0", "-5", "abc", "1.5"])
def test_load_settings_rejects_bad_interval(value):
    env = {"OPENWEATHER_API_KEY": "k", "COLLECT_INTERVAL_MIN": value}
    with pytest.raises(ValueError, match="COLLECT_INTERVAL_MIN"):
        config.load_settings(env)


def test_load_destinations_malformed_yaml_gives_clear_error(tmp_path: Path):
    f = tmp_path / "d.yaml"
    f.write_text("destinations:\n  - name: Dakar\n", encoding="utf-8")
    with pytest.raises(ValueError, match="destinations"):
        config.load_destinations(f)
