import secrets

import pytest
from pydantic import ValidationError

from app.config import DEFAULT_JWT_SECRET, Settings


def test_database_access_builds_encoded_sqlalchemy_url() -> None:
    settings = Settings(
        _env_file=None,
        database_driver="postgresql+asyncpg",
        db_host="db.internal",
        db_port=5433,
        db_user="proposal_user",
        db_pass="p@ss:/word",
        database="proposal_db",
    )
    url = settings.sqlalchemy_url
    assert url.host == "db.internal"
    assert url.port == 5433
    assert url.username == "proposal_user"
    assert url.password == "p@ss:/word"
    assert url.database == "proposal_db"


def test_sqlite_url_uses_absolute_path(tmp_path) -> None:
    settings = Settings(_env_file=None, database_driver="sqlite+aiosqlite", database_path=str(tmp_path / "a.db"))
    assert settings.sqlalchemy_url == f"sqlite+aiosqlite:///{tmp_path / 'a.db'}"


def test_sqlite_memory_url() -> None:
    settings = Settings(_env_file=None, database_driver="sqlite+aiosqlite", database_path=":memory:")
    assert settings.sqlalchemy_url == "sqlite+aiosqlite:///:memory:"


def test_cors_origins_split_and_trimmed() -> None:
    settings = Settings(_env_file=None, frontend_origin=" http://a.test , ,http://b.test ")
    assert settings.cors_origins == ["http://a.test", "http://b.test"]


@pytest.mark.parametrize(
    "secret",
    [
        DEFAULT_JWT_SECRET,
        "too-short",
        "x" * 40,
        "replace-with-a-long-random-secret-at-least-32-chars",
        "replace-with-a-long-random-secret",
        "abababababababababababababababababab",
    ],
)
def test_production_rejects_weak_jwt_secret(secret: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production", jwt_secret=secret)


def test_production_accepts_strong_jwt_secret() -> None:
    settings = Settings(_env_file=None, environment="Production", jwt_secret=secrets.token_urlsafe(48))
    assert settings.is_production


def test_development_allows_default_secret() -> None:
    assert not Settings(_env_file=None, environment="development").is_production
