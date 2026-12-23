"""테스트 주입과 로컬 개발 설정을 지원하는 HTTP 진입점입니다."""

import os
import re
from collections.abc import Callable
from datetime import datetime
from uuid import uuid4

import psycopg
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from src.api.errors import error_response, register_error_handlers
from src.api.routes.agent_runs import router as agent_runs_router
from src.api.routes.dashboard import router as dashboard_router
from src.api.routes.data_intake import router as data_intake_router
from src.api.routes.decisions import router as decision_router
from src.api.routes.incidents import router
from src.api.routes.jobs import router as job_router
from src.api.routes.llm_calls import router as llm_calls_router
from src.api.routes.release_evidence import router as release_evidence_router
from src.api.routes.reviews import router as review_router
from src.api.routes.settings import router as settings_router
from src.api.routes.user_validation import router as user_validation_router
from src.application.dashboard.queries import DashboardQueries
from src.application.incidents.service import IncidentService
from src.application.ports.identity_provider import IdentityProvider
from src.application.ports.repositories import IncidentRepository
from src.config.deployment import validate_deployment
from src.domain.config.resolution import ConfigResolver
from src.domain.incidents.enums import IncidentStatus, Severity
from src.domain.incidents.models import Incident, StateTransition
from src.infrastructure.access_unit_of_work import AccessPersistence
from src.infrastructure.auth.configuration import configured_identity_provider
from src.infrastructure.dashboard_projection import (
    MemoryDashboardProjection,
    PostgresDashboardProjection,
)
from src.infrastructure.migrations import schema_version
from src.infrastructure.repositories.in_memory_incident_repository import (
    InMemoryIncidentRepository,
)
from src.infrastructure.repositories.postgres_incident_repository import (
    PostgresIncidentRepository,
)


def demo_incidents() -> list[Incident]:
    """실제 데이터와 구분되는 고정 시각의 개발 예시입니다."""
    occurred_at = "2026-10-01T09:00:00+00:00"
    return [
        Incident(
            id="demo-incident",
            display_id="INC-DEMO-001",
            title="냉장 진열 온도 이상 확인",
            severity=Severity.HIGH,
            status=IncidentStatus.DETECTED,
            store="데모 매장",
            owner="운영 담당자",
            created_at=occurred_at,
            sla_due_at="2026-10-02T09:00:00+00:00",
            timeline=[StateTransition(IncidentStatus.DETECTED, occurred_at)],
        )
    ]


def configured_repository() -> IncidentRepository:
    """저장 방식은 환경으로 선택하며 스키마 준비는 별도 명령으로 실행합니다."""
    mode = os.getenv("SERVIQ_REPOSITORY", "memory")
    if mode == "memory":
        return InMemoryIncidentRepository()
    if mode == "postgres":
        from src.infrastructure.repositories.postgres_incident_repository import (
            PostgresIncidentRepository,
        )

        dsn = os.getenv("SERVIQ_DATABASE_URL")
        if not dsn:
            raise RuntimeError("SERVIQ_DATABASE_URL을 설정해 주세요.")
        return PostgresIncidentRepository(dsn)
    raise RuntimeError("SERVIQ_REPOSITORY는 memory 또는 postgres여야 합니다.")


def create_app(
    repository: IncidentRepository | None = None,
    clock: Callable[[], datetime] | None = None,
    id_generator: Callable[[], str] | None = None,
    *,
    seed_demo: bool = False,
    identity_provider: IdentityProvider | None = None,
) -> FastAPI:
    environment = validate_deployment(os.environ, seed_demo=seed_demo)
    development_docs = environment in {"local", "test"}
    app = FastAPI(
        title="ServIQ API",
        version="0.4.1",
        openapi_url="/openapi.json" if development_docs else None,
    )
    app.state.deployment_environment = environment
    app.include_router(release_evidence_router)
    app.include_router(llm_calls_router)
    app.include_router(agent_runs_router)
    app.include_router(user_validation_router)
    app.include_router(data_intake_router)
    app.state.identity_provider = identity_provider or configured_identity_provider(environment)
    repo = repository if repository is not None else configured_repository()
    app.state.access_persistence = AccessPersistence(repo)
    app.state.config_resolver = ConfigResolver()
    if seed_demo:
        for item in demo_incidents():
            if repo.get(item.id) is None:
                repo.save(item)
    app.state.service = IncidentService(repo, clock=clock, id_generator=id_generator)
    projection = PostgresDashboardProjection(repo.dsn) if isinstance(repo, PostgresIncidentRepository) else MemoryDashboardProjection(app.state.access_persistence)
    app.state.dashboard_queries = DashboardQueries(projection, clock=lambda: app.state.service.clock())
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"] if environment in {"local", "test"} else [],
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Request-ID", "Authorization", "Idempotency-Key"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        supplied = request.headers.get("X-Request-ID", "")
        request.state.request_id = (
            supplied
            if re.fullmatch(r"[A-Za-z0-9._-]{1,80}", supplied)
            else str(uuid4())
        )
        if request.url.path.startswith("/api/v1/validation/") and request.method == "POST":
            payload = bytearray()
            async for chunk in request.stream():
                if len(payload) + len(chunk) > 4096:
                    return error_response(request, 413, "VALIDATION_PAYLOAD_TOO_LARGE", "검증 이벤트 크기 한도를 초과했습니다.")
                payload.extend(chunk)
            # Starlette's cached body lets downstream FastAPI parse only bounded bytes.
            request._body = bytes(payload)
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    register_error_handlers(app)
    app.include_router(router)
    app.include_router(review_router)
    app.include_router(job_router)
    app.include_router(dashboard_router)
    app.include_router(settings_router)
    app.include_router(decision_router)

    @app.get("/api/v1/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/v1/readiness", tags=["health"], include_in_schema=False)
    def readiness(response: Response) -> dict[str, str | int | None]:
        version = None
        if isinstance(repo, PostgresIncidentRepository):
            try:
                version = schema_version(repo.dsn)
            except psycopg.Error:
                pass
        if version is None:
            response.status_code = 503
        return {"status": "READY" if version is not None else "NOT_READY", "migration_version": version}

    return app


app = create_app(seed_demo=os.getenv("SERVIQ_SEED_DEMO", "false").lower() == "true")
