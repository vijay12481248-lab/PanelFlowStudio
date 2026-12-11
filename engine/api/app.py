from contextlib import asynccontextmanager
import asyncio
import logging
import os
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from engine.config.settings import settings
from engine.database.session import init_db, SessionLocal
from engine.database.models import ProjectRecord
from engine.history.assets import recover_workspaces
from engine.jobs.manager import job_manager
from engine.security.local_api import (
    ENGINE_TOKEN_ENV,
    LocalApiSecurityMiddleware,
    configured_origins,
    insecure_local_api_enabled,
)
from engine.api.routers import projects, pages, panels, ocr, jobs, adapters, system, story, audio, motion, render, music, comfyui
from engine.api.routers import chronoflow_library, chronoflow_timeline, history, backgrounds, packaging, autopilot, series, browser_bridge, anime, anime_review, original, youtube, motion_graphics, narration, chronoflow, creative, chronoflow_nle, chronoflow_stories, scene, anatomy, reels, motion_bank, chronoflow_motion, video_watermark, inspector, team, team_manager
from engine.api.routers import audio_library, audio_studio, script_director, chat, comic_intelligence
from engine.api.routers import locations as locations_router
from engine.api.routers import ai_studio, computer_use, game_assets, game_studio
from starlette.staticfiles import StaticFiles
from engine.chronoflow.pipeline import STUDIO_OUTPUT_DIR, COMFY_INPUT_DIR
from engine.chronoflow.supervisor import JobSupervisor

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("panelflow.engine")

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Initialize database schema and recover interrupted/expired jobs.
    logger.info("Initializing SQLite database tables...")
    init_db()
    if os.getenv("PYTEST_CURRENT_TEST") is None:
        try:
            from engine.memory.portable_sync import default_portable_dir, import_portable_snapshot

            portable_dir = default_portable_dir()
            if portable_dir.exists():
                with SessionLocal() as db:
                    rehydrated = import_portable_snapshot(db, portable_dir, only_if_empty=True)
                if rehydrated.get("imported"):
                    logger.info("Auto-rehydrated portable memory snapshot: %s", rehydrated)
        except Exception:
            logger.exception("Portable memory auto-rehydration failed")
    # File commands leave a prepared manifest before changing project assets.
    # Heal those interrupted writes before any endpoint can expose history.
    with SessionLocal() as db:
        recovered_assets = recover_workspaces([row.workspace_path for row in db.query(ProjectRecord.workspace_path).all()])
    if recovered_assets:
        logger.warning("Recovered interrupted retained-asset operations: %s", recovered_assets)
    recovered_count = job_manager.recover_interrupted_jobs()
    expired_count = job_manager.recover_expired_leases()
    if recovered_count or expired_count:
        logger.info("Recovered %s interrupted and %s expired jobs.", recovered_count, expired_count)

    async def recover_leases_periodically():
        while True:
            await asyncio.sleep(15.0)
            try:
                job_manager.recover_expired_leases()
            except Exception:
                logger.exception("Periodic job lease recovery failed")

    recovery_task = asyncio.create_task(recover_leases_periodically())
    chronoflow_sup = JobSupervisor()
    chronoflow_sup.start_watchdog()

    async def auto_start_comfyui():
        try:
            from engine.system.setup import comfyui_manager
            if comfyui_manager.is_installed() and not comfyui_manager.is_running():
                logger.info("Auto-launching ComfyUI for PanelFlow Studio on port %s...", comfyui_manager.DEFAULT_PORT)
                res = comfyui_manager.start()
                logger.info("ComfyUI auto-launch status: %s (PID %s)", res.get("status"), res.get("pid"))
        except Exception:
            logger.exception("Failed to auto-launch ComfyUI on startup")

    comfy_task = asyncio.create_task(auto_start_comfyui())

    logger.info("PanelFlow Studio Engine started successfully.")
    try:
        yield
    finally:
        recovery_task.cancel()
        try:
            await recovery_task
        except asyncio.CancelledError:
            pass
        logger.info("PanelFlow Studio Engine shutting down.")

