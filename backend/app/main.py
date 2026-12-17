import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import config, scheduler
from .auth import bootstrap_admin_and_backfill
from .database import Base, SessionLocal, engine, ensure_columns
from .logging_setup import setup_logging
from .routes import admin, apply, auth as auth_routes, gigs, jobs, linkedin, profiles

setup_logging()
logger = logging.getLogger("main")

Base.metadata.create_all(bind=engine)
ensure_columns()
bootstrap_admin_and_backfill(SessionLocal)

app = FastAPI(title="Job Apply Automation", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    # A fixed list of common local dev ports, plus whatever FRONTEND_ORIGIN is
    # set to — so switching the frontend's port doesn't require a backend
    # restart with a new CORS entry every time.
    allow_origins=[
        config.FRONTEND_ORIGIN,
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3001",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_routes.router)
app.include_router(admin.router)
app.include_router(profiles.router)
app.include_router(jobs.router)
app.include_router(gigs.router)
app.include_router(apply.router)
app.include_router(linkedin.router)


@app.on_event("startup")
def _start_scheduler():
    scheduler.start()


@app.on_event("shutdown")
def _stop_scheduler():
    scheduler.shutdown()


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """One bad request must never crash the server."""
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": f"Internal error: {exc}"})


@app.get("/health")
def health():
    return {
        "status": "ok",
        "ai": {
            "anthropic_configured": bool(config.ANTHROPIC_API_KEY),
            "ollama_url": config.OLLAMA_BASE_URL,
        },
    }
