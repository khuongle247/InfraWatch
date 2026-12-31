"""Record the transaction's actor and statement time on incident transitions."""

from alembic import op

revision = "0003_event_actor"
down_revision = "0002_integrity"
branch_labels = None
depends_on = None


def _replace_transition_function(columns: str, values: str) -> None:
    op.execute(f"""
        CREATE OR REPLACE FUNCTION infrawatch_record_incident_transition() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO incident_events (incident_id, event_type, from_status, to_status, note{columns})
            VALUES (
                NEW.id,
                CASE WHEN OLD.status IN ('RESOLVED', 'CLOSED')
                      AND NEW.status NOT IN ('RESOLVED', 'CLOSED')
                     THEN 'REOPENED'::incident_event_type_enum
                     ELSE 'STATUS_CHANGED'::incident_event_type_enum END,
                OLD.status, NEW.status,
                CASE WHEN NEW.status = 'RESOLVED' THEN NEW.resolution_note END{values}
            );
            RETURN NEW;
        END
        $$
    """)


def upgrade():
    _replace_transition_function(
        ", actor_id, created_at",
        ",\n                NULLIF(current_setting('infrawatch.actor_id', true), '')::uuid, statement_timestamp()",
    )


def downgrade():
    _replace_transition_function("", "")
