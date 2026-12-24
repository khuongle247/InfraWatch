from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.core.config import settings
from app.models.alert import AlertHistory
from app.models.incident import Incident, IncidentAlert
from app.models.system import AuditLog


async def rejected(db, sql, code, **params):
    with pytest.raises(DBAPIError) as error:
        async with db.begin_nested():
            await db.execute(text(sql), params)
    assert error.value.orig.sqlstate == code


async def test_migrated_catalog_matches_database_contract(db_session):
    db = db_session
    tables = set((await db.scalars(text("""
        SELECT tablename FROM pg_tables WHERE schemaname = current_schema()
    """))).all())
    assert tables - {"alembic_version"} == {
        "users", "environments", "nodes", "node_tags", "containers", "services",
        "service_nodes", "service_containers", "alert_history", "incidents",
        "incident_alerts", "incident_events", "audit_logs", "notification_channels",
    }
    primary_keys = dict((await db.execute(text("""
        SELECT t.relname, array_agg(a.attname::text ORDER BY k.position)
        FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        CROSS JOIN LATERAL unnest(c.conkey) WITH ORDINALITY AS k(attnum, position)
        JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum
        WHERE c.connamespace = current_schema()::regnamespace
          AND c.contype = 'p' AND t.relname <> 'alembic_version'
        GROUP BY t.relname
    """))).all())
    assert primary_keys == {
        **{table: ["id"] for table in tables - {"alembic_version", "service_nodes", "service_containers"}},
        "service_nodes": ["service_id", "node_id"],
        "service_containers": ["service_id", "container_id"],
    }
    enums = dict((await db.execute(text("""
        SELECT t.typname, array_agg(e.enumlabel::text ORDER BY e.enumsortorder)
        FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid
        JOIN pg_namespace n ON n.oid = t.typnamespace
        WHERE n.nspname = current_schema()
        GROUP BY t.typname
    """))).all())
    assert enums == {
        "user_role_enum": ["ADMIN", "CLOUD_OPERATOR", "ONPREM_OPERATOR", "SERVICE_OWNER", "VIEWER"],
        "environment_type_enum": ["CLOUD", "ON_PREM"],
        "service_protocol_enum": ["HTTP", "HTTPS", "TCP", "GRPC"],
        "alert_state_enum": ["FIRING", "INHIBITED", "SUPPRESSED", "RESOLVED"],
        "severity_enum": ["CRITICAL", "WARNING", "INFO"],
        "incident_status_enum": ["DETECTED", "ACKNOWLEDGED", "INVESTIGATING", "RESOLVED", "CLOSED"],
        "incident_event_type_enum": ["CREATED", "STATUS_CHANGED", "NOTE_ADDED", "ALERT_LINKED", "REOPENED", "UPDATED"],
    }
    indexes = dict((await db.execute(text("""
        SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = current_schema()
    """))).all())
    expected = {
        "idx_nodes_env_dc_rack": "(environment_id, dc, rack) WHERE (deleted_at IS NULL)",
        "idx_nodes_env_provider_region": "(environment_id, provider, region) WHERE (deleted_at IS NULL)",
        "uq_containers_node_runtime": "(node_id, runtime_id)",
        "uq_services_env_name": "(environment_id, name) WHERE (deleted_at IS NULL)",
        "ix_alert_history_fingerprint": "(fingerprint)",
        "uq_alert_history_occurrence": "(fingerprint, starts_at)",
        "idx_alert_history_fingerprint_status": "(fingerprint, status)",
        "idx_alert_history_env_starts_at": "(environment_id, starts_at DESC)",
        "idx_incidents_env_status_created": "(environment_id, status, created_at DESC)",
        "uq_incident_alerts_pair": "(incident_id, alert_fingerprint)",
        "idx_incident_events_incident_created": "(incident_id, created_at)",
        "idx_audit_logs_request_id": "(request_id)",
    }
    for name, definition in expected.items():
        assert indexes[name].endswith(definition)
        assert indexes[name].startswith("CREATE UNIQUE INDEX") == name.startswith("uq_")


