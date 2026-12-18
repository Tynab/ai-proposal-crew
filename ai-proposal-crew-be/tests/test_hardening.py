"""Sign-in protection, token revocation, request limits and production settings."""

import asyncio
import secrets
import time

from httpx import ASGITransport, AsyncClient

from app.api.routes.auth import login_email_limiter, login_limiter, register_limiter
from app.config import Settings
from app.main import create_app
from app.rate_limit import SlidingWindowLimiter
from tests.conftest import register

LOGIN = "/api/v1/auth/login"


def client_from(address: str) -> AsyncClient:
    from app.main import app

    return AsyncClient(transport=ASGITransport(app=app, client=(address, 50000)), base_url="http://test")


async def test_password_hashing_does_not_block_the_event_loop(client) -> None:
    lag = 0.0

    async def ticker() -> None:
        nonlocal lag
        while True:
            started = time.perf_counter()
            await asyncio.sleep(0.01)
            lag = max(lag, time.perf_counter() - started - 0.01)

    probe = asyncio.create_task(ticker())
    try:
        responses = await asyncio.gather(
            *(
                client.post(
                    "/api/v1/auth/register",
                    json={"full_name": "Người dùng", "email": f"u{index}@example.com", "password": "a-secure-password"},
                )
                for index in range(6)
            )
        )
    finally:
        probe.cancel()
    assert all(response.status_code == 201 for response in responses)
    # Six bcrypt hashes on the loop would stall it for over a second.
    assert lag < 0.2, f"event loop stalled for {lag:.3f}s"


async def test_registration_is_rate_limited_per_address(client, monkeypatch) -> None:
    monkeypatch.setattr(register_limiter, "max_attempts", 2)
    await register(client, email="a@example.com")
    await register(client, email="b@example.com")
    blocked = await client.post(
        "/api/v1/auth/register",
        json={"full_name": "Người dùng", "email": "c@example.com", "password": "a-secure-password"},
    )
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0


async def test_failures_from_other_addresses_do_not_lock_out_the_owner(client, monkeypatch) -> None:
    monkeypatch.setattr(login_limiter, "max_attempts", 3)
    await register(client, email="victim@example.com")
    for index in range(5):
        async with client_from(f"203.0.113.{index}") as attacker:
            for _ in range(3):
                response = await attacker.post(LOGIN, json={"email": "victim@example.com", "password": "wrong-pass"})
                assert response.status_code == 401

    async with client_from("198.51.100.7") as owner:
        response = await owner.post(LOGIN, json={"email": "victim@example.com", "password": "a-secure-password"})
    assert response.status_code == 200


async def test_many_failures_for_one_email_are_slowed_down(client, monkeypatch) -> None:
    monkeypatch.setattr(login_email_limiter, "max_attempts", 4)
    await register(client, email="target@example.com")
    for index in range(4):
        async with client_from(f"203.0.113.{index}") as attacker:
            await attacker.post(LOGIN, json={"email": "target@example.com", "password": "wrong-pass"})
    async with client_from("203.0.113.99") as attacker:
        response = await attacker.post(LOGIN, json={"email": "target@example.com", "password": "wrong-pass"})
    assert response.status_code == 429


async def test_one_address_cannot_try_many_accounts(client, monkeypatch) -> None:
    monkeypatch.setattr(login_limiter, "max_attempts", 3)
    for index in range(3):
        await client.post(LOGIN, json={"email": f"user{index}@example.com", "password": "wrong-pass"})
    response = await client.post(LOGIN, json={"email": "someone@example.com", "password": "wrong-pass"})
    assert response.status_code == 429


async def test_login_matches_email_typed_in_another_unicode_form(client) -> None:
    composed = "an@b\u00fccher.de"
    decomposed = "an@bu\u0308cher.de"
    await register(client, email=composed)
    response = await client.post(LOGIN, json={"email": decomposed.upper(), "password": "a-secure-password"})
    assert response.status_code == 200


async def test_logout_revokes_existing_tokens(client) -> None:
    body = await register(client)
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    assert (await client.post("/api/v1/auth/logout", headers=headers)).status_code == 204
    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 401

    fresh = await client.post(LOGIN, json={"email": "an@example.com", "password": "a-secure-password"})
    fresh_headers = {"Authorization": f"Bearer {fresh.json()['access_token']}"}
    assert (await client.get("/api/v1/auth/me", headers=fresh_headers)).status_code == 200


async def test_oversized_request_body_is_rejected(client) -> None:
    payload = b'{"email": "' + b"a" * 400_000 + b'", "password": "x"}'
    response = await client.post(LOGIN, content=payload, headers={"Content-Type": "application/json"})
    assert response.status_code == 413

    async def chunks():
        for _ in range(40):
            yield b"a" * 10_000

    streamed = await client.post(LOGIN, content=chunks(), headers={"Content-Type": "application/json"})
    assert streamed.status_code == 413


async def test_production_hides_api_schema_and_docs() -> None:
    config = Settings(_env_file=None, environment="production", jwt_secret=secrets.token_urlsafe(48))
    production_app = create_app(config)
    async with AsyncClient(transport=ASGITransport(app=production_app), base_url="http://test") as http:
        for path in ("/openapi.json", "/docs", "/redoc"):
            assert (await http.get(path)).status_code == 404


async def test_cors_does_not_allow_credentials(client) -> None:
    response = await client.options(
        LOGIN,
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"},
    )
    assert response.status_code == 200
    assert "access-control-allow-credentials" not in response.headers


def test_limiter_lookups_do_not_create_keys() -> None:
    limiter = SlidingWindowLimiter(max_attempts=3, window_seconds=60)
    for index in range(100):
        assert limiter.retry_after(f"email:{index}@example.com") == 0
    assert len(limiter) == 0


def test_limiter_drops_expired_keys_and_caps_its_size(monkeypatch) -> None:
    clock = [1000.0]
    monkeypatch.setattr("app.rate_limit.time.monotonic", lambda: clock[0])
    limiter = SlidingWindowLimiter(max_attempts=3, window_seconds=60, max_keys=10)
    for index in range(10):
        limiter.record_failure(f"key-{index}")
    clock[0] += 61
    limiter.record_failure("new-key")
    assert len(limiter) == 1

    for index in range(50):
        clock[0] += 0.01
        limiter.record_failure(f"burst-{index}")
    assert len(limiter) <= 10
    assert limiter.retry_after("burst-49") == 0  # newest keys survive
