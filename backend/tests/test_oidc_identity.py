"""Offline verification of the OIDC identity boundary using ephemeral keys."""

import json
from time import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.application.security.principal import AccessError, Principal, Role
from src.infrastructure.auth.oidc_identity_provider import OidcIdentityProvider

ISSUER = "https://issuer.example.invalid/serviq"
AUDIENCE = "https://api.example.invalid"
CLIENT_ID = "serviq-local-test"
INCIDENTS = "/api/v1/incidents"


@pytest.fixture(scope="module")
def signing_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def member(subject, tenant, role, *, scope=(), active=True):
    return {
        "subject": subject, "principal_id": f"{subject}-principal",
        "tenant_id": tenant, "roles": [role], "store_scope": list(scope),
        "active": active,
    }


@pytest.fixture
def configuration(signing_key):
    public_key = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(signing_key.public_key()))
    return {
        "issuer": ISSUER, "audience": AUDIENCE, "client_id": CLIENT_ID,
        "keys": [public_key | {"kid": "test-key"}],
        "memberships": [
            member("operator", "tenant-a", "HQ_ADMIN"),
            member("manager", "tenant-a", "STORE_MANAGER", scope=("Store A",)),
            member("reviewer", "tenant-a", "REVIEWER"),
            member("outsider", "tenant-b", "HQ_ADMIN"),
            member("revoked", "tenant-a", "HQ_ADMIN", active=False),
        ],
    }


def token(key, subject="operator", *, claims=None, header=None, omit=None):
    now = int(time())
    payload = {
        "iss": ISSUER, "sub": subject, "aud": AUDIENCE, "iat": now - 5,
        "exp": now + 300, "client_id": CLIENT_ID, "jti": "opaque-token-reference",
    } | (claims or {})
    if omit:
        del payload[omit]
    return jwt.encode(payload, key, algorithm="RS256", headers={
        "kid": "test-key", "typ": "at+jwt",
    } | (header or {}))


@pytest.fixture
def provider(configuration):
    return OidcIdentityProvider(json.dumps(configuration))


def test_verified_identity_maps_to_server_membership_only(provider, signing_key):
    signed = token(signing_key, "manager", claims={
        "tenant_id": "tenant-b", "roles": ["HQ_ADMIN"], "store_scope": ["Store B"],
    }, header={"typ": "application/at+jwt"})
    assert provider.resolve(f"Bearer {signed}") == Principal(
        "manager-principal", "tenant-a", frozenset({Role.STORE_MANAGER}),
        frozenset({"Store A"}), "oidc",
    )


@pytest.mark.parametrize(("claims", "header", "omit"), [
    ({"iss": "https://another.example.invalid"}, {}, None),
    ({"aud": "another-api"}, {}, None),
    ({"client_id": "another-client"}, {}, None),
    ({"exp": 1}, {}, None),
    ({"nbf": 4_000_000_000}, {}, None),
    ({"iat": 4_000_000_000}, {}, None),
    ({"iat": True}, {}, None),
    ({"jti": " "}, {}, None),
    ({}, {"typ": "JWT"}, None),
    ({}, {"kid": "unknown"}, None),
    ({}, {}, "exp"),
    ({}, {}, "sub"),
    ({}, {}, "client_id"),
])
def test_invalid_token_profile_is_unauthenticated(provider, signing_key, claims, header, omit):
    signed = token(signing_key, claims=claims, header=header, omit=omit)
    with pytest.raises(AccessError) as raised:
        provider.resolve(f"Bearer {signed}")
    assert (raised.value.status, str(raised.value)) == (401, "INVALID_CREDENTIALS")


def test_an_untrusted_signature_and_unsupported_bearer_are_rejected(provider):
    untrusted = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    for authorization in (f"Bearer {token(untrusted)}", "Basic test", "Bearer invalid"):
        with pytest.raises(AccessError, match="^INVALID_CREDENTIALS$"):
            provider.resolve(authorization)


@pytest.mark.parametrize("subject", ["unknown", "revoked"])
def test_valid_tokens_without_active_membership_are_forbidden(provider, signing_key, subject):
    with pytest.raises(AccessError) as raised:
        provider.resolve(f"Bearer {token(signing_key, subject)}")
    assert (raised.value.status, str(raised.value)) == (403, "AUTHORIZATION_DENIED")


