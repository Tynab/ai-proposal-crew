import asyncio
from datetime import datetime, timedelta, timezone
from typing import NamedTuple
from uuid import UUID

import bcrypt
import jwt

from .concurrency import loop_semaphore
from .config import settings


def _slots() -> asyncio.Semaphore:
    # bcrypt is deliberately slow; bound how many hashes run at once so threads are not exhausted.
    return loop_semaphore("password-hash", settings.password_hash_concurrency)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


_DUMMY_HASH = bcrypt.hashpw(b"timing-equalizer", bcrypt.gensalt()).decode("utf-8")


async def hash_password_async(password: str) -> str:
    """Hash off the event loop so slow bcrypt does not stall other requests."""
    async with _slots():
        return await asyncio.to_thread(hash_password, password)


async def verify_password_async(password: str, password_hash: str | None) -> bool:
    """Check off the event loop. With no hash (unknown email) it spends the same time and fails."""
    async with _slots():
        if password_hash is None:
            await asyncio.to_thread(verify_password, password, _DUMMY_HASH)
            return False
        return await asyncio.to_thread(verify_password, password, password_hash)


class TokenClaims(NamedTuple):
    user_id: UUID
    version: int


def create_access_token(user_id: UUID, token_version: int = 0) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "ver": token_version,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_access_token(token: str) -> TokenClaims | None:
    try:
        payload = jwt.decode(
            token, settings.jwt_secret, algorithms=["HS256"], options={"require": ["exp", "sub", "ver"]}
        )
        version = payload["ver"]
        if not isinstance(version, int) or isinstance(version, bool):
            return None
        return TokenClaims(UUID(payload["sub"]), version)
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        return None
