import os
from pathlib import Path

from fastapi import APIRouter, Request, Response

from src.api.dependencies.auth import request_context
from src.application.release_evidence import ReleaseEvidence, read_evidence
from src.application.security.authorization import require
from src.application.security.principal import AccessError

router = APIRouter(prefix="/api/v1/release-evidence", tags=["release-evidence"])


@router.get("")
def latest_evidence(request: Request, response: Response) -> ReleaseEvidence | None:
    principal = request_context(request).principal
    if request.app.state.deployment_environment != "staging" or principal.tenant_id != "staging-synthetic":
        raise AccessError("RELEASE_EVIDENCE_NOT_FOUND", 404)
    require(principal, "admin", "synthetic-validation")
    response.headers["Cache-Control"] = "no-store"
    path = os.getenv("SERVIQ_RELEASE_EVIDENCE_FILE")
    try:
        return read_evidence(Path(path)) if path else None
    except (OSError, ValueError):
        raise AccessError("RELEASE_EVIDENCE_UNAVAILABLE", 503) from None
