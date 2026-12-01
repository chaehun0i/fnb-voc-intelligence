"""Run the existing Golden suites against the dedicated Compose database."""

import argparse
import re
import subprocess

from scripts.serviq_staging_readiness import COMPOSE

SUITES = {
    "golden": ("serviq_ax_rc_smoke", "serviq_llm_gateway_smoke", "serviq_queue_smoke"),
    "user_validation": ("serviq_user_validation_smoke",),
    "security": ("serviq_security_smoke",),
}


def run(*args: str) -> str:
    result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", timeout=300, check=False)
    if result.returncode:
        raise RuntimeError("STAGING_COMMAND_FAILED")
    return result.stdout.strip()


def rehearse(code_sha: str) -> dict[str, str]:
    if not re.fullmatch(r"[a-f0-9]{40}", code_sha):
        raise ValueError("INVALID_REHEARSAL_GIT_SHA")
    results = {}
    # Suites run deterministic workers against real PostgreSQL. Avoid competing claims.
    run(*COMPOSE, "stop", "worker")
    try:
        api = (*COMPOSE, "exec", "-T", "--workdir", "/app")
        sample = run(*api, "api", "python", "-m", "scripts.serviq_staging_bootstrap")
        replay = run(*api, "api", "python", "-m", "scripts.serviq_staging_bootstrap")
        if not re.fullmatch(r"[a-f0-9]{64}", sample) or replay != sample:
            raise RuntimeError("STAGING_BOOTSTRAP_REPLAY_FAILED")
        for stage, modules in SUITES.items():
            results[stage] = "PASS"
            for module in modules:
                try:
                    run(*api, "-e", f"SERVIQ_RC_CODE_SHA={code_sha}", "api", "sh", "-c",
                        'SERVIQ_TEST_DATABASE_URL="$SERVIQ_DATABASE_URL" python -m scripts.' + module)
                except (RuntimeError, subprocess.TimeoutExpired):
                    results[stage] = "FAIL"
                    print(f"{module}: FAIL", flush=True)
                    break
                print(f"{module}: PASS", flush=True)
    finally:
        run(*COMPOSE, "start", "worker")
    return results


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--code-sha", required=True)
    arguments = parser.parse_args()
    run(*COMPOSE, "ps", "--all")
    results = rehearse(arguments.code_sha)
    raise SystemExit(int(any(value != "PASS" for value in results.values())))


if __name__ == "__main__":
    main()
