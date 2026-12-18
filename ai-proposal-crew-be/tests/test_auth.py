from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt

from app.config import settings
from app.security import create_access_token, decode_access_token, hash_password, verify_password
from tests.conftest import register


def test_password_hash_round_trip() -> None:
    password_hash = hash_password("a-secure-password")
    assert password_hash != "a-secure-password"
    assert verify_password("a-secure-password", password_hash)
    assert not verify_password("wrong-password", password_hash)


def test_verify_password_handles_corrupt_hash() -> None:
    assert not verify_password("anything", "not-a-bcrypt-hash")


def test_access_token_round_trip() -> None:
    user_id = uuid4()
    claims = decode_access_token(create_access_token(user_id, 3))
    assert claims == (user_id, 3)
    assert decode_access_token("not-a-token") is None


def test_token_without_expiry_is_rejected() -> None:
    token = jwt.encode({"sub": str(uuid4()), "ver": 0}, settings.jwt_secret, algorithm="HS256")
    assert decode_access_token(token) is None


def test_token_without_version_is_rejected() -> None:
    future = datetime.now(timezone.utc) + timedelta(minutes=5)
    token = jwt.encode({"sub": str(uuid4()), "exp": future}, settings.jwt_secret, algorithm="HS256")
    assert decode_access_token(token) is None


def test_expired_token_is_rejected() -> None:
    past = datetime.now(timezone.utc) - timedelta(minutes=5)
    token = jwt.encode({"sub": str(uuid4()), "ver": 0, "exp": past}, settings.jwt_secret, algorithm="HS256")
    assert decode_access_token(token) is None


def test_token_signed_with_other_secret_is_rejected() -> None:
    token = jwt.encode(
        {"sub": str(uuid4()), "ver": 0, "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
        "another-secret-that-is-also-long-enough",
        algorithm="HS256",
    )
    assert decode_access_token(token) is None


async def test_register_login_and_me(client) -> None:
    body = await register(client, email="Minh.Anh@Example.com")
    assert body["user"]["email"] == "minh.anh@example.com"
    assert "password_hash" not in body["user"]

    login = await client.post(
        "/api/v1/auth/login", json={"email": " MINH.ANH@example.com ", "password": "a-secure-password"}
    )
    assert login.status_code == 200
    token = login.json()["access_token"]

    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["full_name"] == "Nguyễn Minh Anh"


async def test_register_duplicate_email_conflicts(client) -> None:
    await register(client)
    response = await client.post(
        "/api/v1/auth/register",
        json={"full_name": "Another", "email": "AN@example.com", "password": "a-secure-password"},
    )
    assert response.status_code == 409


async def test_register_invalid_payload_returns_422(client) -> None:
    response = await client.post("/api/v1/auth/register", json={"full_name": "A", "email": "nope", "password": "short"})
    assert response.status_code == 422


async def test_registration_can_be_disabled(client, monkeypatch) -> None:
    monkeypatch.setattr(settings, "registration_enabled", False)
    response = await client.post(
        "/api/v1/auth/register",
        json={"full_name": "An", "email": "an@example.com", "password": "a-secure-password"},
    )
    assert response.status_code == 403


async def test_login_wrong_password_and_unknown_user_look_the_same(client) -> None:
    await register(client)
    wrong = await client.post("/api/v1/auth/login", json={"email": "an@example.com", "password": "nope-nope"})
    unknown = await client.post("/api/v1/auth/login", json={"email": "who@example.com", "password": "nope-nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


async def test_login_is_rate_limited(client, monkeypatch) -> None:
    from app.api.routes.auth import login_limiter

    monkeypatch.setattr(login_limiter, "max_attempts", 3)  # per (email, address) and per address
    await register(client)
    for _ in range(3):
        response = await client.post("/api/v1/auth/login", json={"email": "an@example.com", "password": "bad-pass"})
        assert response.status_code == 401
    blocked = await client.post("/api/v1/auth/login", json={"email": "an@example.com", "password": "a-secure-password"})
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0


async def test_me_requires_token(client) -> None:
    response = await client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


async def test_me_rejects_garbage_token(client) -> None:
    response = await client.get("/api/v1/auth/me", headers={"Authorization": "Bearer garbage"})
    assert response.status_code == 401


async def test_me_rejects_token_for_deleted_user(client) -> None:
    token = create_access_token(uuid4())
    response = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
