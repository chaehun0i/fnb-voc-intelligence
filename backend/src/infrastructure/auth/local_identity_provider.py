"""로컬 개발 전용 서버 설정입니다. OIDC 또는 운영 인증이 아닙니다."""

import json
import os
from dataclasses import replace

from src.application.security.principal import AccessError, Principal, Role


class LocalIdentityProvider:
    def __init__(
        self, identities: dict[str, Principal] | None = None,
        default: Principal | None = None, *, environment: str = "development",
    ):
        if environment not in {"development", "test", "staging"}:
            raise RuntimeError("UNSUPPORTED_LOCAL_IDENTITY_ENVIRONMENT")
        if environment == "staging" and (not identities or default is not None):
            raise RuntimeError("STAGING_EXPLICIT_AUTHENTICATION_REQUIRED")
        self.identities = dict(identities or {})
        self.default = default

    def resolve(self, authorization: str | None) -> Principal:
        if authorization is None and self.default is not None:
            return self.default
        if not authorization:
            raise AccessError("AUTHENTICATION_REQUIRED", 401)
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token or token not in self.identities:
            raise AccessError("INVALID_CREDENTIALS", 401)
        # 등록 계정이 기본 익명 개발 계정의 호환 예외를 상속하지 않게 합니다.
        return replace(self.identities[token], authentication_source="local")


def configured_identity_provider() -> LocalIdentityProvider:
    environment = os.getenv("SERVIQ_ENV", "development").lower()
    if environment in {"local", "dev"}:
        environment = "development"
    if environment == "isolated_staging":
        environment = "staging"
    if os.getenv("SERVIQ_IDENTITY_PROVIDER", "local") != "local":
        raise RuntimeError("OIDC 공급자는 아직 연결되지 않았습니다.")
    configured = os.getenv("SERVIQ_LOCAL_IDENTITIES")
    if configured is not None:
        try:
            values = json.loads(configured)
            identities = {
                token: Principal(**value) for token, value in values.items()
                if token.strip()
            }
        except (TypeError, ValueError, AttributeError):
            raise RuntimeError("INVALID_LOCAL_IDENTITY_CONFIGURATION") from None
        if not identities or len(identities) != len(values):
            raise RuntimeError("INVALID_LOCAL_IDENTITY_CONFIGURATION")
        return LocalIdentityProvider(identities, environment=environment)
    # 기존 로컬 실행·회귀 테스트를 위한 서버 고정 계정입니다.
    default = Principal("local-operator", "legacy-local", frozenset({Role.HQ_ADMIN}), authentication_source="local-compatibility")
    return LocalIdentityProvider(default=default, environment=environment)
