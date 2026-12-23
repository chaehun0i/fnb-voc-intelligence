"""Offline access-token validation with a server-owned membership snapshot."""

from typing import Annotated, Literal
from urllib.parse import urlsplit

import jwt
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from src.application.security.principal import AccessError, Principal, Role

_Identifier = Annotated[str, StringConstraints(min_length=1, max_length=512)]
_KeyId = Annotated[str, StringConstraints(min_length=1, max_length=128)]
_MAX_TOKEN_LENGTH = 8192
_REQUIRED_CLAIMS = ("iss", "sub", "aud", "exp", "iat", "jti", "client_id")


class _ConfigurationModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _SigningKey(_ConfigurationModel):
    kid: _KeyId
    kty: Literal["RSA"]
    alg: Literal["RS256"] = "RS256"
    use: Literal["sig"] = "sig"
    key_ops: list[Literal["verify"]] = Field(
        default_factory=lambda: ["verify"], min_length=1, max_length=1,
    )
    n: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{342,683}$")]
    e: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,12}$")]


class _Membership(_ConfigurationModel):
    subject: _Identifier
    principal_id: _Identifier
    tenant_id: _Identifier
    roles: list[Role] = Field(min_length=1, max_length=len(Role))
    store_scope: list[_Identifier] = Field(max_length=256)
    active: bool


class _Settings(_ConfigurationModel):
    issuer: _Identifier
    audience: _Identifier
    client_id: _Identifier
    keys: list[_SigningKey] = Field(min_length=1, max_length=8)
    memberships: list[_Membership] = Field(max_length=1000)


class OidcIdentityProvider:
    def __init__(self, configuration: str):
        try:
            settings = _Settings.model_validate_json(configuration)
            issuer = urlsplit(settings.issuer)
            if (
                issuer.scheme != "https" or not issuer.hostname
                or issuer.username is not None
                or any(c.isspace() or c in "?#" for c in settings.issuer)
            ):
                raise ValueError
            self._keys: dict[str, jwt.PyJWK] = {}
            for entry in settings.keys:
                if entry.kid in self._keys or not entry.kid.strip():
                    raise ValueError
                key = jwt.PyJWK.from_dict(entry.model_dump(), algorithm="RS256")
                if not 2048 <= key.key.key_size <= 4096:
                    raise ValueError
                self._keys[entry.kid] = key
            self._members: dict[str, Principal] = {}
            subjects: set[str] = set()
            principals: set[tuple[str, str]] = set()
            for member in settings.memberships:
                principal_key = member.tenant_id, member.principal_id
                if (
                    member.subject in subjects or principal_key in principals
                    or not all(value.strip() for value in (
                        member.subject, member.principal_id, member.tenant_id
                    ))
                    or not all(store.strip() for store in member.store_scope)
                ):
                    raise ValueError
                subjects.add(member.subject)
                principals.add(principal_key)
                if member.active:
                    self._members[member.subject] = Principal(
                        member.principal_id, member.tenant_id,
                        frozenset(member.roles), frozenset(member.store_scope), "oidc",
                    )
            if not settings.audience.strip() or not settings.client_id.strip():
                raise ValueError
        except (ValueError, TypeError, jwt.PyJWTError):
            raise RuntimeError("INVALID_OIDC_IDENTITY_CONFIGURATION") from None
        self._issuer = settings.issuer
        self._audience = settings.audience
        self._client_id = settings.client_id

    def resolve(self, authorization: str | None) -> Principal:
        if not authorization:
            raise AccessError("AUTHENTICATION_REQUIRED", 401)
        scheme, _, token = authorization.partition(" ")
        try:
            if scheme.lower() != "bearer" or not 0 < len(token) <= _MAX_TOKEN_LENGTH:
                raise ValueError
            header = jwt.get_unverified_header(token)
            kid, typ = header.get("kid"), header.get("typ")
            if (
                not isinstance(kid, str) or kid not in self._keys
                or not isinstance(typ, str) or typ.lower() not in {"at+jwt", "application/at+jwt"}
                or header.get("alg") != "RS256"
                or header.keys() & {"crit", "jku", "jwk", "x5u", "x5c"}
            ):
                raise ValueError
            claims = jwt.decode(
                token, self._keys[kid], algorithms=["RS256"],
                issuer=self._issuer, audience=self._audience,
                options={"require": list(_REQUIRED_CLAIMS)},
            )
            if (
                claims["client_id"] != self._client_id
                or not all(isinstance(claims[name], str) and claims[name].strip() for name in ("sub", "jti"))
                or any(type(claims[name]) is not int for name in ("exp", "iat", "nbf") if name in claims)
                or not claims["iat"] < claims["exp"]
                or ("nbf" in claims and claims["nbf"] >= claims["exp"])
            ):
                raise ValueError
        except (jwt.PyJWTError, ValueError, TypeError, OverflowError, RecursionError):
            raise AccessError("INVALID_CREDENTIALS", 401) from None
        # The issuer is pinned above. A subject cannot select a tenant or grant roles.
        principal = self._members.get(claims["sub"])
        if principal is None:
            raise AccessError()
        return principal
