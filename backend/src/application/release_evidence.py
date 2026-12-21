"""Typed deployment evidence, separate from agent execution manifests."""

import json
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from src.application.security_gate import (
    CheckStatus,
    DependencyCounts,
    SecurityCheck,
    release_blockers,
)

Check = Literal["PASS", "FAIL", "NOT_VERIFIED"]
GitSha = Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
Digest = Annotated[str, Field(pattern=r"^sha256:[a-f0-9]{64}$")]
ImageReference = Annotated[str, Field(max_length=200, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._/:@-]*$")]
Limit = Literal["REMOTE_NOT_DEPLOYED", "REAL_USER_NOT_PERFORMED", "SIMULATED_VERIFICATION",
                "INTERNAL_RECORD_ONLY", "RECURRENCE_NOT_VERIFIED", "PROVIDER_FAILURE_NOT_VERIFIED"]


class SecurityScan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    release_id: GitSha
    git_sha: GitSha
    scan_type: Literal["NPM_AUDIT", "PYTHON_AUDIT"]
    scan_timestamp: AwareDatetime
    scanner_version: Annotated[str, Field(pattern=r"^\d{1,3}\.\d{1,3}\.\d{1,3}$")]
    result: Literal["PASS", "FAIL", "NOT_RUN"]
    counts: DependencyCounts | None = None
    advisory_count: Annotated[int, Field(ge=0, strict=True)] | None = None
    audited_image_digest: Digest | None = None
    artifact_reference: Literal["npm-audit.json", "python-audit.json"]
    artifact_checksum: Digest
    known_limitations: tuple[Literal["LOCKFILE_ONLY", "DEPLOYMENT_IMPACT_NOT_VERIFIED",
                                    "PYTHON_PACKAGES_ONLY"], ...] = ()

    @model_validator(mode="after")
    def validate_scan(self):
        expected = "npm-audit.json" if self.scan_type == "NPM_AUDIT" else "python-audit.json"
        if self.artifact_reference != expected:
            raise ValueError("INVALID_SECURITY_SCAN")
        if self.scan_type == "PYTHON_AUDIT":
            if (
                self.counts is not None
                or self.audited_image_digest is None
                or (self.result == "NOT_RUN") != (self.advisory_count is None)
                or (self.result == "PASS" and self.advisory_count != 0)
                or (self.result == "FAIL" and not self.advisory_count)
            ):
                raise ValueError("INVALID_PYTHON_AUDIT")
            return self
        if (
            self.advisory_count is not None or self.audited_image_digest is not None
            or (self.result == "NOT_RUN") != (self.counts is None)
        ):
            raise ValueError("INVALID_NPM_AUDIT")
        if self.counts is not None and (self.result == "PASS") == bool(
            self.counts.critical or self.counts.high
        ):
            raise ValueError("INCONSISTENT_SECURITY_SCAN_RESULT")
        return self


class SecurityEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    scans: Annotated[tuple[SecurityScan, ...], Field(max_length=2)] = ()
    authentication: SecurityCheck = Field(default_factory=SecurityCheck)
    tenant_isolation: SecurityCheck = Field(default_factory=SecurityCheck)
    secret_exposure: SecurityCheck = Field(default_factory=SecurityCheck)
    staging_access: SecurityCheck = Field(default_factory=SecurityCheck)


class ReleaseEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    environment: Literal["STAGING"] = "STAGING"
    git_sha: GitSha
    created_at: AwareDatetime
    verified_at: AwareDatetime | None = None
    release_state: Literal["DRAFT"] = "DRAFT"
    remote_deployment_status: Literal["NOT_DEPLOYED"] = "NOT_DEPLOYED"
    backend_image_reference: ImageReference | None = None
    backend_image_digest: Digest | None = None
    frontend_image_reference: ImageReference | None = None
    frontend_image_digest: Digest | None = None
    migration_version: Annotated[int, Field(gt=0)] | None = None
    config_schema_version: int | None = None
    golden_scenario_version: Literal["day30"] = "day30"
    validation_task_version: Literal["1"] = "1"
    ci_run_reference: Annotated[str, Field(pattern=r"^[0-9]{1,20}$")] | None = None
    readiness: Literal["READY", "NOT_READY"] = "NOT_READY"
    golden_result: Check = "NOT_VERIFIED"
    security_result: Check = "NOT_VERIFIED"
    user_validation_result: Check = "NOT_VERIFIED"
    local_rehearsal_status: Check = "NOT_VERIFIED"
    provider_call_count: Literal[0] | None = None
    external_business_write_count: Literal[0] | None = None
    known_limitations: Annotated[tuple[Limit, ...], Field(max_length=6)] = (
        "REMOTE_NOT_DEPLOYED", "REAL_USER_NOT_PERFORMED", "SIMULATED_VERIFICATION", "INTERNAL_RECORD_ONLY",
        "RECURRENCE_NOT_VERIFIED", "PROVIDER_FAILURE_NOT_VERIFIED",
    )
    rollback_target: GitSha | None = None
    security_evidence: SecurityEvidence | None = None

    @model_validator(mode="after")
    def require_verified_lineage(self):
        if self.security_evidence:
            scans = self.security_evidence.scans
            if any(scan.git_sha != self.git_sha or scan.release_id != self.git_sha for scan in scans):
                raise ValueError("SECURITY_EVIDENCE_REVISION_MISMATCH")
            if len({scan.scan_type for scan in scans}) != len(scans):
                raise ValueError("DUPLICATE_SECURITY_SCAN")
            if any(scan.scan_type == "PYTHON_AUDIT" and scan.audited_image_digest != self.backend_image_digest
                   for scan in scans):
                raise ValueError("PYTHON_AUDIT_IMAGE_MISMATCH")
        if self.local_rehearsal_status == "PASS" and (
            self.readiness != "READY"
            or any(result != "PASS" for result in (self.golden_result, self.security_result, self.user_validation_result))
            or None in (self.migration_version, self.backend_image_digest, self.frontend_image_digest,
                        self.backend_image_reference, self.frontend_image_reference, self.verified_at,
                        self.provider_call_count, self.external_business_write_count)
        ):
            raise ValueError("REHEARSAL_EVIDENCE_INCOMPLETE")
        if self.verified_at and self.verified_at < self.created_at:
            raise ValueError("INVALID_EVIDENCE_TIMESTAMP")
        return self


class SecurityReadiness(BaseModel):
    dependency_status: CheckStatus
    critical_count: int | None
    high_count: int | None
    moderate_count: int | None
    python_advisory_count: int | None = None
    scan_timestamp: AwareDatetime | None
    authentication_status: CheckStatus
    tenant_isolation_status: CheckStatus
    secret_exposure_status: CheckStatus
    staging_access_status: CheckStatus
    release_blockers: list[str]
    verification_source: Literal["RELEASE_EVIDENCE"] = "RELEASE_EVIDENCE"
    production_readiness: Literal["NO_GO"] = "NO_GO"


class ReleaseEvidenceResponse(ReleaseEvidence):
    security_readiness: SecurityReadiness


def present_evidence(evidence: ReleaseEvidence) -> ReleaseEvidenceResponse:
    security = evidence.security_evidence or SecurityEvidence()
    scans = {scan.scan_type: scan for scan in security.scans if scan.result != "NOT_RUN"}
    npm = scans.get("NPM_AUDIT")
    python = scans.get("PYTHON_AUDIT")
    totals = npm.counts if npm else None
    dependency_status: CheckStatus = (
        "FAIL" if any(scan.result == "FAIL" for scan in scans.values())
        else "PASS" if len(scans) == 2
        else "NOT_RUN"
    )
    checks = {
        "dependency": SecurityCheck(status=dependency_status),
        "authentication": security.authentication,
        "tenant_isolation": security.tenant_isolation,
        "secret_exposure": security.secret_exposure,
        "staging_access": security.staging_access,
    }
    readiness = SecurityReadiness(
        dependency_status=dependency_status,
        critical_count=totals.critical if totals else None,
        high_count=totals.high if totals else None,
        moderate_count=totals.moderate if totals else None,
        python_advisory_count=python.advisory_count if python else None,
        scan_timestamp=max((scan.scan_timestamp for scan in scans.values()), default=None),
        authentication_status=security.authentication.status,
        tenant_isolation_status=security.tenant_isolation.status,
        secret_exposure_status=security.secret_exposure.status,
        staging_access_status=security.staging_access.status,
        release_blockers=release_blockers(
            checks, totals, remote_staging_verified=False, real_user_verified=False
        ),
    )
    return ReleaseEvidenceResponse(**evidence.model_dump(), security_readiness=readiness)


def npm_scan(path, version, sha):
    with path.open("rb") as handle:
        raw = handle.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("NPM_AUDIT_SIZE_LIMIT")
    audit = json.loads(raw)
    counts = None
    if audit.get("status") == "COMPLETED":
        values = audit["counts"]
        counts = DependencyCounts(**{key: values[key] for key in ("critical", "high", "moderate")})
    return SecurityScan(
        release_id=sha, git_sha=sha, scan_type="NPM_AUDIT", scanner_version=version,
        scan_timestamp=datetime.fromtimestamp(path.stat().st_mtime, UTC),
        result="NOT_RUN" if counts is None else "FAIL" if counts.critical or counts.high else "PASS",
        counts=counts, artifact_reference="npm-audit.json",
        artifact_checksum="sha256:" + sha256(raw).hexdigest(),
        known_limitations=("LOCKFILE_ONLY", "DEPLOYMENT_IMPACT_NOT_VERIFIED"),
    )


def save_evidence(path: Path, evidence: ReleaseEvidence) -> None:
    with path.open("x", encoding="utf-8") as handle:
        handle.write(evidence.model_dump_json(indent=2))


def read_evidence(path: Path) -> ReleaseEvidence | None:
    try:
        with path.open("rb") as handle:
            content = handle.read(8193)
    except FileNotFoundError:
        return None
    if len(content) > 8192:
        raise ValueError("EVIDENCE_SIZE_LIMIT")
    return ReleaseEvidence.model_validate_json(content)
