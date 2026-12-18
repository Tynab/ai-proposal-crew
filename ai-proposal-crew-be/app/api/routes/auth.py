from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ...config import settings
from ...database import get_session
from ...models import User
from ...rate_limit import SlidingWindowLimiter
from ...repositories.users import UserRepository
from ...schemas import TokenResponse, UserLogin, UserRead, UserRegister
from ...security import create_access_token, hash_password_async, verify_password_async
from ..dependencies import get_current_user

router = APIRouter(prefix="/auth", tags=["authentication"])

# Failed sign-ins are counted three ways:
# - per (email, address): stops guessing one account from one place;
# - per address: stops one place guessing many accounts;
# - per email, with a much higher limit: slows guessing one account from many places, while a
#   person who mistypes a few times is never locked out by someone else's failures.
login_limiter = SlidingWindowLimiter(settings.login_max_attempts, settings.login_window_seconds)
login_email_limiter = SlidingWindowLimiter(settings.login_email_max_attempts, settings.login_window_seconds)
register_limiter = SlidingWindowLimiter(settings.register_max_attempts, settings.register_window_seconds)

TOO_MANY_LOGINS = "Đăng nhập sai quá nhiều lần. Vui lòng thử lại sau ít phút."


def client_address(request: Request) -> str:
    # uvicorn sets this from X-Forwarded-For only for proxies listed in FORWARDED_ALLOW_IPS.
    return request.client.host if request.client else "unknown"


def too_many(detail: str, wait: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=detail, headers={"Retry-After": str(wait)}
    )


def token_response(user: User) -> TokenResponse:
    return TokenResponse(
        access_token=create_access_token(user.id, user.token_version),
        user=UserRead.model_validate(user),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: UserRegister, request: Request, session: AsyncSession = Depends(get_session)
) -> TokenResponse:
    if not settings.registration_enabled:
        raise HTTPException(status_code=403, detail="Đăng ký tài khoản mới đang tắt.")
    address_key = f"ip:{client_address(request)}"
    wait = register_limiter.retry_after(address_key)
    if wait:
        raise too_many("Bạn đã tạo quá nhiều tài khoản. Vui lòng thử lại sau.", wait)
    # Every attempt counts, successful or not: each one costs a bcrypt hash.
    register_limiter.record_failure(address_key)

    repository = UserRepository(session)
    if await repository.get_by_email(payload.email):
        raise HTTPException(status_code=409, detail="Email này đã được đăng ký.")
    try:
        user = await repository.create(
            email=payload.email,
            full_name=payload.full_name,
            password_hash=await hash_password_async(payload.password),
        )
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Email này đã được đăng ký.") from None
    return token_response(user)


@router.post("/login", response_model=TokenResponse)
async def login(payload: UserLogin, request: Request, session: AsyncSession = Depends(get_session)) -> TokenResponse:
    address = client_address(request)
    pair_key, address_key, email_key = f"pair:{payload.email}|{address}", f"ip:{address}", f"email:{payload.email}"
    wait = max(
        login_limiter.retry_after(pair_key),
        login_limiter.retry_after(address_key),
        login_email_limiter.retry_after(email_key),
    )
    if wait:
        raise too_many(TOO_MANY_LOGINS, wait)

    user = await UserRepository(session).get_by_email(payload.email)
    if not await verify_password_async(payload.password, user.password_hash if user else None):
        login_limiter.record_failure(pair_key)
        login_limiter.record_failure(address_key)
        login_email_limiter.record_failure(email_key)
        raise HTTPException(status_code=401, detail="Email hoặc mật khẩu không chính xác.")
    login_limiter.reset(pair_key)
    return token_response(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    current_user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> Response:
    """Sign out everywhere: every token issued so far stops working."""
    await UserRepository(session).revoke_tokens(current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserRead)
async def me(current_user: User = Depends(get_current_user)) -> UserRead:
    return UserRead.model_validate(current_user)
