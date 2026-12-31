-- Development only. Run through the local Compose postgres socket (scripts/README.md).
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path = pg_catalog, public;
SET LOCAL lock_timeout = '5s';

DO $target$
BEGIN
    IF current_database() <> 'infrawatch' OR current_user <> 'infrawatch'
       OR session_user <> current_user OR inet_client_addr() IS NOT NULL THEN
        RAISE EXCEPTION 'Use the local infrawatch Compose database and role';
    END IF;
    IF ARRAY(SELECT version_num::text FROM public.alembic_version)
        NOT IN (ARRAY['0002_integrity'], ARRAY['0003_event_actor']) THEN
        RAISE EXCEPTION 'Expected Alembic revision 0002_integrity or 0003_event_actor';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtext('infrawatch.seed-docker'));
END;
$target$;

-- No credentials. The required hash column contains an invalid marker.
INSERT INTO users (id, username, email, full_name, role, password_hash, is_active) VALUES
    ('f0140015-0005-4ac0-8e10-000000000001', 'qa_admin', 'admin@example.com', 'QA Admin', 'ADMIN', '!', false),
    ('f0140015-0005-4ac0-8e10-000000000002', 'qa_cloud', 'cloud@example.com', 'QA Cloud', 'CLOUD_OPERATOR', '!', true),
    ('f0140015-0005-4ac0-8e10-000000000003', 'qa_dc', 'dc@example.com', 'QA DC', 'ONPREM_OPERATOR', '!', true),
    ('f0140015-0005-4ac0-8e10-000000000004', 'qa_owner', 'owner@example.com', 'QA Service', 'SERVICE_OWNER', '!', true),
    ('f0140015-0005-4ac0-8e10-000000000005', 'qa_viewer', 'viewer@example.com', 'QA Viewer', 'VIEWER', '!', true)
ON CONFLICT (id) DO NOTHING;

INSERT INTO notification_channels (id, name, channel_type, config_json, is_active)
VALUES ('f0140015-0006-4ac0-8e10-000000000001', 'qa-webhook', 'WEBHOOK', '{}', false)
ON CONFLICT (id) DO NOTHING;

-- Keep the UUIDs used in the API-014 and API-015 examples.
DO $inventory$
DECLARE
    dc_env CONSTANT uuid := 'f0140015-0001-4ac0-8e10-00000000000a';
    cloud_env CONSTANT uuid := 'f0140015-0001-4ac0-8e10-00000000000b';
    sample record;
    node_uuid uuid;
    container_uuid uuid;
    service_uuid uuid;
