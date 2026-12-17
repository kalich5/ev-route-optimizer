"""Tests run the real Alembic migrations against SQLite in memory by default.

Set TEST_DATABASE_URL to a throwaway PostgreSQL database to run the same tests there
(it is migrated up and back down to base).
"""

import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from ev_api.db import get_db
from ev_api.main import app
from ev_api.modules.users import service
from ev_api.modules.users.models import Role, User
from ev_api.settings import settings

API_DIR = Path(__file__).resolve().parents[1]
PASSWORD = "correct horse battery"


def _alembic(engine: Engine, revision: str, upgrade: bool) -> None:
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "migrations"))
    with engine.begin() as connection:
        cfg.attributes["connection"] = connection
        (command.upgrade if upgrade else command.downgrade)(cfg, revision)


@pytest.fixture
def engine() -> Iterator[Engine]:
    url = os.environ.get("TEST_DATABASE_URL", "sqlite://")
    if url.startswith("sqlite"):
        eng = create_engine(url, poolclass=StaticPool, connect_args={"check_same_thread": False})
        # SQLite ignores ON DELETE CASCADE unless foreign keys are switched on per connection.
        event.listen(eng, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
    else:
        eng = create_engine(url)
    _alembic(eng, "head", upgrade=True)
    yield eng
    if not url.startswith("sqlite"):
        _alembic(eng, "base", upgrade=False)
    eng.dispose()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    with Session(engine, expire_on_commit=False) as session:
        yield session


@pytest.fixture(autouse=True)
def _reset_login_lockout() -> Iterator[None]:
    service._failed_logins.clear()
    yield
    service._failed_logins.clear()


@pytest.fixture
def client_factory(engine: Engine) -> Iterator[Callable[[], TestClient]]:
    def override_db() -> Iterator[Session]:
        with Session(engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    # https base URL: the session cookie is Secure. Origin matches the configured app origin.
    yield lambda: TestClient(
        app, base_url="https://testserver", headers={"Origin": settings.app_origin}
    )
    app.dependency_overrides.clear()


@pytest.fixture
def client(client_factory: Callable[[], TestClient]) -> TestClient:
    return client_factory()


@pytest.fixture
def make_user(db: Session) -> Callable[..., User]:
    def make(email: str, role: Role = Role.USER, password: str = PASSWORD) -> User:
        return service.create_user(db, email, email.split("@")[0], password, role)

    return make


def login(client: TestClient, email: str, password: str = PASSWORD) -> None:
    response = client.post("/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