@pytest.mark.parametrize("invalid", ["issuer", "duplicate_subject", "duplicate_key", "extra_field"])
def test_invalid_configuration_has_safe_error(configuration, invalid):
    if invalid == "issuer":
        configuration["issuer"] = "http://issuer.example.invalid"
    elif invalid == "duplicate_subject":
        configuration["memberships"].append(configuration["memberships"][0])
    elif invalid == "duplicate_key":
        configuration["keys"].append(configuration["keys"][0])
    else:
        configuration["unexpected"] = "non-public-configuration-value"
    with pytest.raises(RuntimeError, match="^INVALID_OIDC_IDENTITY_CONFIGURATION$"):
        OidcIdentityProvider(json.dumps(configuration))


@pytest.fixture
def client(monkeypatch, configuration):
    monkeypatch.setenv("SERVIQ_ENV", "test")
    monkeypatch.setenv("SERVIQ_IDENTITY_PROVIDER", "oidc")
    monkeypatch.setenv("SERVIQ_OIDC_CONFIGURATION", json.dumps(configuration))
    return TestClient(create_app())


def test_configured_api_preserves_tenant_store_role_and_command_boundaries(client, signing_key):
    def auth(subject, request_id):
        return {
            "Authorization": f"Bearer {token(signing_key, subject)}",
            "Idempotency-Key": request_id,
            "X-Role": "HQ_ADMIN",
            "X-Tenant-ID": "tenant-a",
        }

    request = {"title": "Temperature check", "severity": "HIGH", "store": "Store B", "owner": "QA"}
    assert client.get(INCIDENTS).status_code == 401
    assert client.get(INCIDENTS, headers=auth("unknown", "unused")).status_code == 403
    assert client.post(INCIDENTS, headers=auth("manager", "m1"), json=request).status_code == 403
    assert client.post(INCIDENTS, headers=auth("reviewer", "r1"), json=request).status_code == 403
    headers = auth("operator", "a1")
    authorization_only = {"Authorization": headers["Authorization"]}
    assert client.post(INCIDENTS, headers=authorization_only, json=request).status_code == 422
    created = client.post(INCIDENTS, headers=headers, json=request)
    assert created.status_code == 201
    url = f"{INCIDENTS}/{created.json()['id']}"
    assert client.get(url, headers=headers).status_code == 200
    assert client.get(url, headers=auth("outsider", "b1")).status_code == 404
    assert client.get(url, headers=auth("manager", "m2")).status_code == 403


def test_opt_in_cannot_fall_back_to_local_account(monkeypatch):
    monkeypatch.setenv("SERVIQ_ENV", "development")
    monkeypatch.setenv("SERVIQ_IDENTITY_PROVIDER", "oidc")
    monkeypatch.delenv("SERVIQ_OIDC_CONFIGURATION", raising=False)
    with pytest.raises(RuntimeError, match="^INVALID_OIDC_IDENTITY_CONFIGURATION$"):
        create_app()


@pytest.mark.parametrize(("environment", "error"), [
    ("staging", "STAGING_EXPLICIT_AUTHENTICATION_REQUIRED"),
    ("remote_staging", "REMOTE_STAGING_IDENTITY_PROVIDER_UNAVAILABLE"),
    ("production", "PRODUCTION_IDENTITY_PROVIDER_UNAVAILABLE"),
])
def test_oidc_does_not_unlock_deployment(monkeypatch, configuration, environment, error):
    monkeypatch.setenv("SERVIQ_ENV", environment)
    monkeypatch.setenv("SERVIQ_IDENTITY_PROVIDER", "oidc")
    monkeypatch.setenv("SERVIQ_OIDC_CONFIGURATION", json.dumps(configuration))
    monkeypatch.setenv("SERVIQ_REPOSITORY", "postgres")
    monkeypatch.setenv("SERVIQ_DATABASE_URL", "postgresql://db/serviq_staging_validation")
    for key in ("SERVIQ_SEED_DEMO", "SERVIQ_DEBUG", "SERVIQ_EXTERNAL_WRITE", "SERVIQ_LLM_ENABLED"):
        monkeypatch.setenv(key, "false")
    with pytest.raises(RuntimeError, match=f"^{error}$"):
        create_app()