BEGIN
    INSERT INTO environments (id, name, type, metadata) VALUES
        (dc_env, 'qa-svc-env-a', 'ON_PREM', '{"dc":"QA-DC"}'),
        (cloud_env, 'qa-svc-env-b', 'CLOUD', '{"provider":"demo","region":"qa-west"}')
    ON CONFLICT (id) DO NOTHING;

    IF NOT EXISTS (SELECT FROM environments WHERE id = dc_env AND name = 'qa-svc-env-a' AND type = 'ON_PREM')
       OR NOT EXISTS (SELECT FROM environments WHERE id = cloud_env AND name = 'qa-svc-env-b' AND type = 'CLOUD') THEN
        RAISE EXCEPTION 'Seed environment IDs belong to different data';
    END IF;

    FOR sample IN SELECT * FROM (VALUES
        ('a1', dc_env, '192.0.2.31'::inet, 'HTTP', 'http://a1.example.test/health', 'web'),
        ('a2', dc_env, '192.0.2.32'::inet, 'HTTPS', 'https://a2.example.test/health', 'api'),
        ('b1', cloud_env, '198.51.100.31'::inet, 'HTTPS', 'https://b1.example.test/health', 'api'),
        ('b2', cloud_env, '198.51.100.32'::inet, 'TCP', 'tcp://b2.example.test:5432', 'db'),
        ('b3', cloud_env, '198.51.100.33'::inet, 'GRPC', 'grpc://b3.example.test:50051', 'worker')
    ) AS fixture(code, env, ip, protocol, endpoint, component)
    LOOP
        node_uuid := ('f0140015-0002-4ac0-8e10-0000000000' || sample.code)::uuid;
        container_uuid := ('f0140015-0003-4ac0-8e10-0000000000' || sample.code)::uuid;
        service_uuid := ('f0140015-0004-4ac0-8e10-0000000000' || sample.code)::uuid;

        INSERT INTO nodes (id, node_id, environment_id, hostname, ip_address, dc, rack, provider, region)
        VALUES (node_uuid, 'qa-svc-node-' || sample.code, sample.env, 'qa-svc-node-' || sample.code,
                sample.ip, CASE WHEN sample.env = dc_env THEN 'QA-DC' END,
                CASE WHEN sample.env = dc_env THEN 'rack-' || sample.code END,
                CASE WHEN sample.env = cloud_env THEN 'demo' END,
                CASE WHEN sample.env = cloud_env THEN 'qa-west' END)
        ON CONFLICT (id) DO NOTHING;

        IF NOT EXISTS (SELECT FROM nodes WHERE id = node_uuid AND environment_id = sample.env
                       AND node_id = 'qa-svc-node-' || sample.code AND deleted_at IS NULL) THEN
            RAISE EXCEPTION 'Unexpected or deleted node %', node_uuid;
        END IF;

        INSERT INTO node_tags (node_id, tag_key, tag_value)
        VALUES (node_uuid, 'component', sample.component), (node_uuid, 'stage', 'qa')
        ON CONFLICT (node_id, tag_key) DO NOTHING;

        INSERT INTO containers (id, node_id, runtime_id, name, image, started_at)
        VALUES (container_uuid, node_uuid, repeat(sample.code, 32), 'qa-svc-container-' || sample.code,
                'registry.example.test/qa/' || sample.component || ':1', now() - interval '1 day')
        ON CONFLICT (id) DO NOTHING;

        IF NOT EXISTS (SELECT FROM containers WHERE id = container_uuid AND node_id = node_uuid
                       AND runtime_id = repeat(sample.code, 32)) THEN
            RAISE EXCEPTION 'Unexpected container %', container_uuid;
        END IF;

        INSERT INTO services (id, environment_id, name, protocol, endpoint_url)
        VALUES (service_uuid, sample.env, 'qa-svc-' || sample.code,
                sample.protocol::service_protocol_enum, sample.endpoint)
        ON CONFLICT (id) DO NOTHING;

        -- A PATCH may deliberately remove links. Only initialize new services.
        IF FOUND THEN
            INSERT INTO service_nodes (service_id, node_id) VALUES (service_uuid, node_uuid);
            INSERT INTO service_containers (service_id, container_id) VALUES (service_uuid, container_uuid);
        ELSIF NOT EXISTS (SELECT FROM services WHERE id = service_uuid
                          AND environment_id = sample.env AND deleted_at IS NULL) THEN
            RAISE EXCEPTION 'Unexpected or deleted service %', service_uuid;
        END IF;
    END LOOP;
END;
$inventory$;

-- Two independent scenarios. Insert history before linking the incident (scope trigger).
DO $history$
DECLARE
    sample record;
    alert_row alert_history%ROWTYPE;
    incident_uuid uuid;
    operator_uuid uuid;
    detected timestamptz;
