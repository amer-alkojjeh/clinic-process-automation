-- V6: enforce append-only staff audit rows for ordinary application operations.
-- A privileged PostgreSQL owner/DBA may still modify the schema; for production,
-- use separate restricted DML credentials and independent, off-host audit export.
CREATE OR REPLACE FUNCTION prevent_clinic_audit_event_mutation()
RETURNS trigger LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Clinic audit events are append-only';
END;
$$;

DROP TRIGGER IF EXISTS clinic_audit_append_only ON clinic_audit_events;
CREATE TRIGGER clinic_audit_append_only
BEFORE UPDATE OR DELETE ON clinic_audit_events
FOR EACH ROW EXECUTE FUNCTION prevent_clinic_audit_event_mutation();
