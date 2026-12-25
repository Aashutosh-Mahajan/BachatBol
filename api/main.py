from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .agent_routes import router as agent_router
from .db import Settings, migrate
from .errors import register_errors
from .hosting import origins
from .insight_routes import router as insight_router
from .planned_routes import router as planned_router
from .documents import documents_router
from .routes import router
from .voice import voice_router


def create_app(settings: Settings | None = None, *, configure=None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app):
        migrate(settings)
        yield

    app = FastAPI(title="BachatBol", lifespan=lifespan)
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
            ],
            allow_credentials=False,
        )
    app.state.settings = settings
    register_errors(app)

    @app.get("/health")
    def health():
        with settings.connect() as db:
            db.execute("SELECT 1")
        return {"status": "ok"}

    app.include_router(router)
    app.include_router(documents_router)
    app.include_router(planned_router)
    app.include_router(insight_router)
    app.include_router(agent_router)
    app.include_router(voice_router)
    if configure:
        configure(app)
    # Mount last so web files never shadow registered endpoints.
    if settings.static_dir:
        app.mount(
            "/", StaticFiles(directory=settings.static_dir, html=True), name="web"
        )
    return app
