BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001_inventory

CREATE TYPE alert_state_enum AS ENUM ('FIRING', 'INHIBITED', 'SUPPRESSED', 'RESOLVED');

CREATE TYPE environment_type_enum AS ENUM ('CLOUD', 'ON_PREM');

CREATE TYPE incident_event_type_enum AS ENUM ('CREATED', 'STATUS_CHANGED', 'NOTE_ADDED', 'ALERT_LINKED', 'REOPENED', 'UPDATED');

CREATE TYPE incident_status_enum AS ENUM ('DETECTED', 'ACKNOWLEDGED', 'INVESTIGATING', 'RESOLVED', 'CLOSED');

CREATE TYPE service_protocol_enum AS ENUM ('HTTP', 'HTTPS', 'TCP', 'GRPC');

CREATE TYPE severity_enum AS ENUM ('CRITICAL', 'WARNING', 'INFO');

CREATE TYPE user_role_enum AS ENUM ('ADMIN', 'CLOUD_OPERATOR', 'ONPREM_OPERATOR', 'SERVICE_OWNER', 'VIEWER');

CREATE TABLE environments (
        name VARCHAR(100) NOT NULL,
        type environment_type_enum NOT NULL,
        description TEXT,
        metadata JSONB DEFAULT '{}'::jsonb NOT NULL,
        id UUID DEFAULT gen_random_uuid() NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        UNIQUE (name)
        );

CREATE TABLE notification_channels (
        name VARCHAR(100) NOT NULL,
        channel_type VARCHAR(30) NOT NULL,
        config_json JSONB DEFAULT '{}'::jsonb NOT NULL,
        is_active BOOLEAN DEFAULT true NOT NULL,
        id UUID DEFAULT gen_random_uuid() NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_notification_channels_type CHECK (channel_type IN ('TELEGRAM', 'EMAIL', 'WEBHOOK', 'SLACK')),
        UNIQUE (name)
        );

CREATE TABLE users (
        username VARCHAR(50) NOT NULL,
        email VARCHAR(255) NOT NULL,
        full_name VARCHAR(120) NOT NULL,
        password_hash VARCHAR(255) NOT NULL,
        role user_role_enum DEFAULT 'VIEWER' NOT NULL,
        is_active BOOLEAN DEFAULT true NOT NULL,
        id UUID DEFAULT gen_random_uuid() NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        UNIQUE (username),
        UNIQUE (email)
        );

CREATE TABLE audit_logs (
        id BIGSERIAL NOT NULL,
        user_id UUID,
        action VARCHAR(100) NOT NULL,
        target_resource VARCHAR(120) NOT NULL,
        details JSONB DEFAULT '{}'::jsonb NOT NULL,
        request_id UUID,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
        );

CREATE INDEX idx_audit_logs_request_id ON audit_logs (request_id);

CREATE TABLE incidents (
        code VARCHAR(30) NOT NULL,
        environment_id UUID NOT NULL,
        title VARCHAR(255) NOT NULL,
        description TEXT,
        severity severity_enum NOT NULL,
        status incident_status_enum DEFAULT 'DETECTED' NOT NULL,
        assignee_id UUID,
        created_by UUID,
        resolution_note TEXT,
        started_at TIMESTAMP WITH TIME ZONE NOT NULL,
        acknowledged_at TIMESTAMP WITH TIME ZONE,
        impact_stopped_at TIMESTAMP WITH TIME ZONE,
        resolved_at TIMESTAMP WITH TIME ZONE,
        closed_at TIMESTAMP WITH TIME ZONE,
        id UUID DEFAULT gen_random_uuid() NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_incidents_resolution_note CHECK (status <> 'RESOLVED' OR (resolution_note IS NOT NULL AND length(btrim(resolution_note)) >= 5)),
        UNIQUE (code),
        FOREIGN KEY(environment_id) REFERENCES environments (id),
        FOREIGN KEY(assignee_id) REFERENCES users (id) ON DELETE SET NULL,
        FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL
        );

CREATE INDEX idx_incidents_env_status_created ON incidents (environment_id, status, created_at DESC);

CREATE TABLE nodes (
        node_id VARCHAR(120) NOT NULL,
        environment_id UUID NOT NULL,
        hostname VARCHAR(255) NOT NULL,
        ip_address INET NOT NULL,
        provider VARCHAR(50),
        region VARCHAR(80),
        dc VARCHAR(80),
        rack VARCHAR(80),
        os_info VARCHAR(150),
        agent_version VARCHAR(50),
        metadata JSONB DEFAULT '{}'::jsonb NOT NULL,
        is_monitored BOOLEAN DEFAULT true NOT NULL,
        last_seen_at TIMESTAMP WITH TIME ZONE,
        id UUID DEFAULT gen_random_uuid() NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        deleted_at TIMESTAMP WITH TIME ZONE,
        PRIMARY KEY (id),
        UNIQUE (node_id),
        FOREIGN KEY(environment_id) REFERENCES environments (id)
        );

