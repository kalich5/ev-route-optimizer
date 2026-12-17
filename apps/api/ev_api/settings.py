from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Filled from env (compose passes values from .env); never hardcode credentials.
    database_url: str = "postgresql+psycopg://ev:ev@localhost:5432/ev"
    # Public origin of the web app; state-changing requests from any other Origin are rejected.
    app_origin: str = "http://localhost:3000"
    # Secure cookies need HTTPS; set COOKIE_SECURE=false only for plain-http local development.
    cookie_secure: bool = True


settings = Settings()