async def test_migrated_schema_defaults_enum_uniqueness_and_cascades(db_session):
    db = db_session
    env = await db.scalar(text("INSERT INTO environments(name,type) VALUES ('test','CLOUD') RETURNING id"))
    await rejected(db, "INSERT INTO environments(name,type) VALUES ('test','CLOUD')", "23505")
    await rejected(db, "INSERT INTO environments(name,type) VALUES ('wrong','cloud')", "22P02")
    await rejected(db, "INSERT INTO environments(name,type) VALUES (NULL,'CLOUD')", "23502")
    node_sql = (
        "INSERT INTO nodes(environment_id,node_id,hostname,ip_address) "
        "VALUES (:env,'node','node',CAST(CAST(:ip AS TEXT) AS INET)) RETURNING id"
    )
    await rejected(db, node_sql, "22P02", env=env, ip="bad-ip")
    await rejected(db, node_sql, "23503", env=uuid4(), ip="10.0.0.1")
    node = await db.scalar(text(node_sql), {"env": env, "ip": "10.0.0.1"})
    await rejected(db, node_sql, "23505", env=env, ip="10.0.0.2")
    container_sql = "INSERT INTO containers(node_id,runtime_id,name) VALUES (:node,'runtime','container')"
    await db.execute(text(container_sql), {"node": node})
    await rejected(db, container_sql, "23505", node=node)
    await db.execute(text("INSERT INTO node_tags(node_id,tag_key,tag_value) VALUES (:node,'rack','r1')"), {"node": node})
    await rejected(db, "INSERT INTO node_tags(node_id,tag_key,tag_value) VALUES (:node,'rack','r2')", "23505", node=node)
    service_sql = "INSERT INTO services(environment_id,name) VALUES (:env,'service') RETURNING id, protocol"
    service, protocol = (await db.execute(text(service_sql), {"env": env})).one()
    assert protocol == "HTTP"
    await rejected(db, service_sql, "23505", env=env)
    await db.execute(text("UPDATE services SET deleted_at=now() WHERE id=:id"), {"id": service})
    active, _ = (await db.execute(text(service_sql), {"env": env})).one()
    assert active != service
    link = "INSERT INTO service_nodes(service_id,node_id) VALUES (:service,:node)"
    await db.execute(text(link), {"service": active, "node": node})
    await rejected(db, link, "23505", service=active, node=node)
    await rejected(db, "DELETE FROM environments WHERE id=:id", "23503", id=env)
    await db.execute(text("DELETE FROM nodes WHERE id=:id"), {"id": node})
    for table in ("node_tags", "containers", "service_nodes"):
        assert await db.scalar(text(f"SELECT count(*) FROM {table}")) == 0


async def test_incident_transition_and_audit_delete_actions(db_session, seed_environments):
    db = db_session
    cloud, onprem = seed_environments["cloud"], seed_environments["onprem"]
    user = await db.scalar(text(
        "INSERT INTO users(username,email,full_name,password_hash) "
        "VALUES ('demo','demo@example.test','Demo','hash') RETURNING id"
    ))
    assert await db.scalar(text("SELECT role FROM users WHERE id=:id"), {"id": user}) == "VIEWER"
    incident = Incident(
        code="INC-001", environment_id=cloud.id, title="CPU", severity="WARNING",
        started_at=datetime.now(UTC), assignee_id=user,
    )
    db.add(incident)
    await db.flush()
    await rejected(db, "UPDATE incidents SET status='RESOLVED' WHERE id=:id", "23514", id=incident.id)
    db.add(AlertHistory(
        fingerprint="a000000000000001", status="FIRING", alertname="CPU", severity="WARNING",
        environment_id=onprem.id, instance="node", summary="CPU", starts_at=incident.started_at,
    ))
    await db.flush()
    await rejected(db, """
        INSERT INTO alert_history (fingerprint, status, alertname, severity, instance, summary, starts_at)
        VALUES ('bad-fingerprint', 'FIRING', 'CPU', 'WARNING', 'node', 'CPU', now())
    """, "23514")
    await rejected(db, """
        INSERT INTO alert_history (fingerprint, status, alertname, severity, instance, summary, starts_at)
        VALUES ('a000000000000099', 'INHIBITED', 'CPU', 'WARNING', 'node', 'CPU', now())
    """, "23514")
    await rejected(db, """
        INSERT INTO notification_channels (name, channel_type) VALUES ('unsupported', 'INVALID')
    """, "23514")
    await rejected(db, """
        INSERT INTO incident_alerts (incident_id, alert_fingerprint, alert_name)
        VALUES (:id, 'a000000000000001', 'CPU')
    """, "23514", id=incident.id)
    await rejected(db, """
        INSERT INTO incident_events (incident_id, event_type) VALUES (:id, 'STATUS_CHANGED')
    """, "23514", id=incident.id)
    savepoint = await db.begin_nested()
    await db.execute(text("UPDATE incidents SET status='INVESTIGATING' WHERE id=:id"), {"id": incident.id})
    assert await db.scalar(text("SELECT count(*) FROM incident_events")) == 1
    await savepoint.rollback()
    assert await db.scalar(text("SELECT count(*) FROM incident_events")) == 0
    started = incident.updated_at
    await db.execute(text("""
        UPDATE incidents SET status='RESOLVED', resolution_note='CPU recovered' WHERE id=:id
    """), {"id": incident.id})
    await db.refresh(incident)
    assert incident.updated_at > started
    assert (await db.execute(text("""
        SELECT from_status, to_status FROM incident_events WHERE incident_id=:id ORDER BY created_at,id
    """), {"id": incident.id})).one() == ("DETECTED", "RESOLVED")
    audit = AuditLog(user_id=user, action="TEST_ACTION", target_resource=f"incident:{incident.id}")
    db.add(audit)
    await db.flush()
    await db.execute(text("DELETE FROM users WHERE id=:id"), {"id": user})
    await db.refresh(audit)
    await db.refresh(incident)
    assert audit.user_id is None and incident.assignee_id is None
    await db.execute(text("DELETE FROM incidents WHERE id=:id"), {"id": incident.id})
    assert await db.scalar(text("SELECT count(*) FROM incident_events")) == 0


