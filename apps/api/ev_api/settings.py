from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Filled from env (compose passes values from .env); never hardcode credentials.
    database_url: str = "postgresql+psycopg://ev:ev@localhost:5432/ev"
    # Public origin of the web app; state-changing requests from any other Origin are rejected.
    app_origin: str = "http://localhost:3000"
    # Secure cookies need HTTPS; set COOKIE_SECURE=false only for plain-http local development.
    cookie_secure: bool = True

    # TeslaMate on the Raspberry Pi, read-only. Empty = integration off (worker idles).
    # DB URL uses the SELECT-only role, e.g. postgresql+psycopg://ev_reader:...@pi:5432/teslamate
    teslamate_db_url: str = ""
    teslamate_mqtt_host: str = ""
    teslamate_mqtt_port: int = 1883
    teslamate_mqtt_username: str = ""
    teslamate_mqtt_password: str = ""
    teslamate_import_interval_s: int = 3600
    teslamate_import_batch: int = 200
    live_flush_interval_s: int = 15
    # Live state older than this is shown with a stale warning.
    live_stale_after_s: int = 6 * 3600

    # Google Routes API key (restrict it to the Routes API). Empty = routing off (503).
    google_routes_api_key: str = ""

    # Open Charge Map (station data, synced by the worker). Empty key = no station sync.
    ocm_api_key: str = ""
    ocm_countries: str = "CZ"  # comma separated ISO codes swept each sync
    ocm_page_size: int = 200
    ocm_page_pause_s: float = 2.0
    station_sync_interval_s: int = 24 * 3600

    # Android worker (live availability from a provider app, specs/ANDROID-ARTEMIS.md).
    # Empty URL = off. A deterministic poll: the worker must not run an LLM agent per request.
    android_worker_url: str = ""
    android_worker_token: str = ""
    android_worker_interval_s: int = 600


settings = Settings()
