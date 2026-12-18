from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_session
from ..models import User
from ..security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False, description="Access token từ /auth/login")


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_session),
) -> User:
    claims = decode_access_token(credentials.credentials) if credentials else None
    user = await session.get(User, claims.user_id) if claims else None
    # A logout bumps token_version, which revokes every token issued before it.
    if user is None or claims is None or user.token_version != claims.version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user
