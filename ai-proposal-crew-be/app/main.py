import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api.routes.auth import router as auth_router
from .api.routes.proposals import router as proposals_router
from .config import settings
from .database import close_database, database_is_reachable, fail_interrupted_jobs, init_database

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("proposalops")


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_database()
    interrupted = await fail_interrupted_jobs()
    if interrupted:
        logger.warning("Marked %s interrupted proposal job(s) as failed", interrupted)
    yield
    await close_database()


app = FastAPI(
    title=settings.app_name,
    version="0.2.0",
    description="Multi-agent B2B proposal generation API",
    lifespan=lifespan,
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(proposals_router, prefix=settings.api_prefix)
app.include_router(auth_router, prefix=settings.api_prefix)


@app.get("/api/health", tags=["health"])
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
