import pytest

from src.config.deployment import validate_deployment
from src.infrastructure.auth.local_identity_provider import LocalIdentityProvider


def staging():
    return {
        "SERVIQ_ENV": "staging",
        "SERVIQ_REPOSITORY": "postgres",
        "SERVIQ_DATABASE_URL": "postgresql://example:sentinel@db/serviq_staging_validation",
        "SERVIQ_IDENTITY_PROVIDER": "local",
        "SERVIQ_LOCAL_IDENTITIES": "configured",
    }


def test_supported_environments():
    assert validate_deployment({}) == "local"
    assert validate_deployment({"SERVIQ_ENV": "test"}) == "test"
    assert validate_deployment(staging()) == "staging"


@pytest.mark.parametrize("overrides", [
    {"SERVIQ_ENV": "production"},
    {"SERVIQ_DEBUG": "true"},
    {"SERVIQ_SEED_DEMO": "true"},
    {"SERVIQ_EXTERNAL_WRITE": "true"},
    {"SERVIQ_LLM_ENABLED": "true"},
    {"SERVIQ_REPOSITORY": "memory"},
    {"SERVIQ_DATABASE_URL": "postgresql://example:sentinel@db/fnb_voc"},
    {"SERVIQ_LOCAL_IDENTITIES": ""},
    {"GENERATOR_PROVIDER": "remote"},
])
def test_unsafe_configuration_has_safe_error(overrides):
    with pytest.raises(RuntimeError) as exc:
        validate_deployment(staging() | overrides)
    assert "sentinel" not in str(exc.value)


def test_staging_identity_fails_closed():
    with pytest.raises(RuntimeError, match="STAGING_EXPLICIT_AUTHENTICATION_REQUIRED"):
        LocalIdentityProvider(environment="staging")
