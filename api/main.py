import os
from contextlib import asynccontextmanager
from time import monotonic

from fastapi import BackgroundTasks, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .agent_routes import router as agent_router
from .boundary import RequestBoundary
from .call_routes import call_router
from .cleanup import best_effort_cleanup
from .db import Settings, migrate
from .errors import register_errors
from .hosting import origins
from .insight_routes import router as insight_router
from .login import router as login_router
from .planned_routes import router as planned_router
from .recovery import router as recovery_router
from .documents import documents_router
from .documents_provider import sarvam_document_provider
from .routes import router
from .own_voice import own_voice_router
from .statements import statements_router
from .setup_voice import setup_voice_router
from .shop_routes import shop_router
from .spoken_question import spoken_question_router
from .voice import voice_router


def create_app(settings: Settings | None = None, *, configure=None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app):
        migrate(settings)
        yield

    production = bool(os.getenv("K_SERVICE")) or os.getenv("APP_ENV") == "production"
    next_cleanup = 0.0

    async def schedule(tasks: BackgroundTasks):
        nonlocal next_cleanup
        if production and monotonic() >= next_cleanup:
            next_cleanup = monotonic() + 60
            tasks.add_task(best_effort_cleanup, settings)

    app = FastAPI(
        title="BachatBol",
        lifespan=lifespan,
        dependencies=[Depends(schedule)],
        openapi_url=None if production else "/openapi.json",
    )
    app.add_middleware(RequestBoundary, error=register_errors(app))
    allowed = origins()
    if allowed:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=allowed,
            allow_methods=["GET", "POST", "PUT", "DELETE"],
            allow_headers=[
                "Authorization",
                "Content-Type",
                "Idempotency-Key",
                "If-Match",
                "Language",
                "X-API-Key",  # always empty; Sarvam's call kit sends it
            ],
            allow_credentials=False,
            expose_headers=["X-Request-ID", "Retry-After"],
        )
    app.state.settings = settings
    if (
        os.getenv("SARVAM_API_KEY")
        and int(os.getenv("SARVAM_DAILY_CAP_PAISE", "0")) > 0
        and int(os.getenv("DOCUMENTS_DAILY_CAP_PAISE", "0")) > 0
    ):
        app.state.document_provider = sarvam_document_provider()
    else:
        app.state.document_provider = None
    app.include_router(recovery_router)
    app.include_router(login_router)

    @app.get("/health")
    def health():
        with settings.connect() as db:
            db.execute("SELECT 1")
        return {"status": "ok"}

    app.include_router(router)
    app.include_router(documents_router)
    app.include_router(statements_router)
    app.include_router(planned_router)
    app.include_router(insight_router)
    app.include_router(agent_router)
    app.include_router(voice_router)
    app.include_router(setup_voice_router)
    app.include_router(spoken_question_router)
    app.include_router(own_voice_router)
    app.include_router(shop_router)
    app.include_router(call_router)
    if configure:
        configure(app)
    # Mount last so web files never shadow registered endpoints.
    if settings.static_dir:
        app.mount(
            "/", StaticFiles(directory=settings.static_dir, html=True), name="web"
        )
    return app
