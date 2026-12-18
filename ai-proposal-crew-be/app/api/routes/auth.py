from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ...config import settings
from ...database import get_session
from ...models import User
from ...rate_limit import SlidingWindowLimiter
from ...repositories.users import UserRepository
from ...schemas import TokenResponse, UserLogin, UserRead, UserRegister
from ...security import create_access_token, hash_password, verify_password, verify_password_dummy
from ..dependencies import get_current_user

router = APIRouter(prefix="/auth", tags=["authentication"])
login_limiter = SlidingWindowLimiter(settings.login_max_attempts, settings.login_window_seconds)


def token_response(user: User) -> TokenResponse:
    return TokenResponse(
        access_token=create_access_token(user.id),
        user=UserRead.model_validate(user),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: UserRegister, session: AsyncSession = Depends(get_session)) -> TokenResponse:
    if not settings.registration_enabled:
        raise HTTPException(status_code=403, detail="Đăng ký tài khoản mới đang tắt.")
    repository = UserRepository(session)
    if await repository.get_by_email(payload.email):
        raise HTTPException(status_code=409, detail="Email này đã được đăng ký.")
    try:
        user = await repository.create(
            email=payload.email,
            full_name=payload.full_name,
            password_hash=hash_password(payload.password),
        )
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Email này đã được đăng ký.") from None
    return token_response(user)


@router.post("/login", response_model=TokenResponse)
async def login(payload: UserLogin, request: Request, session: AsyncSession = Depends(get_session)) -> TokenResponse:
    client = request.client.host if request.client else "unknown"
    keys = (f"ip:{client}", f"email:{payload.email}")
    wait = max(login_limiter.retry_after(key) for key in keys)
    if wait:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Đăng nhập sai quá nhiều lần. Vui lòng thử lại sau ít phút.",
            headers={"Retry-After": str(wait)},
        )

    user = await UserRepository(session).get_by_email(payload.email)
    if user is None:
        verify_password_dummy(payload.password)  # same cost as a real check
    if user is None or not verify_password(payload.password, user.password_hash):
        for key in keys:
            login_limiter.record_failure(key)
        raise HTTPException(status_code=401, detail="Email hoặc mật khẩu không chính xác.")
    login_limiter.reset(f"email:{payload.email}")
    return token_response(user)


@router.get("/me", response_model=UserRead)
async def me(current_user: User = Depends(get_current_user)) -> UserRead:
    return UserRead.model_validate(current_user)