BEGIN
    FOR sample IN SELECT * FROM (VALUES
        ('a1', 'QA-INC-001', 'aa00000000000001', 'EndpointUnavailable', 'CRITICAL', false, '03'),
        ('b1', 'QA-INC-002', 'bb00000000000002', 'SlowResponse', 'WARNING', true, '02')
    ) AS fixture(code, incident_code, fingerprint, alertname, severity, recovered, operator_id)
    LOOP
        operator_uuid := ('f0140015-0005-4ac0-8e10-0000000000' || sample.operator_id)::uuid;
        incident_uuid := ('f0140015-0008-4ac0-8e10-0000000000' || sample.code)::uuid;

        INSERT INTO alert_history (id, fingerprint, alertname, severity, status, environment_id,
                                   node_id, service_id, instance, summary, labels, starts_at, ends_at, created_at)
        SELECT ('f0140015-0007-4ac0-8e10-0000000000' || sample.code)::uuid,
               sample.fingerprint, sample.alertname, sample.severity::severity_enum,
               (CASE WHEN sample.recovered THEN 'RESOLVED' ELSE 'FIRING' END)::alert_state_enum,
               n.environment_id, n.id, s.id, n.node_id, 'QA ' || sample.alertname,
               jsonb_build_object('alertname', sample.alertname, 'instance', n.node_id,
                                  'service_id', s.id, 'severity', lower(sample.severity)),
               now() - interval '1 hour', CASE WHEN sample.recovered THEN now() - interval '30 minutes' END,
               now() - interval '59 minutes'
        FROM nodes n JOIN services s ON s.environment_id = n.environment_id
        WHERE n.node_id = 'qa-svc-node-' || sample.code
          AND s.id = ('f0140015-0004-4ac0-8e10-0000000000' || sample.code)::uuid
        ON CONFLICT (id) DO NOTHING;

        SELECT * INTO STRICT alert_row FROM alert_history
        WHERE id = ('f0140015-0007-4ac0-8e10-0000000000' || sample.code)::uuid
          AND fingerprint = sample.fingerprint;
        detected := alert_row.created_at;

        INSERT INTO incidents (id, code, environment_id, title, severity, status, assignee_id,
                               started_at, created_at, acknowledged_at, impact_stopped_at, resolved_at, resolution_note)
        VALUES (incident_uuid, sample.incident_code, alert_row.environment_id, alert_row.summary,
                alert_row.severity, (CASE WHEN sample.recovered THEN 'RESOLVED' ELSE 'DETECTED' END)::incident_status_enum,
                operator_uuid, alert_row.starts_at, detected,
                CASE WHEN sample.recovered THEN detected + interval '5 minutes' END, alert_row.ends_at,
                alert_row.ends_at + interval '5 minutes',
                CASE WHEN sample.recovered THEN 'QA endpoint recovered' END)
        ON CONFLICT (id) DO NOTHING;

        -- Only a new incident needs timeline and audit entries (BIGSERIAL keys).
        IF FOUND THEN
            INSERT INTO incident_alerts (incident_id, alert_fingerprint, alert_name, labels_snapshot, linked_at)
            VALUES (incident_uuid, alert_row.fingerprint, alert_row.alertname, alert_row.labels, detected);

            INSERT INTO incident_events (incident_id, event_type, to_status, created_at)
            VALUES (incident_uuid, 'CREATED', 'DETECTED', detected);
            IF sample.recovered THEN
                INSERT INTO incident_events (incident_id, event_type, from_status, to_status, actor_id, created_at)
                VALUES (incident_uuid, 'STATUS_CHANGED', 'DETECTED', 'ACKNOWLEDGED', operator_uuid,
                        detected + interval '5 minutes'),
                       (incident_uuid, 'STATUS_CHANGED', 'ACKNOWLEDGED', 'RESOLVED', operator_uuid,
                        alert_row.ends_at + interval '5 minutes');
            END IF;

            INSERT INTO audit_logs (action, target_resource, details, request_id, created_at)
            VALUES ('INCIDENT_CREATED', 'incident:' || incident_uuid, '{"source":"qa-seed"}',
                    ('f0140015-0009-4ac0-8e10-0000000000' || sample.code)::uuid, detected);
        END IF;
    END LOOP;
END;
$history$;

COMMIT;
