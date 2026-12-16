from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import router as api_v1_router
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.db.session import get_session_factory, initialize_database
from app.services.job_manager import job_manager
from app.services.seed_catalog import seed_reference_catalog


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    configure_logging()
    initialize_database()
    with get_session_factory()() as db:
        seed_reference_catalog(db)
        job_manager.recover_stale_jobs(db)
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="AQUILA — US Equity Research & Quantitative Workstation API",
        description=(
            "Local-first US equity fundamental, factor, Qlib ML, historical backtesting, "
            "simulated portfolio, and evidence-backed AI research API. Live trading is strictly prohibited."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            "http://127.0.0.1:4173",
            "http://localhost:4173",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = req_id
        response: Response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        return response

    register_exception_handlers(app)
    app.include_router(api_v1_router)
    return app


app = create_app()
