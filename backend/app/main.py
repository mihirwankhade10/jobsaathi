"""FastAPI entrypoint for JobSaathi."""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Query, Request, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.db import SessionLocal, init_db
from app.live.session import handle_voice_websocket
from app.routers.admin import router as admin_router
from app.routers.approvals import router as approvals_router
from app.routers.auth import router as auth_router
from app.routers.documents import router as documents_router
from app.routers.engineer import router as engineer_router
from app.routers.knowledge import router as knowledge_router
from app.routers.metrics import router as metrics_router
from app.routers.reports import router as reports_router
from app.seed import seed_database


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    init_db()
    with SessionLocal() as db:
        seed_database(db)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="JobSaathi API", version="0.2.0", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"] if settings.app_env == "development" else [],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/healthz")
    def healthz() -> JSONResponse:
        return JSONResponse({"status": "ok", "company": settings.company_name, "env": settings.app_env})

    app.include_router(auth_router)
    app.include_router(engineer_router)
    app.include_router(documents_router)
    app.include_router(approvals_router)
    app.include_router(admin_router)
    app.include_router(knowledge_router)
    app.include_router(reports_router)
    app.include_router(metrics_router)

    @app.websocket("/ws/session")
    async def ws_session(
        websocket: WebSocket,
        token: Optional[str] = Query(default=None),
        job_id: Optional[int] = Query(default=None),
        customer_id: Optional[int] = Query(default=None),
        language_hint: Optional[str] = Query(default=None),
    ) -> None:
        await handle_voice_websocket(
            websocket,
            token=token,
            job_id=job_id,
            customer_id=customer_id,
            language_hint=language_hint,
        )

    # Serve built React SPA when frontend/dist exists (single-container production mode)
    dist_dir = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist_dir.exists():
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        async def spa_fallback(request: Request, full_path: str):
            if full_path.startswith(("api/", "ws/", "healthz")):
                return JSONResponse({"detail": "Not found"}, status_code=404)
            candidate = dist_dir / full_path
            if full_path and candidate.exists() and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(dist_dir / "index.html")

    return app


app = create_app()
