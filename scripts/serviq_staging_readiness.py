"""Check the dedicated Compose project without reading its secret environment."""

import json
import subprocess

COMPOSE = ("docker", "compose", "--project-name", "serviq-staging", "-f", "compose.staging.yaml")


def ready(services: list[dict]) -> bool:
    by_name = {row["Service"]: row for row in services}
    if set(by_name) != {"db", "init", "api", "worker", "frontend"} or len(services) != 5:
        return False
    return (
        by_name["init"]["State"] == "exited"
        and by_name["init"]["ExitCode"] == 0
        and by_name["worker"]["State"] == "running"
        and all(by_name[name]["State"] == "running" and by_name[name]["Health"] == "healthy"
                for name in ("db", "api", "frontend"))
    )


def main() -> None:
    result = subprocess.run(
        (*COMPOSE, "ps", "--all", "--format", "json"),
        capture_output=True, text=True, encoding="utf-8", timeout=30, check=True,
    )
    output = result.stdout.strip()
    rows = json.loads(output) if output.startswith("[") else [
        json.loads(line) for line in output.splitlines()
    ]
    if not ready(rows):
        raise SystemExit("NOT_READY")
    print("READY")


if __name__ == "__main__":
    main()
