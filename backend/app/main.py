from contextlib import asynccontextmanager
from pathlib import Path
import logging
from os import environ

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from . import store
from .domain import DomainError
from .db import make_engine, session_for
from .errors import APIError
from .http_support import safe_field
from .redis_connection import RedisSettings
from .routes import router
from .services.demo_adapter import DemoParser, ImportAdapter
from .services.import_modes import ImportRouter, import_mode
from .services.listing_cache import ListingCache
from .services.listings.live_adapter import LiveImportAdapter


def create_app(db_url=None, importer=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app):
        client = None
        cache = None
        try:
            settings = RedisSettings.from_env()
            if settings is not None:
                client = settings.connect()
                cache = ListingCache(client, settings)
        except ValueError:
            logging.getLogger("uvicorn.error.listing_cache").warning("listing_cache outcome=configuration_fault")
        mode = import_mode(environ.get("DROM_LISTINGS_SOURCE", "demo"))
        live = None
        if mode in {"live", "showcase"} and environ.get("DROM_LISTINGS_ACCESS_APPROVED") == "yes":
            try:
                live = LiveImportAdapter.from_env(cache)
            except ValueError:
                logging.getLogger("uvicorn.error.listing_egress").warning("listing_egress outcome=configuration_fault")
        catalog = DemoParser()
        # Showcase demo traffic never reads or writes the Redis used by live.
        demo_parser = importer if importer is not None and mode == "demo" else catalog
        demo = ImportAdapter(demo_parser, "demo", cache if mode == "demo" else None)
        app.state.parser = ImportRouter(mode, demo, live, {listing_id for listing_id, _ in catalog.index},
                                       environ.get("DROM_LISTINGS_HOSTS", ""))
        engine = make_engine(db_url)
        app.state.engine = engine
        app.state.read_engine = engine.execution_options(
            isolation_level="REPEATABLE READ", postgresql_readonly=True
        )

        def check_schema():
            config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
            expected_head = ScriptDirectory.from_config(config).get_current_head()
            if expected_head is None:
                raise RuntimeError("Alembic head is missing")
            with engine.connect() as conn:
                revisions = conn.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
                if revisions != [expected_head]:
                    raise RuntimeError("Backend requires the current Alembic head")
                # Resolve the critical columns without reading user rows.
                conn.execute(text("SELECT revision, negotiated_price FROM cars LIMIT 0"))
                conn.execute(text("SELECT work_kind FROM body_part_inspections LIMIT 0"))
                conn.execute(text("SELECT requires_remediation FROM technical_defects LIMIT 0"))
            with session_for(engine) as db:
                store.prune_expired(db)
            return expected_head

        try:
            try:
                app.state.alembic_head = await run_in_threadpool(check_schema)
            except Exception as error:
                logging.getLogger("uvicorn.error").error(
                    "startup_database_failed exception_type=%s", type(error).__name__
                )
                raise RuntimeError("Backend storage unavailable at startup") from None
            yield
        finally:
            if client is not None:
                await run_in_threadpool(client.close)
            await run_in_threadpool(engine.dispose)

    app = FastAPI(title="Drom Profit", version="3.0.0", lifespan=lifespan)
    app.state.analytics_enabled = environ.get("DROM_ANALYTICS_ENABLED", "no") == "yes"
    origins = [v.strip() for v in environ.get("DROM_CORS_ORIGINS", "").split(",") if v.strip()]
    if "*" in origins:
        raise ValueError("DROM_CORS_ORIGINS требует список точных origins")
    exposed_headers = ["Retry-After", "WWW-Authenticate", "Cache-Control", "X-Product-Analytics"]
    app.add_middleware(CORSMiddleware, allow_origins=origins,
                       allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
                       allow_headers=["Authorization", "Content-Type", "Idempotency-Key",
                                      "X-Car-Revision", "X-Confirmation-Token", "X-Client-Platform"],
                       expose_headers=exposed_headers)

    @app.middleware("http")
    async def no_store(request, call_next):
        try:
            response = await call_next(request)
        except Exception as exc:
            # Starlette re-raises errors handled by its top-level 500 handler.
            # Keep DB diagnostics and provider details out of the server log.
            logging.getLogger("uvicorn.error").error("request_failed exception_type=%s", type(exc).__name__)
            headers = {"Vary": "Origin"}
            if request.headers.get("origin") in origins:
                headers["Access-Control-Allow-Origin"] = request.headers["origin"]
                headers["Access-Control-Expose-Headers"] = ", ".join(exposed_headers)
            response = JSONResponse({"code": "internal_error", "message": "Внутренняя ошибка сервера"}, 500, headers)
        response.headers["Cache-Control"] = "no-store"
        if request.url.path.startswith("/api/"):
            response.headers["X-Product-Analytics"] = "on" if app.state.analytics_enabled else "off"
        return response

    @app.exception_handler(DomainError)
    async def domain_error(_request, exc):
        body = {"code": exc.code, "message": exc.message}
        if exc.field_errors:
            body["field_errors"] = exc.field_errors
        return JSONResponse(body, exc.status)

    @app.exception_handler(HTTPException)
    async def http_error(_request, exc):
        if isinstance(exc, APIError):
            body = {"code": exc.code, "message": exc.detail, **exc.extra}
        else:
            body = {"code": {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "invalid_request"),
                    "message": "Ресурс недоступен"}
        return JSONResponse(body, exc.status_code, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request, exc):
        errors = []
        negotiation = getattr(_request.scope.get("route"), "operation_id", None) == "putNegotiation"
        code = "validation_error"
        for error in exc.errors():
            loc = error["loc"]
            field = str(loc[1] if len(loc) > 1 else loc[0])
            reason = {"missing": "required", "string_pattern_mismatch": "invalid_format",
                      "int_type": "invalid_integer", "literal_error": "invalid_value",
                      "greater_than_equal": "out_of_range", "less_than_equal": "out_of_range",
                      "string_too_long": "out_of_range", "string_too_short": "invalid_value"}.get(error["type"], "invalid_type")
            if error["type"] == "work_field_required":
                field, reason = "work_kind", "required"
            if field == "estimated_work_amount" and error["type"] == "greater_than_equal":
                reason = "invalid_negative"
            if field == "amount" and reason == "out_of_range":
                code = "amount_out_of_range"
                if error["type"] == "greater_than_equal":
                    reason = "invalid_negative"
            if negotiation:
                if field == "negotiated_price" and error["type"] == "greater_than_equal" and error["input"] < 0:
                    reason = "invalid_negative"
                if field == "negotiated_price" and error["type"] == "less_than_equal":
                    code = "amount_out_of_range"
                if error["type"] == "extra_forbidden":
                    reason = "invalid_value"
            errors.append({"field": safe_field(field), "reason": reason, "message": "Проверьте поле"})
        return JSONResponse({"code": code, "message": "Проверьте поля запроса", "field_errors": errors}, 422)

    @app.get("/healthz", include_in_schema=False)
    def readiness(request: Request):
        if request.client is None or request.client.host not in ("127.0.0.1", "::1"):
            return Response(status_code=404)
        with request.app.state.engine.connect() as connection:
            revisions = connection.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
        return Response(status_code=204 if revisions == [request.app.state.alembic_head] else 503)

    app.include_router(router)
    return app


app = create_app()
