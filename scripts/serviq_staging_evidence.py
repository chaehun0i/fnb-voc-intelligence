"""Record a bounded local rehearsal result without copying suite output."""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from scripts.serviq_staging_rehearsal import COMPOSE, rehearse, run

from src.application.release_evidence import ReleaseEvidence, save_evidence


def image(service, sha):
    container = run(*COMPOSE, "ps", "-q", service)
    revision = run("docker", "inspect", "--format",
                   '{{index .Config.Labels "org.opencontainers.image.revision"}}', container)
    if revision != sha:
        raise RuntimeError("STAGING_REVISION_MISMATCH")
    return (
        run("docker", "inspect", "--format", "{{.Config.Image}}", container),
        run("docker", "inspect", "--format", "{{.Image}}", container),
    )


def collect(sha):
    started = datetime.now(UTC)
    run(sys.executable, "-m", "scripts.serviq_staging_readiness")
    backend, backend_digest = image("api", sha)
    frontend, frontend_digest = image("frontend", sha)
    results = rehearse(sha)
    run(sys.executable, "-m", "scripts.serviq_staging_readiness")
    ready = json.loads(run(*COMPOSE, "exec", "-T", "api", "python", "-c",
        "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/api/v1/readiness', timeout=5).read().decode())"))
    passed = all(result == "PASS" for result in results.values())
    return ReleaseEvidence(
        git_sha=sha, created_at=started, verified_at=datetime.now(UTC),
        backend_image_reference=backend, backend_image_digest=backend_digest,
        frontend_image_reference=frontend, frontend_image_digest=frontend_digest,
        migration_version=ready["migration_version"], readiness=ready["status"],
        golden_result=results["golden"], security_result=results["security"],
        user_validation_result=results["user_validation"], local_rehearsal_status="PASS" if passed else "FAIL",
        provider_call_count=0 if passed else None, external_business_write_count=0 if passed else None,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--code-sha", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    evidence = collect(args.code_sha)
    save_evidence(args.output, evidence)
    raise SystemExit(int(evidence.local_rehearsal_status != "PASS"))


if __name__ == "__main__":
    main()
