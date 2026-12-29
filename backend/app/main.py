from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import ALLOWED_ORIGINS, DATABASE_URL
from app.routes import batches, projects, qa, query_redo, query_runs, query_sessions, sessions
from app.services import ai, cache, database, vision
from app.services import query_redo as query_redo_service
from app.services import query_runs as query_run_service
from app.services.cv import engine as cv_engine
from app.services.queue import queue


@asynccontextmanager
async def lifespan(_: FastAPI):
    query_run_service.store.recover_interrupted_runs()
    query_redo_service.store.recover_interrupted_rechecks()
    queue.start()
    try:
        yield
    finally:
        queue.stop()


app = FastAPI(title="IMG QA API", version="0.3.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in ALLOWED_ORIGINS],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(qa.router)
app.include_router(sessions.router)
app.include_router(projects.router)
app.include_router(batches.router)
app.include_router(query_sessions.router)
app.include_router(query_runs.router)
app.include_router(query_redo.router)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    missing = [
        ".".join(str(part) for part in error["loc"][1:])
        for error in exc.errors()
        if error["type"] == "missing"
    ]
    if missing:
        detail = "Missing required input: " + ", ".join(missing)
    else:
        detail = "Invalid request: " + "; ".join(
            error["msg"] for error in exc.errors()
        )
    return JSONResponse(status_code=422, content={"detail": detail})


@app.get("/api/health")
async def health():
    database_ok = database.ping(DATABASE_URL)
    return {
        "status": "ok" if database_ok else "degraded",
        "ai_configured": vision.is_configured(),
        "text_model": ai.status(),
        "database_ok": database_ok,
        "redis_configured": cache.is_configured(),
        "redis_ok": cache.ping(),
        "job_queue": {"mode": queue.mode(), "depth": queue.queue_depth()},
        "computer_vision": cv_engine.engine_status(),
    }
