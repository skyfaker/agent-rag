import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api.routers import agents, conversations, files, folders, health, memories, retrieval, runs, settings as settings_router, tasks, todos, tools, workspaces
from .config import settings
from .db import SessionLocal, init_db
from .observability import TRACE_ID_HEADER, configure_logging, logger, trace_context
from .service.runtime_settings import ensure_runtime_settings
from .service.tool_service import tool_service
from .utils import ServiceError


configure_logging()


class ApplicationLifespan:
    """Explicit async context manager for the FastAPI application lifecycle."""

    async def __aenter__(self) -> None:
        logger.info("application startup environment={} tasks_mode={}", settings.environment, settings.tasks_mode)
        await init_db()
        async with SessionLocal() as db:
            await tool_service.ensure_defaults(db)
            await ensure_runtime_settings(db)
        logger.info("application startup completed")

    async def __aexit__(self, exc_type, exc_value, traceback) -> None:
        logger.info("application shutdown")


def lifespan(_: FastAPI) -> ApplicationLifespan:
    return ApplicationLifespan()


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[TRACE_ID_HEADER],
    allow_credentials=False,
)


@app.exception_handler(ServiceError)
async def service_error_handler(_: Request, exc: ServiceError) -> JSONResponse:
    logger.warning("service error status={} detail={}", exc.status_code, exc.detail)
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.middleware("http")
async def trace_logging_middleware(request: Request, call_next):
    started_at = time.perf_counter()
    requested_trace_id = request.headers.get(TRACE_ID_HEADER)
    with trace_context(requested_trace_id) as trace_id:
        logger.info("request started method={} path={}", request.method, request.url.path)
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("request failed method={} path={}", request.method, request.url.path)
            raise
        elapsed_ms = (time.perf_counter() - started_at) * 1000
        response.headers[TRACE_ID_HEADER] = trace_id
        logger.info(
            "request finished method={} path={} status={} elapsed_ms={:.2f}",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )
        return response


app.include_router(health.router)
app.include_router(workspaces.router)
app.include_router(files.router)
app.include_router(folders.router)
app.include_router(agents.router)
app.include_router(settings_router.router)
app.include_router(conversations.router)
app.include_router(tasks.router)
app.include_router(tools.router)
app.include_router(memories.router)
app.include_router(runs.router)
app.include_router(todos.router)
app.include_router(retrieval.router)
