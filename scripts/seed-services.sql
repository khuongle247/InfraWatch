-- API-014 / API-015. See docs/api/service_seed.md for the private local targets.
\set ON_ERROR_STOP on
\if :{?private_local}
\else
    \set private_local no
\endif

BEGIN;
SET LOCAL infrawatch.private_local = :'private_local';
SET LOCAL lock_timeout = '5s';
SET LOCAL search_path = pg_catalog;

DO $check_target$
DECLARE
    local_dev CONSTANT boolean := current_database() = 'InfraWatch';
    expected_revisions CONSTANT text[] := CASE WHEN local_dev THEN ARRAY['0001']
        ELSE ARRAY['0002_integrity', '0003_event_actor'] END;
BEGIN
    -- A local socket/loopback alone cannot establish that the database is private.
    IF current_setting('infrawatch.private_local') <> (CASE WHEN local_dev THEN 'InfraWatch' ELSE 'yes' END)
       OR (inet_client_addr() IS NOT NULL AND inet_client_addr() NOT IN ('127.0.0.1', '::1'))
       OR (inet_server_addr() IS NOT NULL AND inet_server_addr() NOT IN ('127.0.0.1', '::1'))
    THEN
        RAISE EXCEPTION 'Confirm a private local test database and connect locally';
    END IF;

    IF session_user <> current_user OR NOT (
        (current_database() = 'infra_watch_clean' AND current_user = 'infrawatch_clean')
        OR (current_database() IN ('infra_watch_test', 'InfraWatch') AND current_user = (
            SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname = current_database()
        ))
    ) THEN
        RAISE EXCEPTION 'Unexpected database or role for the Service seed';
    END IF;

    IF to_regclass('public.alembic_version') IS NULL THEN
        RAISE EXCEPTION 'Missing public.alembic_version';
    END IF;
    IF (SELECT count(*) <> 1 OR NOT bool_and(version_num::text = ANY(expected_revisions))
        FROM public.alembic_version) THEN
        RAISE EXCEPTION 'Service seed requires one of the Alembic revisions %', expected_revisions;
    END IF;
END;
$check_target$;

DO $seed$
DECLARE
    env_a CONSTANT uuid := 'f0140015-0001-4ac0-8e10-00000000000a';
    env_b CONSTANT uuid := 'f0140015-0001-4ac0-8e10-00000000000b';
    missing_ids CONSTANT uuid[] := ARRAY[
        'f0140015-0001-4ac0-8e10-ffffffffffff',
        'f0140015-0002-4ac0-8e10-ffffffffffff',
        'f0140015-0003-4ac0-8e10-ffffffffffff',
        'f0140015-0004-4ac0-8e10-ffffffffffff'
    ]::uuid[];
    r record;
