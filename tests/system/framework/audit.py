"""QA-07 test-only probe: verify append-only database trigger in an owned sandbox.

DO blocks are single-statement subtransactions. Even if the audit trigger
disappears, the deliberate exception rolls back an attempted mutation.
"""
import test_env


def assert_audit_row_immutable(manifest, values, row_id):
    """Prove UPDATE and DELETE fail specifically due to the audit trigger."""
    if type(row_id) is not int or row_id <= 0:
        raise ValueError("Audit row identity must be a positive integer")
    # Repeat ownership preflight immediately before each controlled probe.
    for statement in (
        f"UPDATE clinic_audit_events SET outcome='FAILED' WHERE id={row_id}",
        f"DELETE FROM clinic_audit_events WHERE id={row_id}",
    ):
        test_env.check_context(manifest)
        test_env.check_config(manifest)
        test_env.verify_objects(manifest, present=True)
        sql = (
            "DO $clinic_audit$ BEGIN BEGIN "
            + statement + "; "
            "RAISE EXCEPTION 'AUDIT_MUTATION_NOT_REJECTED'; "
            "EXCEPTION WHEN OTHERS THEN "
            "IF SQLERRM <> 'Clinic audit events are append-only' THEN RAISE; END IF; "
            "END; END $clinic_audit$;"
        )
        test_env.compose(
            manifest, "exec", "-T", "postgres", "psql", "-X",
            "-v", "ON_ERROR_STOP=1",
            "-U", values["POSTGRES_USER"], "-d", values["POSTGRES_DB"],
            "-c", sql
        )
