from pathlib import Path

import pytest
from sense_hub.config import Settings, SettingsError


def test_defaults():
    s = Settings.from_env({})
    assert s.port == 8790 and s.stale_after == 300.0 and s.flush_interval == 60.0
    assert s.rooms_path == Path("rooms.toml")
    assert s.db_path == Path("~/.local/share/embodied-extensions/sense-hub.db").expanduser()


def test_empty_strings_mean_default():
    keys = ["SENSE_HUB_ROOMS", "SENSE_HUB_DATA_DIR", "SENSE_HUB_PORT",
            "SENSE_HUB_STALE_AFTER", "SENSE_HUB_FLUSH_INTERVAL"]
    assert Settings.from_env(dict.fromkeys(keys, "")) == Settings.from_env({})


def test_overrides(tmp_path):
    s = Settings.from_env({
        "SENSE_HUB_DATA_DIR": str(tmp_path), "SENSE_HUB_PORT": "9000",
        "SENSE_HUB_ROOMS": str(tmp_path / "r.toml"), "SENSE_HUB_STALE_AFTER": "60",
    })
    assert (s.port, s.stale_after, s.rooms_path) == (9000, 60.0, tmp_path / "r.toml")


@pytest.mark.parametrize(
    ("name", "value"),
    [("SENSE_HUB_FLUSH_INTERVAL", "0"), ("SENSE_HUB_STALE_AFTER", "-1"),
     ("SENSE_HUB_PORT", "abc"), ("SENSE_HUB_PORT", "70000"), ("SENSE_HUB_PORT", "80.5")],
)
def test_invalid_values(name, value):
    with pytest.raises(SettingsError, match=name):
        Settings.from_env({name: value})


def test_board_settings(tmp_path):
    from sense_hub.config import DEFAULT_BOARD_URL

    s = Settings.from_env({})
    assert s.board_token_dir is None and s.board_people == () and s.board_url == DEFAULT_BOARD_URL
    s = Settings.from_env({
        "SENSE_BOARD_URL": "http://127.0.0.1:9081/", "SENSE_BOARD_TOKEN_DIR": str(tmp_path),
        "SENSE_BOARD_PEOPLE": " human , ", "SENSE_BOARD_POLL_INTERVAL": "30",
    })
    assert s.board_url == "http://127.0.0.1:9081" and s.board_token_dir == tmp_path
    assert s.board_people == ("human",) and s.board_poll_interval == 30.0


@pytest.mark.parametrize(
    "env", [{"SENSE_BOARD_PEOPLE": "Ryo_1"}, {"SENSE_BOARD_POLL_INTERVAL": "1"}]
)
def test_board_settings_invalid(env):
    with pytest.raises(SettingsError):
        Settings.from_env(env)


def test_load_board_tokens(tmp_path):
    from sense_hub.config import load_board_tokens

    (tmp_path / "saki.token").write_text("tok-saki\n")
    (tmp_path / "akane.token").write_text("tok-akane")
    (tmp_path / "saki").write_text("password, not a token")
    assert load_board_tokens(tmp_path) == {"akane": "tok-akane", "saki": "tok-saki"}


@pytest.mark.parametrize(
    "files", [{}, {"saki.token": ""}, {"Saki_2.token": "t"}],
)
def test_load_board_tokens_invalid(tmp_path, files):
    from sense_hub.config import load_board_tokens

    for name, body in files.items():
        (tmp_path / name).write_text(body)
    with pytest.raises(SettingsError):
        load_board_tokens(tmp_path)
    with pytest.raises(SettingsError):
        load_board_tokens(tmp_path / "missing")


def test_weather_settings():
    s = Settings.from_env({})
    assert not s.weather_enabled
    s = Settings.from_env({
        "SENSE_WEATHER_OFFICE": "130000", "SENSE_WEATHER_AREA": "130010",
        "SENSE_WEATHER_POINT": "44132", "SENSE_WEATHER_STATION": "44132",
        "SENSE_WEATHER_OBSERVATION_INTERVAL": "900",
    })
    assert s.weather_enabled
    assert (s.weather_office, s.weather_area, s.weather_point, s.weather_station) == (
        "130000", "130010", "44132", "44132"
    )
    assert s.weather_observation_interval == 900.0 and s.weather_forecast_interval == 1800.0
    assert Settings.from_env({"SENSE_WEATHER_STATION": "44132"}).weather_enabled


@pytest.mark.parametrize(
    ("env", "name"),
    [
        ({"SENSE_WEATHER_OFFICE": "13"}, "SENSE_WEATHER_OFFICE"),
        ({"SENSE_WEATHER_STATION": "../../x"}, "SENSE_WEATHER_STATION"),
        ({"SENSE_WEATHER_OFFICE": "１３００００"}, "SENSE_WEATHER_OFFICE"),
        ({"SENSE_WEATHER_AREA": "130010"}, "SENSE_WEATHER_AREA"),
        ({"SENSE_WEATHER_OBSERVATION_INTERVAL": "60"}, "SENSE_WEATHER_OBSERVATION_INTERVAL"),
        ({"SENSE_WEATHER_FORECAST_INTERVAL": "60"}, "SENSE_WEATHER_FORECAST_INTERVAL"),
    ],
)
def test_invalid_weather_settings(env, name):
    with pytest.raises(SettingsError, match=name):
        Settings.from_env(env)