async def test_alertmanager_retry_history_and_tstop(client, db_session, seed_environments, monkeypatch):
    token = "test-webhook-token"
    monkeypatch.setattr(settings, "ALERTMANAGER_WEBHOOK_TOKEN", SecretStr(token))
    path = f"{settings.API_V1_STR}/webhooks/alertmanager"
    headers = {"X-Webhook-Token": token}
    start = datetime.now(UTC)
    end = start + timedelta(minutes=2)
    fingerprints = ["a000000000000001", "a000000000000002"]

    def payload(selected, state):
        return {"alerts": [{
            "fingerprint": fingerprint,
            "status": state,
            "labels": {"alertname": "HighCPU", "instance": "aws-web-01", "severity": "warning"},
            "annotations": {"summary": "High CPU usage on aws-web-01"},
            "startsAt": start.isoformat(),
            "endsAt": end.isoformat() if state == "resolved" else None,
        } for fingerprint in selected]}

    assert (await client.post(path, json=payload(fingerprints, "firing"))).status_code == 401
    response = await client.post(path, json=payload(fingerprints, "firing"), headers=headers)
    assert response.status_code == 200, response.text
    assert response.json() == {"status": "accepted", "processed": 2}
    incident = Incident(
        code="INC-002", environment_id=seed_environments["cloud"].id, title="CPU",
        severity="WARNING", started_at=start,
        linked_alerts=[IncidentAlert(alert_fingerprint=fp, alert_name="HighCPU") for fp in fingerprints],
    )
    db_session.add(incident)
    await db_session.flush()
    for index, fingerprint in enumerate(fingerprints):
        response = await client.post(path, json=payload([fingerprint], "resolved"), headers=headers)
        assert response.status_code == 200, response.text
        assert response.json() == {"status": "accepted", "processed": 1}
        await db_session.refresh(incident)
        assert incident.impact_stopped_at == (end if index == 1 else None)
    for state in ("resolved", "firing"):
        response = await client.post(path, json=payload(fingerprints, state), headers=headers)
        assert response.status_code == 200
    history = (await db_session.scalars(select(AlertHistory))).all()
    assert len(history) == 2 and all(row.status == "RESOLVED" for row in history)
    await db_session.execute(text("DELETE FROM nodes WHERE node_id='aws-web-01'"))
    assert await db_session.scalar(text("SELECT count(*) FROM alert_history WHERE node_id IS NULL")) == 2


async def test_environment_patch_audit_matches_request_id(
    client, db_session, seed_environments, monkeypatch
):
    from app.services import environment_service

    async def node_statuses():
        return {}, []

    monkeypatch.setattr(environment_service, "_fetch_node_statuses_from_prometheus", node_statuses)
    cloud = seed_environments["cloud"]
    request_id = uuid4()
    response = await client.patch(
        f"{settings.API_V1_STR}/environments/{cloud.id}",
        headers={"X-Request-ID": str(request_id)}, json={"description": "updated"},
    )
    assert response.status_code == 200
    audit = await db_session.scalar(select(AuditLog))
    assert audit.request_id == UUID(response.headers["X-Request-ID"]) == request_id
    assert audit.target_resource == f"environment:{cloud.id}"
    assert audit.details["before"]["description"] != "updated"
    assert audit.details["after"]["description"] == "updated"
