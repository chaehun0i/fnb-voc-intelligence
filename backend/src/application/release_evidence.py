"""Typed deployment evidence, separate from agent execution manifests."""

from pathlib import Path
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Check = Literal["PASS", "FAIL", "NOT_VERIFIED"]
GitSha = Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
Digest = Annotated[str, Field(pattern=r"^sha256:[a-f0-9]{64}$")]
ImageReference = Annotated[str, Field(max_length=200, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._/:@-]*$")]
Limit = Literal["REMOTE_NOT_DEPLOYED", "REAL_USER_NOT_PERFORMED", "SIMULATED_VERIFICATION",
                "INTERNAL_RECORD_ONLY", "RECURRENCE_NOT_VERIFIED", "PROVIDER_FAILURE_NOT_VERIFIED"]


class ReleaseEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    environment: Literal["STAGING"] = "STAGING"
    git_sha: GitSha
    created_at: AwareDatetime
    verified_at: AwareDatetime | None = None
    release_state: Literal["LOCAL_DEV"] = "LOCAL_DEV"
    remote_deployment_status: Literal["NOT_DEPLOYED"] = "NOT_DEPLOYED"
    backend_image_reference: ImageReference | None = None
    backend_image_digest: Digest | None = None
    frontend_image_reference: ImageReference | None = None
    frontend_image_digest: Digest | None = None
    migration_version: Annotated[int, Field(gt=0)] | None = None
    config_schema_version: Literal[1] = 1
    golden_scenario_version: Literal["day30"] = "day30"
    validation_task_version: Literal["1"] = "1"
    ci_run_reference: Annotated[str, Field(pattern=r"^[0-9]{1,20}$")] | None = None
    readiness: Literal["READY", "NOT_READY"] = "NOT_READY"
    golden_result: Check = "NOT_VERIFIED"
    security_result: Check = "NOT_VERIFIED"
    user_validation_result: Check = "NOT_VERIFIED"
    local_rehearsal_status: Check = "NOT_VERIFIED"
    provider_call_count: Literal[0] | None = None
    external_business_write_count: Literal[0] | None = None
    known_limitations: Annotated[tuple[Limit, ...], Field(max_length=6)] = (
        "REMOTE_NOT_DEPLOYED", "REAL_USER_NOT_PERFORMED", "SIMULATED_VERIFICATION", "INTERNAL_RECORD_ONLY",
        "RECURRENCE_NOT_VERIFIED", "PROVIDER_FAILURE_NOT_VERIFIED",
    )
    rollback_target: GitSha | None = None

    @model_validator(mode="after")
    def require_verified_lineage(self):
        if self.local_rehearsal_status == "PASS" and (
            self.readiness != "READY"
            or any(result != "PASS" for result in (self.golden_result, self.security_result, self.user_validation_result))
            or None in (self.migration_version, self.backend_image_digest, self.frontend_image_digest,
                        self.backend_image_reference, self.frontend_image_reference, self.verified_at,
                        self.provider_call_count, self.external_business_write_count)
        ):
            raise ValueError("REHEARSAL_EVIDENCE_INCOMPLETE")
        if self.verified_at and self.verified_at < self.created_at:
            raise ValueError("INVALID_EVIDENCE_TIMESTAMP")
        return self


def save_evidence(path: Path, evidence: ReleaseEvidence) -> None:
    with path.open("x", encoding="utf-8") as handle:
        handle.write(evidence.model_dump_json(indent=2))


def read_evidence(path: Path) -> ReleaseEvidence | None:
    try:
        with path.open("rb") as handle:
            content = handle.read(8193)
    except FileNotFoundError:
        return None
    if len(content) > 8192:
        raise ValueError("EVIDENCE_SIZE_LIMIT")
    return ReleaseEvidence.model_validate_json(content)