def create_app(
    *,
    engine_token: str | None = None,
    allowed_origins: set[str] | None = None,
    allow_insecure: bool | None = None,
) -> FastAPI:
    origins = allowed_origins if allowed_origins is not None else configured_origins()
    token = os.getenv(ENGINE_TOKEN_ENV, "") if engine_token is None else engine_token
    insecure = insecure_local_api_enabled() if allow_insecure is None else allow_insecure
    app = FastAPI(
        title=settings.app_name,
        version=settings.version,
        lifespan=lifespan,
    )

    # Browser access is restricted to the desktop webview and explicitly opted-in
    # development origins. Token validation is performed by the security middleware.
    app.add_middleware(
        LocalApiSecurityMiddleware,
        engine_token=token,
        allowed_origins=origins,
        api_port=settings.api_port,
        allow_insecure=insecure,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(origins),
        allow_credentials=False,
        allow_methods=["*"],
        allow_origin_regex=r"^(https?://(localhost|127\.0\.0\.1|\[::1\])(:[0-9]+)?|tauri://localhost|https?://tauri\.localhost)$",
        allow_headers=["*"],
    )

    # Include routers
    app.include_router(system.router)
    app.include_router(locations_router.router)
    app.include_router(projects.router)
    app.include_router(history.router)
    app.include_router(backgrounds.router)
    app.include_router(pages.router)
    app.include_router(panels.router)
    app.include_router(comic_intelligence.router)
    app.include_router(ocr.router)
    app.include_router(story.router)
    app.include_router(jobs.router)
    app.include_router(adapters.router)
    app.include_router(audio.router)
    app.include_router(music.router)
    app.include_router(audio_studio.router)
    app.include_router(audio_library.router)
    app.include_router(motion.router)
    app.include_router(render.router)
    app.include_router(comfyui.router)
    app.include_router(comfyui.project_router)
    app.include_router(packaging.router)
    app.include_router(autopilot.router)
    app.include_router(series.router)
    app.include_router(anime.router)
    app.include_router(anime_review.router)
    app.include_router(original.router)
    app.include_router(youtube.router)
    app.include_router(browser_bridge.router)
    app.include_router(motion_graphics.router)
    app.include_router(narration.router)
    app.include_router(chronoflow.router)
    app.include_router(chronoflow_nle.router)
    app.include_router(chronoflow_library.router)
    app.include_router(chronoflow_timeline.router)
    app.include_router(chronoflow_stories.router)
    app.include_router(chronoflow_motion.router)
    app.include_router(creative.router)
    app.include_router(scene.router)
    app.include_router(anatomy.router)
    app.include_router(reels.router)
    app.include_router(motion_bank.router)
    app.include_router(video_watermark.router)
    app.include_router(inspector.router)
    app.include_router(team.router)
    app.include_router(team_manager.router)
    app.include_router(chat.router)
    app.include_router(script_director.router, prefix="/api/script-director", tags=["script-director"])
    app.include_router(game_assets.router)
    app.include_router(game_studio.router)
    app.include_router(ai_studio.router)
    app.include_router(computer_use.router)

    @app.get("/chronoflow/ui")
    @app.get("/chronoflow")
    def chronoflow_ui():
        return chronoflow.get_chronoflow_ui()

    STUDIO_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    app.mount("/chronoflow/static", StaticFiles(directory=str(chronoflow.CHRONOFLOW_STATIC_DIR)), name="chronoflow_static")
    app.mount("/chronoflow/outputs", StaticFiles(directory=str(STUDIO_OUTPUT_DIR)), name="chronoflow_outputs")
    app.mount("/outputs", StaticFiles(directory=str(STUDIO_OUTPUT_DIR)), name="outputs")
    if COMFY_INPUT_DIR.exists():
        app.mount("/chronoflow/inputs", StaticFiles(directory=str(COMFY_INPUT_DIR)), name="chronoflow_inputs")
        app.mount("/inputs", StaticFiles(directory=str(COMFY_INPUT_DIR)), name="inputs")

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        logger.exception("Unhandled engine exception: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"detail": str(exc) or "Internal Server Error"},
        )

    return app

app = create_app()
