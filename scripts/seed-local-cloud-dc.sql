\set ON_ERROR_STOP on

BEGIN;

DO $check_target$
BEGIN
    IF current_database() <> 'infra_watch_clean' OR current_user <> 'infrawatch_clean' THEN
        RAISE EXCEPTION 'Seed requires infra_watch_clean and the infrawatch_clean role';
    END IF;

    IF to_regclass('public.alembic_version') IS NULL THEN
        RAISE EXCEPTION 'Run the InfraWatch migrations before seeding';
    END IF;

    IF ARRAY(SELECT version_num::text FROM public.alembic_version ORDER BY version_num)
        NOT IN (ARRAY['0002_integrity'], ARRAY['0003_event_actor']) THEN
        RAISE EXCEPTION 'Seed requires Alembic revision 0002_integrity or 0003_event_actor';
    END IF;
END;
$check_target$;

CREATE TEMP TABLE seed_environments ON COMMIT DROP AS
SELECT * FROM (VALUES
    ('Local Server', 'ON_PREM'::public.environment_type_enum, 'Local test host', '{}'::jsonb),
    ('AWS Cloud',    'CLOUD'::public.environment_type_enum,   'Sample AWS environment', '{"provider":"aws","region":"ap-southeast-1"}'::jsonb),
    ('HCM Core DC',  'ON_PREM'::public.environment_type_enum, 'Sample data center', '{"dc":"DC-HCM-01"}'::jsonb)
) AS sample(name, type, description, metadata);

CREATE TEMP TABLE seed_nodes ON COMMIT DROP AS
SELECT * FROM (VALUES
    ('local-node-01', 'Local Server', '127.0.0.1'::inet,  NULL,  NULL,             NULL,        NULL),
    ('aws-web-01',    'AWS Cloud',    '10.0.1.10'::inet,  'aws', 'ap-southeast-1', NULL,        NULL),
    ('aws-db-01',     'AWS Cloud',    '10.0.1.11'::inet,  'aws', 'ap-southeast-1', NULL,        NULL),
    ('dc-web-01',     'HCM Core DC',  '10.20.1.10'::inet, NULL,  NULL,             'DC-HCM-01', 'RACK-A01'),
    ('dc-db-01',      'HCM Core DC',  '10.20.2.10'::inet, NULL,  NULL,             'DC-HCM-01', 'RACK-A02')
) AS sample(node_id, environment_name, ip_address, provider, region, dc, rack);

INSERT INTO public.environments (name, type, description, metadata)
SELECT name, type, description, metadata
FROM pg_temp.seed_environments
ON CONFLICT (name) DO NOTHING;

INSERT INTO public.nodes (node_id, environment_id, hostname, ip_address, provider, region, dc, rack)
SELECT s.node_id, e.id, s.node_id, s.ip_address, s.provider, s.region, s.dc, s.rack
FROM pg_temp.seed_nodes AS s
JOIN public.environments AS e ON e.name = s.environment_name
ON CONFLICT (node_id) DO NOTHING;

DO $check_seed$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM pg_temp.seed_environments AS s
        LEFT JOIN public.environments AS e ON e.name = s.name
        WHERE e.type IS DISTINCT FROM s.type OR (e.metadata @> s.metadata) IS NOT TRUE
    ) THEN
        RAISE EXCEPTION 'An existing environment conflicts with the seed data';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM pg_temp.seed_nodes AS s
        LEFT JOIN public.nodes AS n ON n.node_id = s.node_id
        LEFT JOIN public.environments AS e ON e.id = n.environment_id
        WHERE (e.name, n.hostname, n.ip_address, n.provider, n.region, n.dc, n.rack)
              IS DISTINCT FROM (s.environment_name, s.node_id, s.ip_address, s.provider, s.region, s.dc, s.rack)
           OR n.deleted_at IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'An existing node conflicts with the seed data';
    END IF;
END;
$check_seed$;

COMMIT;
