from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import router as api_v1_router
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.security import LOCAL_SESSION_TOKEN
from app.db.session import get_session_factory, initialize_database
from app.services.job_manager import job_manager
from app.services.seed_catalog import seed_reference_catalog

ALLOWED_LOCAL_ORIGINS = {
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://127.0.0.1:4173",
    "http://localhost:4173",
}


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
        version="1.3.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(ALLOWED_LOCAL_ORIGINS),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def attach_request_id_and_csrf_guard(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = req_id

        # Protect local workstation state-mutating endpoints against browser cross-site CSRF attacks!
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = (request.headers.get("Origin") or "").rstrip("/")
            sec_site = (request.headers.get("Sec-Fetch-Site") or "").lower()
            token = request.headers.get("X-Aquila-Session-Token")
            is_cross_site_browser = (origin and origin not in ALLOWED_LOCAL_ORIGINS) or sec_site == "cross-site"
            if is_cross_site_browser and token != LOCAL_SESSION_TOKEN:
                return JSONResponse(
                    status_code=403,
                    headers={"X-Request-ID": req_id},
                    content={
                        "error": {
                            "code": "CSRF_ORIGIN_REJECTED",
                            "message": "Cross-site browser mutation request blocked by AQUILA local workstation CSRF guard.",
                            "request_id": req_id,
                        }
                    },
                )

        response: Response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        return response

    register_exception_handlers(app)
    app.include_router(api_v1_router)
    return app


app = create_app()
