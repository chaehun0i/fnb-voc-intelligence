"""Deterministic promotion policy for release security evidence."""

from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

CheckStatus = Literal["PASS", "FAIL", "NOT_RUN", "NOT_APPLICABLE"]

REQUIRED_CHECKS = (
    "dependency",
    "authentication",
    "tenant_isolation",
    "secret_exposure",
    "staging_access",
)


class SecurityCheck(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    status: CheckStatus = "NOT_RUN"
    non_applicability_reason: Literal["OPTIONAL_CAPABILITY_DISABLED"] | None = None

    @model_validator(mode="after")
    def check_reason(self):
        if (self.status == "NOT_APPLICABLE") != (self.non_applicability_reason is not None):
            raise ValueError("INVALID_SECURITY_CHECK_APPLICABILITY")
        return self


class DependencyCounts(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    critical: int = Field(ge=0)
    high: int = Field(ge=0)
    moderate: int = Field(ge=0)


def release_blockers(
    checks: Mapping[str, SecurityCheck],
    counts: DependencyCounts | None,
    *,
    remote_staging_verified: bool,
    real_user_verified: bool,
) -> list[str]:
    blockers = []
    for name in REQUIRED_CHECKS:
        check = checks.get(name)
        status = check.status if check else "NOT_RUN"
        if status != "PASS":
            blockers.append(f"{name.upper()}_{status}")
    if counts is None:
        blockers.append("DEPENDENCY_COUNTS_MISSING")
    elif counts.critical or counts.high:
        blockers.append("DEPENDENCY_CRITICAL_OR_HIGH")
    if not remote_staging_verified:
        blockers.append("REMOTE_STAGING_NOT_VERIFIED")
    if not real_user_verified:
        blockers.append("REAL_USER_NOT_VERIFIED")
    return blockers
