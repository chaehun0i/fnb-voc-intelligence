"""Validate a local pip-audit result against the runtime packages it covers."""

import json
import re
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from src.application.release_evidence import SecurityScan

MAX_REPORT_BYTES = 2_000_000
_FIRST_PARTY = {"fnb-voc-intelligence", "serviq-backend"}
_PACKAGE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}")
_VERSION = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9.!+_-]{0,127}")
_ADVISORY = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}")


def _package_name(name: object) -> str:
    if not isinstance(name, str) or not _PACKAGE.fullmatch(name):
        raise ValueError("INVALID_PYTHON_AUDIT_PACKAGE")
    return re.sub(r"[-_.]+", "-", name.lower())


def _version(version: object) -> str:
    if not isinstance(version, str) or not _VERSION.fullmatch(version):
        raise ValueError("INVALID_PYTHON_AUDIT_VERSION")
    return version


def runtime_inventory(rows: list[list[str]]) -> dict[str, str]:
    pins = {}
    for raw_name, raw_version in rows:
        name = _package_name(raw_name)
        if name in _FIRST_PARTY:
            continue
        if name in pins:
            raise ValueError("DUPLICATE_RUNTIME_PACKAGE")
        pins[name] = _version(raw_version)
    if not pins:
        raise ValueError("EMPTY_RUNTIME_PACKAGE_INVENTORY")
    return pins


def _report_advisory_count(report: object, expected: dict[str, str]) -> int:
    if not isinstance(report, dict) or not isinstance(report.get("dependencies"), list):
        raise TypeError("INVALID_PYTHON_AUDIT_REPORT")
    scanned = {}
    advisory_count = 0
    for row in report["dependencies"]:
        if not isinstance(row, dict):
            raise TypeError("INVALID_PYTHON_AUDIT_REPORT")
        name = _package_name(row.get("name"))
        if name in scanned or "skip_reason" in row:
            raise ValueError("INCOMPLETE_PYTHON_AUDIT_REPORT")
        scanned[name] = _version(row.get("version"))
        findings = row.get("vulns")
        if not isinstance(findings, list):
            raise TypeError("INVALID_PYTHON_AUDIT_REPORT")
        ids = set()
        for finding in findings:
            identifier = finding.get("id") if isinstance(finding, dict) else None
            if not isinstance(identifier, str) or not _ADVISORY.fullmatch(identifier) or identifier in ids:
                raise ValueError("INVALID_PYTHON_AUDIT_ADVISORY")
            ids.add(identifier)
        advisory_count += len(ids)
    if scanned != expected:
        raise ValueError("PYTHON_AUDIT_INVENTORY_MISMATCH")
    return advisory_count


def python_scan(
    path: Path, scanner_version: str, git_sha: str, image_digest: str, inventory: dict[str, str],
) -> tuple[SecurityScan, str]:
    if not inventory:
        raise ValueError("EMPTY_RUNTIME_PACKAGE_INVENTORY")
    with path.open("rb") as handle:
        raw = handle.read(MAX_REPORT_BYTES + 1)
    if len(raw) > MAX_REPORT_BYTES:
        raise ValueError("PYTHON_AUDIT_SIZE_LIMIT")
    try:
        report = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError("INVALID_PYTHON_AUDIT_REPORT") from None
    count = _report_advisory_count(report, inventory)
    scanned_at = datetime.fromtimestamp(path.stat().st_mtime, UTC)
    summary = json.dumps({
        "git_sha": git_sha,
        "audited_image_digest": image_digest,
        "scanner_version": scanner_version,
        "scan_timestamp": scanned_at.isoformat(),
        "package_count": len(inventory),
        "advisory_count": count,
    }, indent=2, sort_keys=True) + "\n"
    scan = SecurityScan(
        release_id=git_sha, git_sha=git_sha, scan_type="PYTHON_AUDIT",
        scan_timestamp=scanned_at, scanner_version=scanner_version, result="FAIL" if count else "PASS",
        advisory_count=count, audited_image_digest=image_digest, artifact_reference="python-audit.json",
        artifact_checksum="sha256:" + sha256(summary.encode()).hexdigest(),
        known_limitations=("PYTHON_PACKAGES_ONLY", "DEPLOYMENT_IMPACT_NOT_VERIFIED"),
    )
    return scan, summary
