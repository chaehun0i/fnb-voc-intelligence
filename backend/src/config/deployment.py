"""Fail-closed startup policy for the supported rehearsal environment."""

from collections.abc import Mapping
from urllib.parse import urlsplit


def validate_deployment(env: Mapping[str, str], *, seed_demo: bool = False) -> str:
    raw = env.get("SERVIQ_ENV", "development").lower()
    environment = {"development": "local", "dev": "local", "isolated_staging": "staging"}.get(raw, raw)
    if environment not in {"local", "test", "staging", "remote_staging", "production"}:
        raise RuntimeError("INVALID_DEPLOYMENT_ENVIRONMENT")
    if environment in {"local", "test"}:
        return environment
    if environment == "remote_staging":
        raise RuntimeError("REMOTE_STAGING_IDENTITY_PROVIDER_UNAVAILABLE")
    if environment == "production":
        raise RuntimeError("PRODUCTION_IDENTITY_PROVIDER_UNAVAILABLE")
    if seed_demo or any(
        env.get(name, "false").lower() != "false"
        for name in ("SERVIQ_SEED_DEMO", "SERVIQ_DEBUG", "SERVIQ_EXTERNAL_WRITE", "SERVIQ_LLM_ENABLED")
    ):
        raise RuntimeError("UNSAFE_STAGING_CONFIGURATION")
    if env.get("SERVIQ_REPOSITORY") != "postgres":
        raise RuntimeError("STAGING_POSTGRES_REQUIRED")
    try:
        database = urlsplit(env.get("SERVIQ_DATABASE_URL", ""))
        valid_database = database.scheme in {"postgresql", "postgres"} and bool(
            database.hostname and database.path == "/serviq_staging_validation"
        )
    except ValueError:
        valid_database = False
    if not valid_database:
        raise RuntimeError("STAGING_DATABASE_INVALID")
    if env.get("SERVIQ_IDENTITY_PROVIDER") != "local" or not env.get("SERVIQ_LOCAL_IDENTITIES"):
        raise RuntimeError("STAGING_EXPLICIT_AUTHENTICATION_REQUIRED")
    if any(env.get(name, "fake") != "fake" for name in ("EMBEDDING_PROVIDER", "GENERATOR_PROVIDER")):
        raise RuntimeError("STAGING_REHEARSAL_PROVIDER_INVALID")
    return environment
