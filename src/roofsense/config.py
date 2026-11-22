"""Application settings, read from environment variables (populated from .env by the app)."""

import os
from collections.abc import Mapping
from dataclasses import dataclass

# Local file under data/ (gitignored). Any SQLAlchemy URL works, e.g. PostgreSQL.
DEFAULT_DATABASE_URL = "sqlite:///data/roofsense.db"


class ConfigError(Exception):
    """A required setting is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    # Server-side only: Geocoding and Solar. Never sent to the browser.
    google_maps_api_key: str
    # Visible in the browser (the map); restricted to Maps JavaScript API + our website.
    google_maps_browser_key: str
    # Where enquiries are saved. May contain a password: never log or show it.
    database_url: str = DEFAULT_DATABASE_URL
    # Opens the account manager area. None: the area stays locked.
    manager_password: str | None = None


def load_settings(environ: Mapping[str, str] = os.environ) -> Settings:
    return Settings(
        google_maps_api_key=_required(environ, "GOOGLE_MAPS_API_KEY"),
        google_maps_browser_key=_required(environ, "GOOGLE_MAPS_BROWSER_KEY"),
        database_url=environ.get("DATABASE_URL", "").strip() or DEFAULT_DATABASE_URL,
        manager_password=environ.get("ACCOUNT_MANAGER_PASSWORD", "").strip() or None,
    )


def _required(environ: Mapping[str, str], name: str) -> str:
    value = environ.get(name, "").strip()
    if not value:
        raise ConfigError(
            f"{name} is not set. Copy .env.example to .env and add your keys."
        )
    return value