CREATE INDEX idx_nodes_env_dc_rack ON nodes (environment_id, dc, rack) WHERE deleted_at IS NULL;

CREATE INDEX idx_nodes_env_provider_region ON nodes (environment_id, provider, region) WHERE deleted_at IS NULL;

CREATE TABLE services (
        environment_id UUID NOT NULL,
        name VARCHAR(120) NOT NULL,
        protocol service_protocol_enum DEFAULT 'HTTP' NOT NULL,
        endpoint_url VARCHAR(500),
        description TEXT,
        is_monitored BOOLEAN DEFAULT true NOT NULL,
        id UUID DEFAULT gen_random_uuid() NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        deleted_at TIMESTAMP WITH TIME ZONE,
        PRIMARY KEY (id),
        FOREIGN KEY(environment_id) REFERENCES environments (id)
        );

CREATE UNIQUE INDEX uq_services_env_name ON services (environment_id, name) WHERE deleted_at IS NULL;

CREATE TABLE alert_history (
        fingerprint VARCHAR(64) NOT NULL,
        alertname VARCHAR(150) NOT NULL,
        severity severity_enum NOT NULL,
        status alert_state_enum NOT NULL,
        environment_id UUID,
        node_id UUID,
        service_id UUID,
        instance VARCHAR(255) NOT NULL,
        summary TEXT NOT NULL,
        description TEXT,
        labels JSONB DEFAULT '{}'::jsonb NOT NULL,
        annotations JSONB DEFAULT '{}'::jsonb NOT NULL,
        starts_at TIMESTAMP WITH TIME ZONE NOT NULL,
        ends_at TIMESTAMP WITH TIME ZONE,
        id UUID DEFAULT gen_random_uuid() NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_alert_history_status CHECK (status IN ('FIRING', 'RESOLVED')),
        CONSTRAINT ck_alert_history_fingerprint CHECK (fingerprint ~ '^[0-9A-Fa-f]{16}$'),
        CONSTRAINT uq_alert_history_occurrence UNIQUE (fingerprint, starts_at),
        FOREIGN KEY(environment_id) REFERENCES environments (id) ON DELETE SET NULL,
        FOREIGN KEY(node_id) REFERENCES nodes (id) ON DELETE SET NULL,
        FOREIGN KEY(service_id) REFERENCES services (id) ON DELETE SET NULL
        );

CREATE INDEX idx_alert_history_env_starts_at ON alert_history (environment_id, starts_at DESC);

CREATE INDEX idx_alert_history_fingerprint_status ON alert_history (fingerprint, status);

CREATE INDEX ix_alert_history_fingerprint ON alert_history (fingerprint);

CREATE TABLE containers (
        node_id UUID NOT NULL,
        runtime_id VARCHAR(128) NOT NULL,
        name VARCHAR(255) NOT NULL,
        image VARCHAR(255),
        started_at TIMESTAMP WITH TIME ZONE,
        id UUID DEFAULT gen_random_uuid() NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(node_id) REFERENCES nodes (id) ON DELETE CASCADE
        );

CREATE UNIQUE INDEX uq_containers_node_runtime ON containers (node_id, runtime_id);

CREATE TABLE incident_alerts (
        incident_id UUID NOT NULL,
        alert_fingerprint VARCHAR(64) NOT NULL,
        alert_name VARCHAR(150) NOT NULL,
        labels_snapshot JSONB DEFAULT '{}'::jsonb NOT NULL,
        linked_by UUID,
        linked_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        id UUID DEFAULT gen_random_uuid() NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(incident_id) REFERENCES incidents (id) ON DELETE CASCADE,
        FOREIGN KEY(linked_by) REFERENCES users (id) ON DELETE SET NULL
        );

CREATE UNIQUE INDEX uq_incident_alerts_pair ON incident_alerts (incident_id, alert_fingerprint);

CREATE TABLE incident_events (
        id BIGSERIAL NOT NULL,
        incident_id UUID NOT NULL,
        event_type incident_event_type_enum NOT NULL,
        from_status incident_status_enum,
        to_status incident_status_enum,
        note TEXT,
        actor_id UUID,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_incident_events_transition CHECK (event_type NOT IN ('STATUS_CHANGED', 'REOPENED') OR (from_status IS NOT NULL AND to_status IS NOT NULL AND from_status <> to_status)),
        FOREIGN KEY(incident_id) REFERENCES incidents (id) ON DELETE CASCADE,
        FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL
        );

