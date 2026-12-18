import os
import tempfile
from pathlib import Path

# Configure the app before it is imported: a throwaway SQLite file unless CI points at PostgreSQL.
_tmp = Path(tempfile.mkdtemp(prefix="proposalops-tests-"))
os.environ.setdefault("DATABASE_DRIVER", "sqlite+aiosqlite")
os.environ.setdefault("DATABASE_PATH", str(_tmp / "test.db"))
os.environ.setdefault("CREWAI_STORAGE_DIR", str(_tmp / ".crewai"))
os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ["OPENAI_API_KEY"] = ""
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET"] = "test-secret-that-is-long-enough-for-hs256-signing"

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.api.routes.auth import login_email_limiter, login_limiter, register_limiter  # noqa: E402
from app.database import Base, engine, init_database  # noqa: E402
from app.main import app  # noqa: E402


async def reset_database() -> None:
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.execute(text("DROP TABLE IF EXISTS alembic_version"))


@pytest.fixture(autouse=True)
async def database():
    await reset_database()
    await init_database()
    for limiter in (login_limiter, login_email_limiter, register_limiter):
        limiter.reset()
    yield
    await reset_database()
    await engine.dispose()


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http


async def register(client: AsyncClient, email: str = "an@example.com", password: str = "a-secure-password"):
    response = await client.post(
        "/api/v1/auth/register",
        json={"full_name": "Nguyễn Minh Anh", "email": email, "password": password},
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
async def auth_headers(client):
    body = await register(client)
    return {"Authorization": f"Bearer {body['access_token']}"}
