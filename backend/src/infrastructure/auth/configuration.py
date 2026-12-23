"""Select exactly one identity provider; never fall back on authentication failure."""

import os

from src.application.ports.identity_provider import IdentityProvider
from src.infrastructure.auth.local_identity_provider import (
    configured_identity_provider as configured_local_identity_provider,
)
from src.infrastructure.auth.oidc_identity_provider import OidcIdentityProvider


def configured_identity_provider(environment: str) -> IdentityProvider:
    provider = os.getenv("SERVIQ_IDENTITY_PROVIDER", "local")
    if provider == "local":
        return configured_local_identity_provider()
    if provider == "oidc":
        if environment not in {"local", "test"}:
            raise RuntimeError("OIDC_IDENTITY_ENVIRONMENT_UNSUPPORTED")
        return OidcIdentityProvider(os.getenv("SERVIQ_OIDC_CONFIGURATION", ""))
    raise RuntimeError("IDENTITY_PROVIDER_UNSUPPORTED")
