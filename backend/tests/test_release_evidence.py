from datetime import UTC, datetime

import psycopg
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.api.app import create_app
from src.application.release_evidence import (
    ReleaseEvidence,
    read_evidence,
    save_evidence,
)
from src.application.security.principal import Principal, Role
from src.infrastructure.auth.local_identity_provider import LocalIdentityProvider
from src.infrastructure.repositories.postgres_incident_repository import (
    PostgresIncidentRepository,
)


def evidence(**fields):
    return ReleaseEvidence(git_sha="a" * 40, created_at=datetime.now(UTC), **fields)


@pytest.mark.parametrize("fields", [
    {"local_rehearsal_status": "PASS"},
    {"release_state": "STAGING_VERIFIED"},
    {"remote_deployment_status": "DEPLOYED"},
    {"raw_prompt": "sentinel"},
])
def test_invalid_evidence_rejected(fields):
    with pytest.raises(ValidationError):
        evidence(**fields)


def test_evidence_round_trip_is_write_once(tmp_path):
    path = tmp_path / "latest.json"
    record = evidence()
    assert read_evidence(path) is None
    save_evidence(path, record)
    assert read_evidence(path) == record
    with pytest.raises(FileExistsError):
        save_evidence(path, record)


def test_evidence_api_checks_tenant_store_and_role(monkeypatch, tmp_path):
    tenant = "staging-synthetic"
    admin = frozenset({Role.HQ_ADMIN})
    identities = {
        "admin": Principal("admin", tenant, admin),
        "other": Principal("other", "outside", admin),
        "store": Principal("store", tenant, admin, store_scope=frozenset({"outside"})),
        "auditor": Principal("audit", tenant, frozenset({Role.AUDITOR})),
    }
    app = create_app(identity_provider=LocalIdentityProvider(identities, environment="test"))
    app.state.deployment_environment = "staging"
    client = TestClient(app)
    path = tmp_path / "latest.json"
    monkeypatch.setenv("SERVIQ_RELEASE_EVIDENCE_FILE", str(path))
    url = "/api/v1/release-evidence"
    assert client.get(url).status_code == 401
    for token, status in (("other", 404), ("store", 403), ("auditor", 403)):
        assert client.get(url, headers={"Authorization": f"Bearer {token}"}).status_code == status
    headers = {"Authorization": "Bearer admin"}
    assert client.get(url, headers=headers).json() is None
    save_evidence(path, evidence())
    response = client.get(url, headers=headers)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["remote_deployment_status"] == "NOT_DEPLOYED"
    security = response.json()["security_readiness"]
    assert security["dependency_status"] == "NOT_RUN"
    assert security["production_readiness"] == "NO_GO"
    assert "REMOTE_STAGING_NOT_VERIFIED" in security["release_blockers"]
    path.write_text("invalid content", encoding="utf-8")
    response = client.get(url, headers=headers)
    assert response.status_code == 503
    assert "invalid content" not in response.text


@pytest.mark.parametrize("error", [None, psycopg.OperationalError("private connection detail")])
def test_readiness_failure_does_not_break_liveness(monkeypatch, error):
    def check_schema(_):
        if error:
            raise error

    monkeypatch.setattr("src.api.app.schema_version", check_schema)
    app = create_app(PostgresIncidentRepository("postgresql://unused/db"))
    client = TestClient(app)
    assert client.get("/api/v1/health").json() == {"status": "ok"}
    result = client.get("/api/v1/readiness")
    assert result.status_code == 503
    assert result.json() == {"status": "NOT_READY", "migration_version": None}
