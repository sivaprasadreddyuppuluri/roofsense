import pytest

from roofsense.config import ConfigError, load_settings

BOTH_KEYS = {"GOOGLE_MAPS_API_KEY": "server", "GOOGLE_MAPS_BROWSER_KEY": "browser"}


def test_keys_are_read_from_environment():
    settings = load_settings(BOTH_KEYS)

    assert settings.google_maps_api_key == "server"
    assert settings.google_maps_browser_key == "browser"


@pytest.mark.parametrize("missing", ["GOOGLE_MAPS_API_KEY", "GOOGLE_MAPS_BROWSER_KEY"])
@pytest.mark.parametrize("value", [None, "  "])
def test_missing_key_raises_config_error_naming_it(missing, value):
    environ = dict(BOTH_KEYS)
    if value is None:
        del environ[missing]
    else:
        environ[missing] = value

    with pytest.raises(ConfigError, match=missing):
        load_settings(environ)


def test_database_defaults_to_a_local_sqlite_file():
    assert load_settings(BOTH_KEYS).database_url == "sqlite:///data/roofsense.db"


def test_database_url_is_read_from_environment():
    environ = {**BOTH_KEYS, "DATABASE_URL": " postgresql://db.example/roofsense "}

    assert load_settings(environ).database_url == "postgresql://db.example/roofsense"


def test_account_manager_password_is_read_from_environment():
    environ = {**BOTH_KEYS, "ACCOUNT_MANAGER_PASSWORD": "password"}

    assert load_settings(environ).manager_password == "password"


def test_account_manager_area_is_locked_without_a_password():
    assert load_settings(BOTH_KEYS).manager_password is None
    environ = {**BOTH_KEYS, "ACCOUNT_MANAGER_PASSWORD": "  "}
    assert load_settings(environ).manager_password is None
