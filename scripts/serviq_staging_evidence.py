"""Record a bounded local rehearsal result without copying suite output."""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from scripts.serviq_staging_rehearsal import COMPOSE, rehearse, run

from src.application.python_audit import python_scan, runtime_inventory
from src.application.release_evidence import (
    ReleaseEvidence,
    SecurityEvidence,
    npm_scan,
    save_evidence,
)

_RUNTIME_INVENTORY = (
    "import json,sysconfig; from importlib.metadata import distributions; "
    "print(json.dumps([(d.metadata['Name'],d.version) "
    "for d in distributions(path=[sysconfig.get_path('purelib')])]))"
)


def image(service, sha):
    container = run(*COMPOSE, "ps", "-q", service)
    revision = run("docker", "inspect", "--format",
                   '{{index .Config.Labels "org.opencontainers.image.revision"}}', container)
    if revision != sha:
        raise RuntimeError("STAGING_REVISION_MISMATCH")
    return (
        container,
        run("docker", "inspect", "--format", "{{.Config.Image}}", container),
        run("docker", "inspect", "--format", "{{.Image}}", container),
    )


def _inventory(container):
    return runtime_inventory(json.loads(run("docker", "exec", container, "python", "-I", "-c", _RUNTIME_INVENTORY)))


def collect(sha, security_evidence=None, *, python_report=None, python_version=None):
    started = datetime.now(UTC)
    run(sys.executable, "-m", "scripts.serviq_staging_readiness")
    backend_image = image("api", sha)
    frontend_image = image("frontend", sha)
    backend_container, backend, backend_digest = backend_image
    _, frontend, frontend_digest = frontend_image
    summary = None
    if python_report is not None:
        scan, summary = python_scan(python_report, python_version, sha, backend_digest, _inventory(backend_container))
        security_evidence = security_evidence or SecurityEvidence()
        security_evidence = security_evidence.model_copy(update={"scans": (*security_evidence.scans, scan)})
    results = rehearse(sha)
    run(sys.executable, "-m", "scripts.serviq_staging_readiness")
    if image("api", sha) != backend_image or image("frontend", sha) != frontend_image:
        raise RuntimeError("STAGING_IMAGE_CHANGED_DURING_REHEARSAL")
    ready = json.loads(run(*COMPOSE, "exec", "-T", "api", "python", "-c",
        "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/api/v1/readiness', timeout=5).read().decode())"))
    passed = all(result == "PASS" for result in results.values())
    evidence = ReleaseEvidence(
        git_sha=sha, created_at=started, verified_at=datetime.now(UTC),
        security_evidence=security_evidence,
        backend_image_reference=backend, backend_image_digest=backend_digest,
        frontend_image_reference=frontend, frontend_image_digest=frontend_digest,
        migration_version=ready["migration_version"], readiness=ready["status"],
        golden_result=results["golden"], security_result=results["security"],
        user_validation_result=results["user_validation"], local_rehearsal_status="PASS" if passed else "FAIL",
        provider_call_count=0 if passed else None, external_business_write_count=0 if passed else None,
    )
    return evidence, summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--code-sha", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--export-python-pins", type=Path)
    parser.add_argument("--npm-audit", type=Path)
    parser.add_argument("--npm-version")
    parser.add_argument("--python-audit", type=Path)
    parser.add_argument("--python-version")
    args = parser.parse_args()
    if bool(args.npm_audit) != bool(args.npm_version):
        parser.error("--npm-audit and --npm-version must be supplied together")
    if bool(args.python_audit) != bool(args.python_version):
        parser.error("--python-audit and --python-version must be supplied together")
    if args.export_python_pins and (args.npm_audit or args.python_audit):
        parser.error("Audit reports are only accepted with --output")
    if (args.npm_audit or args.python_audit or args.export_python_pins) and run("git", "rev-parse", "HEAD") != args.code_sha:
        raise RuntimeError("SECURITY_EVIDENCE_REVISION_MISMATCH")
    if args.export_python_pins:
        container, _, _ = image("api", args.code_sha)
        with args.export_python_pins.open("x", encoding="utf-8", newline="\n") as handle:
            for name, version in sorted(_inventory(container).items()):
                handle.write(f"{name}=={version}\n")
        return
    if args.output.name in {"npm-audit.json", "python-audit.json"}:
        parser.error("--output must not be a reserved audit artifact name")
    summary_path = args.output.with_name("python-audit.json")
    if args.output.exists() or (args.python_audit and summary_path.exists()):
        parser.error("Select a new evidence output location")
    security = SecurityEvidence(scans=(npm_scan(args.npm_audit, args.npm_version, args.code_sha),)) if args.npm_audit else None
    evidence, summary = collect(
        args.code_sha, security, python_report=args.python_audit, python_version=args.python_version,
    )
    if summary is not None:
        with summary_path.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(summary)
    save_evidence(args.output, evidence)
    raise SystemExit(int(evidence.local_rehearsal_status != "PASS"))


if __name__ == "__main__":
    main()
