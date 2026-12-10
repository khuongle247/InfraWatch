"""Enforce database invariants for direct SQL writers."""

from alembic import op

revision = "0002_integrity"
down_revision = "0001_inventory"
branch_labels = None
depends_on = None

TIMESTAMP_TABLES = ("users", "environments", "nodes", "containers", "services", "incidents")


def upgrade():
    op.execute("""
        CREATE FUNCTION infrawatch_touch_updated_at() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            NEW.updated_at := statement_timestamp();
            RETURN NEW;
        END
        $$
    """)
    for table in TIMESTAMP_TABLES:
        op.execute(f"""
            CREATE TRIGGER infrawatch_touch_updated_at BEFORE UPDATE ON {table}
            FOR EACH ROW EXECUTE FUNCTION infrawatch_touch_updated_at()
        """)

    op.execute("""
        CREATE FUNCTION infrawatch_check_incident_alert_scope() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM incidents i
                JOIN alert_history h ON h.environment_id = i.environment_id
                WHERE i.id = NEW.incident_id AND h.fingerprint = NEW.alert_fingerprint
            ) THEN
                RAISE EXCEPTION 'Alert must belong to the incident environment'
                    USING ERRCODE = '23514', CONSTRAINT = 'ck_incident_alert_environment';
            END IF;
            RETURN NEW;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER infrawatch_check_incident_alert_scope
        BEFORE INSERT OR UPDATE OF incident_id, alert_fingerprint ON incident_alerts
        FOR EACH ROW EXECUTE FUNCTION infrawatch_check_incident_alert_scope()
    """)

    op.execute("""
        CREATE FUNCTION infrawatch_record_incident_transition() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO incident_events (incident_id, event_type, from_status, to_status, note)
            VALUES (
                NEW.id,
                CASE WHEN OLD.status IN ('RESOLVED', 'CLOSED')
                      AND NEW.status NOT IN ('RESOLVED', 'CLOSED')
                     THEN 'REOPENED'::incident_event_type_enum
                     ELSE 'STATUS_CHANGED'::incident_event_type_enum END,
                OLD.status, NEW.status,
                CASE WHEN NEW.status = 'RESOLVED' THEN NEW.resolution_note END
            );
            RETURN NEW;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER infrawatch_record_incident_transition
        AFTER UPDATE OF status ON incidents FOR EACH ROW
        WHEN (OLD.status IS DISTINCT FROM NEW.status)
        EXECUTE FUNCTION infrawatch_record_incident_transition()
    """)


def downgrade():
    op.execute("DROP TRIGGER infrawatch_record_incident_transition ON incidents")
    op.execute("DROP FUNCTION infrawatch_record_incident_transition()")
    op.execute("DROP TRIGGER infrawatch_check_incident_alert_scope ON incident_alerts")
    op.execute("DROP FUNCTION infrawatch_check_incident_alert_scope()")
    for table in TIMESTAMP_TABLES:
        op.execute(f"DROP TRIGGER infrawatch_touch_updated_at ON {table}")
    op.execute("DROP FUNCTION infrawatch_touch_updated_at()")