BEGIN
    IF EXISTS (
        SELECT 1 FROM public.environments WHERE id = ANY(missing_ids)
        UNION ALL SELECT 1 FROM public.nodes WHERE id = ANY(missing_ids)
        UNION ALL SELECT 1 FROM public.containers WHERE id = ANY(missing_ids)
        UNION ALL SELECT 1 FROM public.services WHERE id = ANY(missing_ids)
    ) THEN
        RAISE EXCEPTION 'A UUID reserved for missing references already exists';
    END IF;

    INSERT INTO public.environments (id, name, type)
    VALUES (env_a, 'qa-svc-env-a', 'ON_PREM'), (env_b, 'qa-svc-env-b', 'CLOUD')
    ON CONFLICT (id) DO NOTHING;

    IF NOT EXISTS (SELECT 1 FROM public.environments WHERE id = env_a AND name = 'qa-svc-env-a' AND type = 'ON_PREM')
       OR NOT EXISTS (SELECT 1 FROM public.environments WHERE id = env_b AND name = 'qa-svc-env-b' AND type = 'CLOUD')
    THEN
        RAISE EXCEPTION 'Environment UUID conflicts with the Service seed';
    END IF;

    FOR r IN
        SELECT * FROM (VALUES
            ('a1', env_a, '192.0.2.31'::inet,
             'f0140015-0002-4ac0-8e10-0000000000a1'::uuid,
             'f0140015-0003-4ac0-8e10-0000000000a1'::uuid,
             'f0140015-0004-4ac0-8e10-0000000000a1'::uuid,
             'HTTP'::public.service_protocol_enum, 'http://a1.example.test/health'),
            ('a2', env_a, '192.0.2.32'::inet,
             'f0140015-0002-4ac0-8e10-0000000000a2'::uuid,
             'f0140015-0003-4ac0-8e10-0000000000a2'::uuid,
             'f0140015-0004-4ac0-8e10-0000000000a2'::uuid,
             'HTTPS'::public.service_protocol_enum, 'https://a2.example.test/health'),
            ('b1', env_b, '198.51.100.31'::inet,
             'f0140015-0002-4ac0-8e10-0000000000b1'::uuid,
             'f0140015-0003-4ac0-8e10-0000000000b1'::uuid,
             'f0140015-0004-4ac0-8e10-0000000000b1'::uuid,
             'HTTPS'::public.service_protocol_enum, 'https://b1.example.test/health')
        ) AS sample(code, env_id, ip, node_uuid, container_uuid, service_uuid, protocol, endpoint)
    LOOP
        -- node_id is the business key here. Both foreign keys below use nodes.id.
        INSERT INTO public.nodes (id, node_id, environment_id, hostname, ip_address)
        VALUES (r.node_uuid, 'qa-svc-node-' || r.code, r.env_id, 'qa-svc-node-' || r.code, r.ip)
        ON CONFLICT (id) DO NOTHING;

        INSERT INTO public.containers (id, node_id, runtime_id, name)
        VALUES (r.container_uuid, r.node_uuid, repeat(r.code, 32), 'qa-svc-container-' || r.code)
        ON CONFLICT (id) DO NOTHING;

        INSERT INTO public.services (id, environment_id, name, protocol, endpoint_url)
        VALUES (r.service_uuid, r.env_id, 'qa-svc-' || r.code, r.protocol, r.endpoint)
        ON CONFLICT (id) DO NOTHING;

        -- Only initialize mappings for a newly inserted service. Never undo a PATCH.
        IF FOUND THEN
            INSERT INTO public.service_nodes (service_id, node_id)
            VALUES (r.service_uuid, r.node_uuid);
            INSERT INTO public.service_containers (service_id, container_id)
            VALUES (r.service_uuid, r.container_uuid);
        END IF;

        IF NOT EXISTS (
            SELECT 1
            FROM public.services s
            JOIN public.service_nodes sn ON sn.service_id = s.id
            JOIN public.nodes n ON n.id = sn.node_id AND n.environment_id = s.environment_id
            JOIN public.service_containers sc ON sc.service_id = s.id
            JOIN public.containers c ON c.id = sc.container_id AND c.node_id = n.id
            WHERE s.id = r.service_uuid AND s.environment_id = r.env_id
              AND s.name = 'qa-svc-' || r.code AND s.deleted_at IS NULL
              AND s.protocol = r.protocol AND s.endpoint_url = r.endpoint
              AND n.id = r.node_uuid AND n.node_id = 'qa-svc-node-' || r.code
              AND n.hostname = n.node_id AND n.ip_address = r.ip AND n.deleted_at IS NULL
              AND c.id = r.container_uuid AND c.name = 'qa-svc-container-' || r.code
              AND c.runtime_id = repeat(r.code, 32)
        ) OR EXISTS (
            SELECT 1 FROM public.service_nodes WHERE service_id = r.service_uuid AND node_id <> r.node_uuid
        ) OR EXISTS (
            SELECT 1 FROM public.service_containers WHERE service_id = r.service_uuid AND container_id <> r.container_uuid
        ) THEN
            RAISE EXCEPTION 'Service fixture % conflicts with existing data or mappings', r.code;
        END IF;
    END LOOP;
END;
$seed$;

COMMIT;
