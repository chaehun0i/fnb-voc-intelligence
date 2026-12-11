from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from src.application.release_evidence import ReleaseEvidence, present_evidence
from src.application.security_gate import (
    REQUIRED_CHECKS,
    DependencyCounts,
    SecurityCheck,
    release_blockers,
)
from src.config.deployment import validate_deployment


def test_required_checks_fail_closed_for_missing_and_not_applicable():
    checks = {
        "authentication": SecurityCheck(
            status="NOT_APPLICABLE", non_applicability_reason="OPTIONAL_CAPABILITY_DISABLED"
        ),
    }
    blockers = release_blockers(
        checks, None, remote_staging_verified=False, real_user_verified=False
    )
    assert "AUTHENTICATION_NOT_APPLICABLE" in blockers
    assert "DEPENDENCY_NOT_RUN" in blockers
    assert "DEPENDENCY_COUNTS_MISSING" in blockers
    with pytest.raises(ValidationError):
        SecurityCheck(status="NOT_APPLICABLE")


def test_high_severity_blocks_with_other_requirements_passing():
    checks = {name: SecurityCheck(status="PASS") for name in REQUIRED_CHECKS}
    context = {"remote_staging_verified": True, "real_user_verified": True}
    assert release_blockers(checks, DependencyCounts(critical=0, high=1, moderate=0), **context) == [
        "DEPENDENCY_CRITICAL_OR_HIGH"
    ]
    assert not release_blockers(checks, DependencyCounts(critical=0, high=0, moderate=1), **context)


def test_evidence_cannot_reuse_another_revision():
    scan = {
        "release_id": "b" * 40,
        "git_sha": "b" * 40,
        "scan_type": "NPM_AUDIT",
        "scan_timestamp": datetime.now(UTC),
        "scanner_version": "11.6.2",
        "result": "PASS",
        "counts": {"critical": 0, "high": 0, "moderate": 0},
        "artifact_reference": "npm-audit.json",
        "artifact_checksum": "sha256:" + "a" * 64,
    }
    data = {"git_sha": "a" * 40, "created_at": datetime.now(UTC)}
    with pytest.raises(ValidationError, match="SECURITY_EVIDENCE_REVISION_MISMATCH"):
        ReleaseEvidence(**data, security_evidence={"scans": [scan]})
    scan.update(git_sha=data["git_sha"], release_id=data["git_sha"])
    evidence = ReleaseEvidence(**data, security_evidence={"scans": [scan]})
    view = present_evidence(evidence).security_readiness
    assert view.dependency_status == "NOT_RUN"
    assert view.production_readiness == "NO_GO"
    assert view.critical_count == 0
    with pytest.raises(ValidationError, match="DUPLICATE_SECURITY_SCAN"):
        ReleaseEvidence(**data, security_evidence={"scans": [scan, scan]})


def test_local_identity_cannot_enable_remote_staging():
    with pytest.raises(RuntimeError, match="REMOTE_STAGING_IDENTITY_PROVIDER_UNAVAILABLE"):
        validate_deployment({
            "SERVIQ_ENV": "remote_staging",
            "SERVIQ_IDENTITY_PROVIDER": "local",
            "SERVIQ_LOCAL_IDENTITIES": "private-sentinel",
        })


def test_scan_records_cleanup_safe_evidence(tmp_path):
    from hashlib import sha256

    from scripts.serviq_staging_evidence import npm_scan

    artifact = tmp_path / "npm-audit.json"
    artifact.write_bytes(b'{"status":"COMPLETED","counts":{"critical":0,"high":1,"moderate":2}}')
    result = npm_scan(artifact, "11.21.3", "c" * 40)
    assert result.result == "FAIL"
    assert result.counts == DependencyCounts(critical=0, high=1, moderate=2)
    assert result.artifact_checksum == "sha256:" + sha256(artifact.read_bytes()).hexdigest()
    artifact.write_bytes(b'{"status":"ERROR","error":"private-sentinel"}')
    result = npm_scan(artifact, "11.21.3", "c" * 40)
    assert result.result == "NOT_RUN"
    assert result.counts is None
    assert "private-sentinel" not in result.model_dump_json()
