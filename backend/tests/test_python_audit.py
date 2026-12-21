import json
import sys
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.application.python_audit import python_scan, runtime_inventory
from src.application.release_evidence import (
    ReleaseEvidence,
    SecurityEvidence,
    npm_scan,
    present_evidence,
)

GIT_SHA = "a" * 40
IMAGE_ID = "sha256:" + "b" * 64


def dependency(name="sample", version="1.0", findings=()):
    return {"name": name, "version": version, "vulns": list(findings)}


@pytest.mark.parametrize("count", [0, 2])
def test_python_audit_tracks_advisories_separately_and_binds_image(tmp_path, count):
    audit = tmp_path / "local-raw-report.json"
    report = {"dependencies": [dependency(
        name="sample_pkg",
        findings=[{"id": f"TEST-{n}", "description": "private-sentinel"} for n in range(count)],
    )]}
    audit.write_text(json.dumps(report), encoding="utf-8")
    pins = runtime_inventory([["sample-pkg", "1.0"], ["fnb-voc-intelligence", "0.1.0"], ["serviq_backend", "0.4.1"]])
    scan, summary = python_scan(audit, "2.10.1", GIT_SHA, IMAGE_ID, pins)
    assert scan.advisory_count == count
    assert scan.result == ("FAIL" if count else "PASS")
    assert scan.counts is None
    assert scan.artifact_checksum == "sha256:" + sha256(summary.encode()).hexdigest()
    assert "private-sentinel" not in summary
    assert "sample_pkg" not in summary
    npm_audit = tmp_path / "npm-audit.json"
    npm_audit.write_text('{"status":"COMPLETED","counts":{"critical":0,"high":0,"moderate":2}}', encoding="utf-8")
    npm = npm_scan(npm_audit, "11.21.3", GIT_SHA)
    evidence = ReleaseEvidence(
        git_sha=GIT_SHA, created_at=datetime.now(UTC), backend_image_digest=IMAGE_ID,
        security_evidence=SecurityEvidence(scans=(npm, scan)),
    )
    view = present_evidence(evidence).security_readiness
    assert view.python_advisory_count == count
    assert view.moderate_count == 2
    assert view.high_count == 0 and view.critical_count == 0
    assert view.dependency_status == ("FAIL" if count else "PASS")
    assert ("DEPENDENCY_FAIL" in view.release_blockers) == bool(count)
    assert view.production_readiness == "NO_GO"
    with pytest.raises(ValidationError, match="PYTHON_AUDIT_IMAGE_MISMATCH"):
        ReleaseEvidence.model_validate(evidence.model_dump() | {"backend_image_digest": "sha256:" + "c" * 64})
    view = present_evidence(evidence.model_copy(update={"security_evidence": SecurityEvidence(scans=(npm,))})).security_readiness
    assert view.python_advisory_count is None
    assert view.dependency_status == "NOT_RUN"


@pytest.mark.parametrize(("rows", "code"), [
    ([], "PYTHON_AUDIT_INVENTORY_MISMATCH"),
    ([dependency(version="2.0")], "PYTHON_AUDIT_INVENTORY_MISMATCH"),
    ([dependency(), dependency(name="other")], "PYTHON_AUDIT_INVENTORY_MISMATCH"),
    ([{"name": "sample", "skip_reason": "unavailable"}], "INCOMPLETE_PYTHON_AUDIT_REPORT"),
    ([dependency(), dependency(name="Sample")], "INCOMPLETE_PYTHON_AUDIT_REPORT"),
    ([dependency(findings=[{"id": "TEST-1"}, {"id": "TEST-1"}])], "INVALID_PYTHON_AUDIT_ADVISORY"),
])
def test_incomplete_or_ambiguous_report_cannot_pass(tmp_path, rows, code):
    audit = tmp_path / "input.json"
    audit.write_text(json.dumps({"dependencies": rows}), encoding="utf-8")
    with pytest.raises(ValueError, match=code):
        python_scan(audit, "2.10.1", GIT_SHA, IMAGE_ID, {"sample": "1.0"})


def test_normalized_duplicates_fail_inventory():
    with pytest.raises(ValueError, match="DUPLICATE_RUNTIME_PACKAGE"):
        runtime_inventory([["Sample_Pkg", "1.0"], ["sample.pkg", "1.0"]])


def test_collector_writes_only_bounded_python_evidence(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from scripts import serviq_staging_evidence as collector

    audit = tmp_path / "raw.json"
    audit.write_text(json.dumps({"dependencies": [dependency(
        findings=[{"id": "TEST-1", "description": "secret-from-input"}],
    )]}), encoding="utf-8")
    output = tmp_path / "latest.json"
    monkeypatch.setattr(sys, "argv", [
        "staging-evidence", "--code-sha", GIT_SHA, "--output", str(output),
        "--python-audit", str(audit), "--python-version", "2.10.1",
    ])
    monkeypatch.setattr(collector, "image", lambda service, _: (service, service + ":local", IMAGE_ID))
    monkeypatch.setattr(collector, "_inventory", lambda _: {"sample": "1.0"})
    monkeypatch.setattr(collector, "rehearse", lambda _: dict.fromkeys(("golden", "security", "user_validation"), "PASS"))

    def stub_run(*args):
        if args == ("git", "rev-parse", "HEAD"):
            return GIT_SHA
        if args[1:] == ("-m", "scripts.serviq_staging_readiness"):
            return "READY"
        assert args[:len(collector.COMPOSE)] == collector.COMPOSE
        assert "/api/v1/readiness" in args[-1]
        return '{"status":"READY","migration_version":23}'

    monkeypatch.setattr(collector, "run", stub_run)
    with pytest.raises(SystemExit) as exc:
        collector.main()
    assert exc.value.code == 0  # Rehearsal can pass while operational security is blocked.
    manifest = ReleaseEvidence.model_validate_json(output.read_bytes())
    scan, = manifest.security_evidence.scans
    summary = (tmp_path / scan.artifact_reference).read_bytes()
    assert scan.result == "FAIL"
    assert scan.artifact_checksum == "sha256:" + sha256(summary).hexdigest()
    assert b"secret-from-input" not in summary + output.read_bytes()
    assert present_evidence(manifest).security_readiness.dependency_status == "FAIL"