CREATE INDEX idx_incident_events_incident_created ON incident_events (incident_id, created_at ASC);

CREATE TABLE node_tags (
        node_id UUID NOT NULL,
        tag_key VARCHAR(80) NOT NULL,
        tag_value VARCHAR(255) NOT NULL,
        id UUID DEFAULT gen_random_uuid() NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_node_tags_node_key UNIQUE (node_id, tag_key),
        FOREIGN KEY(node_id) REFERENCES nodes (id) ON DELETE CASCADE
        );

CREATE TABLE service_nodes (
        service_id UUID NOT NULL,
        node_id UUID NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (service_id, node_id),
        FOREIGN KEY(service_id) REFERENCES services (id) ON DELETE CASCADE,
        FOREIGN KEY(node_id) REFERENCES nodes (id) ON DELETE CASCADE
        );

CREATE TABLE service_containers (
        service_id UUID NOT NULL,
        container_id UUID NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (service_id, container_id),
        FOREIGN KEY(service_id) REFERENCES services (id) ON DELETE CASCADE,
        FOREIGN KEY(container_id) REFERENCES containers (id) ON DELETE CASCADE
        );

INSERT INTO alembic_version (version_num) VALUES ('0001_inventory') RETURNING alembic_version.version_num;

-- Running upgrade 0001_inventory -> 0002_integrity

CREATE FUNCTION infrawatch_touch_updated_at() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            NEW.updated_at := statement_timestamp();
            RETURN NEW;
        END
        $$;

CREATE TRIGGER infrawatch_touch_updated_at BEFORE UPDATE ON users
            FOR EACH ROW EXECUTE FUNCTION infrawatch_touch_updated_at();

CREATE TRIGGER infrawatch_touch_updated_at BEFORE UPDATE ON environments
            FOR EACH ROW EXECUTE FUNCTION infrawatch_touch_updated_at();

CREATE TRIGGER infrawatch_touch_updated_at BEFORE UPDATE ON nodes
            FOR EACH ROW EXECUTE FUNCTION infrawatch_touch_updated_at();

CREATE TRIGGER infrawatch_touch_updated_at BEFORE UPDATE ON containers
            FOR EACH ROW EXECUTE FUNCTION infrawatch_touch_updated_at();

CREATE TRIGGER infrawatch_touch_updated_at BEFORE UPDATE ON services
            FOR EACH ROW EXECUTE FUNCTION infrawatch_touch_updated_at();

CREATE TRIGGER infrawatch_touch_updated_at BEFORE UPDATE ON incidents
            FOR EACH ROW EXECUTE FUNCTION infrawatch_touch_updated_at();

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
        $$;

CREATE TRIGGER infrawatch_check_incident_alert_scope
        BEFORE INSERT OR UPDATE OF incident_id, alert_fingerprint ON incident_alerts
        FOR EACH ROW EXECUTE FUNCTION infrawatch_check_incident_alert_scope();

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
        $$;

CREATE TRIGGER infrawatch_record_incident_transition
        AFTER UPDATE OF status ON incidents FOR EACH ROW
        WHEN (OLD.status IS DISTINCT FROM NEW.status)
        EXECUTE FUNCTION infrawatch_record_incident_transition();

UPDATE alembic_version SET version_num='0002_integrity' WHERE alembic_version.version_num = '0001_inventory';

-- Running upgrade 0002_integrity -> 0003_event_actor

CREATE OR REPLACE FUNCTION infrawatch_record_incident_transition() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO incident_events (incident_id, event_type, from_status, to_status, note, actor_id, created_at)
            VALUES (
                NEW.id,
                CASE WHEN OLD.status IN ('RESOLVED', 'CLOSED')
                      AND NEW.status NOT IN ('RESOLVED', 'CLOSED')
                     THEN 'REOPENED'::incident_event_type_enum
                     ELSE 'STATUS_CHANGED'::incident_event_type_enum END,
                OLD.status, NEW.status,
                CASE WHEN NEW.status = 'RESOLVED' THEN NEW.resolution_note END,
                NULLIF(current_setting('infrawatch.actor_id', true), '')::uuid, statement_timestamp()
            );
            RETURN NEW;
        END
        $$;

UPDATE alembic_version SET version_num='0003_event_actor' WHERE alembic_version.version_num = '0002_integrity';

COMMIT;
