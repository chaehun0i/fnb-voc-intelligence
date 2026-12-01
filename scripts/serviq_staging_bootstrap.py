"""Prepare a repeatable sample for the isolated local staging rehearsal."""

import os
from dataclasses import replace

from src.application.data_intake import DataIntake
from src.application.security.principal import Principal, RequestContext, Role
from src.config.deployment import validate_deployment
from src.infrastructure.access_unit_of_work import AccessPersistence
from src.infrastructure.migrations import schema_version
from src.infrastructure.repositories.postgres_incident_repository import (
    PostgresIncidentRepository,
)

TENANT = "staging-synthetic"
STORE = "synthetic-validation"


def bootstrap(env):
    if validate_deployment(env) != "staging":
        raise RuntimeError("STAGING_BOOTSTRAP_REQUIRES_STAGING")
    dsn = env["SERVIQ_DATABASE_URL"]
    if schema_version(dsn) is None:
        raise RuntimeError("STAGING_SCHEMA_NOT_READY")
    persistence = AccessPersistence(PostgresIncidentRepository(dsn))
    principal = Principal("staging-bootstrap", TENANT, frozenset({Role.HQ_ADMIN}))
    context = RequestContext(principal, "staging-bootstrap", "staging-sample-v1", "staging-store-v1")
    DataIntake(persistence, context).add_store(STORE)
    intake = DataIntake(persistence, replace(context, idempotency_key="staging-sample-v1"))
    receipt = intake.sample(STORE)
    if not receipt["sample"] or not receipt["row_count"]:
        raise RuntimeError("STAGING_SAMPLE_INCOMPLETE")
    return receipt["import_id"]


if __name__ == "__main__":
    print(bootstrap(os.environ))
