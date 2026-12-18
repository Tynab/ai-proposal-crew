import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api.routes.auth import router as auth_router
from .api.routes.proposals import router as proposals_router
from .config import Settings, settings
from .database import close_database, database_is_reachable, init_database
from .middleware import BodySizeLimitMiddleware
from .services.proposal_jobs import job_watchdog, recover_jobs

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("proposalops")


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_database()
    failed, resumed = await recover_jobs()
    if failed or resumed:
        logger.warning("Startup: failed %s interrupted job(s), resumed %s queued job(s)", failed, resumed)
    watchdog = asyncio.create_task(job_watchdog())
    yield
    watchdog.cancel()
    with suppress(asyncio.CancelledError):
        await watchdog
    await close_database()


async def health() -> JSONResponse:
    database_ok = await database_is_reachable()
    return JSONResponse(
        status_code=200 if database_ok else 503,
        content={
            "status": "ok" if database_ok else "degraded",
            "service": settings.app_name,
            "database": "ok" if database_ok else "unreachable",
        },
    )


def create_app(config: Settings = settings) -> FastAPI:
    application = FastAPI(
        title=config.app_name,
        version="0.3.0",
        description="Multi-agent B2B proposal generation API",
        lifespan=lifespan,
        docs_url=None if config.is_production else "/docs",
        redoc_url=None if config.is_production else "/redoc",
        openapi_url=None if config.is_production else "/openapi.json",
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_origins,
        allow_credentials=False,  # the API uses bearer tokens, not cookies
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )
    application.add_middleware(BodySizeLimitMiddleware, max_bytes=config.max_request_bytes)
    application.include_router(proposals_router, prefix=config.api_prefix)
    application.include_router(auth_router, prefix=config.api_prefix)
    application.add_api_route("/api/health", health, methods=["GET"], tags=["health"])
    return application


app = create_app()
