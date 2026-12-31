-- InfraWatch VM lab, 2026-12-26. Source: docs/api/asset-inventory.md.
-- Run via psql on the Compose postgres socket. No QA seed prerequisite.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path = pg_catalog, pg_temp;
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

-- Stage the inventory by business key. Temporary FKs also catch typos before any writes.
CREATE TEMP TABLE demo_env (
    id uuid PRIMARY KEY, name text UNIQUE NOT NULL,
    type public.environment_type_enum NOT NULL, metadata jsonb NOT NULL
) ON COMMIT DROP;

INSERT INTO demo_env (id, name, type, metadata) VALUES
    ('1788ccb4-5e5d-4258-918f-b2dc8dfd23e7', 'local', 'ON_PREM', '{"provider":"local-virtualization","simulation":false}'),
    ('6fc0b7d4-9a99-4ed1-b764-189f288a3a54', 'cloud', 'CLOUD', '{"provider":"vmware-lab","simulation":true,"region":"lab-region-01"}'),
    ('649a667c-d967-472a-8e3e-1ab6a550a4e4', 'dc', 'ON_PREM', '{"provider":"vmware-lab","simulation":true,"dc":"lab-dc-01"}');

CREATE TEMP TABLE demo_node (
    id uuid PRIMARY KEY, node_id text UNIQUE NOT NULL, env text NOT NULL REFERENCES demo_env(name),
    hostname text NOT NULL, ip_address inet NOT NULL, os_info text NOT NULL,
    zone text, rack text, workload_mode text
) ON COMMIT DROP;

INSERT INTO demo_node (id, node_id, env, hostname, ip_address, os_info, zone, rack, workload_mode) VALUES
    ('28924f0e-df1b-41fb-909b-22608266f055', 'monitoring-vm-01', 'local', 'infrawatch-server', '100.107.180.58', 'Ubuntu 26.04.1 LTS', NULL, NULL, NULL),
    ('806c54e9-6805-4f00-a5e2-49e62f04cb4d', 'cloud-instance-01', 'cloud', '28c5f622575d', '172.18.0.14', 'Debian 13.8 (trixie)', 'lab-zone-01', NULL, 'replay'),
    ('4cc5d680-bc1e-4c90-8c6f-67fe7c9a8c92', 'cloud-instance-02', 'cloud', 'a75a6e69f92a', '172.18.0.5', 'Debian 13.8 (trixie)', 'lab-zone-02', NULL, 'baseline'),
    ('7be142b9-226b-4bb7-988c-77318cf96bc1', 'dc-node-01', 'dc', '071f140f24ce', '172.18.0.10', 'Debian 13.8 (trixie)', NULL, 'lab-rack-01', 'replay'),
    ('7968cbb2-8413-4dad-b1d3-33040a0aa0a1', 'dc-node-02', 'dc', 'eeb11ad97c4f', '172.18.0.13', 'Debian 13.8 (trixie)', NULL, 'lab-rack-02', 'baseline');

-- Stable tag UUIDs even on a fresh database. Use the node UUID and key, never the value.
CREATE TEMP TABLE demo_tag ON COMMIT DROP AS
SELECT md5('infrawatch/demo/' || n.id::text || '/' || t.key)::uuid AS id,
       n.id AS node_id, t.key AS tag_key, t.value AS tag_value
FROM demo_node n
CROSS JOIN LATERAL jsonb_each_text(jsonb_strip_nulls(jsonb_build_object(
    'site', 'lab-site-01', 'cluster', 'infrawatch-lab',
    'simulation', CASE WHEN n.env <> 'local' THEN true END,
    'entity_type', CASE n.env WHEN 'cloud' THEN 'cloud_instance' WHEN 'dc' THEN 'dc_node' END,
    'workload_mode', n.workload_mode, 'zone', n.zone
))) t;

CREATE TEMP TABLE demo_container (
    id uuid PRIMARY KEY, name text UNIQUE NOT NULL, host text NOT NULL REFERENCES demo_node(node_id),
    image text NOT NULL, runtime_id text UNIQUE NOT NULL CHECK (runtime_id ~ '^[0-9a-f]{64}$')
) ON COMMIT DROP;

INSERT INTO demo_container (id, name, host, image, runtime_id) VALUES
    ('ae957797-1c01-4285-b9bc-4353817536e7', 'infrawatch-alertmanager', 'monitoring-vm-01', 'prom/alertmanager:v0.28.1',
     '35ed387ebd658098d90c4c4455b48794dca8aef2780b5dae6801d9ab894e9c2d'),
    ('35731c09-8457-438b-983b-70cea7a019a4', 'infrawatch-backend', 'monitoring-vm-01', 'infrawatch-backend',
     '83aeaa46ec1ae8730eed94a678a902a1d38ec6d41fc36b2d036eda4d07de20fd'),
    ('e1c91fcb-a1dc-472c-b02c-2cb3fe7fd08f', 'infrawatch-blackbox-exporter', 'monitoring-vm-01', 'prom/blackbox-exporter:v0.25.0',
     'd8309c2251f48d119591f6daffb1b6ede21f4b7e26ba5be6f761d2d948755595'),
    ('82b26965-6a70-4709-ad74-35c3a1e19730', 'infrawatch-cadvisor', 'monitoring-vm-01', 'ghcr.io/google/cadvisor:v0.61.1',
     '3b8d6160d22da5ebe5085b1a79872d8ea3eb04b7be2137fa3d411aee230f8472'),
    ('1824adbc-2c8f-418a-93b4-0840a16f641b', 'infrawatch-frontend', 'monitoring-vm-01', 'infrawatch-frontend',
     '905923ac307a56b406aaf665d82cb125d28dab33d2770276ef353d2ec68eefbd'),
    ('ba2a673f-44a7-4a45-b0c8-1384480a0cd5', 'infrawatch-grafana', 'monitoring-vm-01', 'grafana/grafana:10.4.2',
     'd6602948040228bb331980ad3460fad391b2eecb106249b8eeb4a8050a599a6f'),
    ('f9225914-0ace-45d6-ab21-5c5f18de6529', 'infrawatch-node-exporter', 'monitoring-vm-01', 'prom/node-exporter:v1.8.1',
     '60dfbb75c62cf1a4cb9c5e19c7630eef544081bd711d2af70bc8c801f596a9f6'),
    ('59ef6e1c-d4e0-4e58-bb11-d66fbf1f01fc', 'infrawatch-postgres-1', 'monitoring-vm-01', 'postgres:17',
     '6cbb730376e6ad5664dff3dab3c8a7e9e54b0b1dabacfd7476b450f3767a701a'),
    ('440e5fa6-2c4e-49bb-b49d-8942bf888e41', 'infrawatch-prometheus', 'monitoring-vm-01', 'prom/prometheus:v2.52.0',
     '86d33c9b499b90c04d9d32b2f0eb4db58bfa913fd3ae2a3c83a5908192d83fa3'),
    ('f790ae79-c9c2-4820-8fd3-6f97655464e6', 'infrawatch-cloud-instance-01', 'cloud-instance-01', 'infrawatch-simulation:0.1.0',
     '28c5f622575da111dcaded6432d3dcc2b9cf144f077dbf0fd4f3cb75227badab'),
    ('9d91a05d-4869-442a-bfaa-f3f83e9e0b32', 'infrawatch-cloud-instance-02', 'cloud-instance-02', 'infrawatch-simulation:0.1.0',
     'a75a6e69f92a6a7190303d7006920adcbde5dbd8a2a165ddae8957ebd5d498ed'),
    ('fbb37bd4-8287-47b4-bfcb-8f822647be80', 'infrawatch-dc-node-01', 'dc-node-01', 'infrawatch-simulation:0.1.0',
     '071f140f24ce9db0896fce76ed3401467e238f5c72baf0e8063f13baba40c6b2'),
    ('d676b01e-0a8b-40e6-a0e4-9471e13e6300', 'infrawatch-dc-node-02', 'dc-node-02', 'infrawatch-simulation:0.1.0',
     'eeb11ad97c4fc7e8338f653df0919409fd6420c6c506912a70b7cb6e9a9d428a');

-- Derive both links and the environment from the same container.
CREATE TEMP TABLE demo_service (
    id uuid PRIMARY KEY, name text UNIQUE NOT NULL,
    container text UNIQUE NOT NULL REFERENCES demo_container(name),
    protocol public.service_protocol_enum NOT NULL, endpoint_url text UNIQUE NOT NULL
) ON COMMIT DROP;

INSERT INTO demo_service (id, name, container, protocol, endpoint_url) VALUES
    ('39bc1207-9f9f-4844-b201-d41d225b8bf9', 'infrawatch-backend', 'infrawatch-backend', 'HTTP', 'http://backend:8000/health'),
    ('fcd5809d-91be-488d-b526-52c05b3b2e83', 'infrawatch-frontend', 'infrawatch-frontend', 'HTTP', 'http://frontend:80/'),
    ('ac9e4266-470b-4ff1-8f26-16527b360a0e', 'infrawatch-prometheus', 'infrawatch-prometheus', 'HTTP', 'http://prometheus:9090/-/healthy'),
    ('6e6a83fc-2c63-48ae-947a-da7a36d841ac', 'infrawatch-grafana', 'infrawatch-grafana', 'HTTP', 'http://grafana:3000/api/health'),
    ('2ff5fec7-64c4-424a-bcd1-054d6c72dc45', 'cloud-instance-01', 'infrawatch-cloud-instance-01', 'HTTP', 'http://cloud-instance-01:8001/health'),
    ('0d0b4281-ae49-4672-9a99-fb27666b54d4', 'cloud-instance-02', 'infrawatch-cloud-instance-02', 'HTTP', 'http://cloud-instance-02:8001/health'),
    ('ea89566c-699b-4b39-860f-9c32937f7c57', 'dc-node-01', 'infrawatch-dc-node-01', 'HTTP', 'http://dc-node-01:8001/health'),
    ('ea1de405-c178-4bcb-b4f6-74ea51b19f73', 'dc-node-02', 'infrawatch-dc-node-02', 'HTTP', 'http://dc-node-02:8001/health'),
    ('70e57af7-bbf3-4928-883c-9905a7ebeb20', 'infrawatch-node-exporter', 'infrawatch-node-exporter', 'TCP', 'node-exporter:9100'),
    ('53771c1a-8ef7-4334-8d39-35e3ee3ab6c3', 'infrawatch-cadvisor', 'infrawatch-cadvisor', 'TCP', 'cadvisor:8080'),
    ('938dbf6b-56c0-428c-97e1-dd8b337f9396', 'infrawatch-alertmanager', 'infrawatch-alertmanager', 'TCP', 'alertmanager:9093'),
    ('4c48566f-5287-497b-81c5-60eaa4ecc978', 'infrawatch-blackbox-exporter', 'infrawatch-blackbox-exporter', 'TCP', 'blackbox-exporter:9115');

CREATE TEMP TABLE demo_map ON COMMIT DROP AS
SELECT s.*, c.id AS container_id, n.id AS node_id, e.id AS environment_id
FROM demo_service s
JOIN demo_container c ON c.name = s.container
JOIN demo_node n ON n.node_id = c.host
JOIN demo_env e ON e.name = n.env;

-- Keep identity checks valid until commit, including names and endpoints without unique indexes.
LOCK TABLE public.environments, public.nodes, public.node_tags, public.containers, public.services
    IN SHARE ROW EXCLUSIVE MODE;

DO $check$
BEGIN
    IF (SELECT count(*) FROM demo_env) <> 3 OR (SELECT count(*) FROM demo_node) <> 5
       OR (SELECT count(*) FROM demo_tag) <> 24 OR (SELECT count(*) FROM demo_container) <> 13
       OR (SELECT count(*) FROM demo_map) <> 12 THEN
        RAISE EXCEPTION 'Incomplete demo inventory';
    END IF;

    -- The database UNIQUE constraints reject a business key held by another UUID.
    -- Also refuse a reserved UUID that identifies a different or soft-deleted asset.
    IF EXISTS (
        SELECT FROM demo_env d JOIN public.environments e USING (id)
        WHERE (e.name, e.type) IS DISTINCT FROM (d.name, d.type)
    ) THEN
        RAISE EXCEPTION 'Demo environment identity conflict';
    END IF;
    IF EXISTS (
        SELECT FROM demo_node d JOIN demo_env e ON e.name = d.env JOIN public.nodes n ON n.id = d.id
        WHERE (n.node_id, n.environment_id) IS DISTINCT FROM (d.node_id, e.id) OR n.deleted_at IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'Demo node identity conflict or deleted node';
    END IF;
    IF EXISTS (
        SELECT FROM demo_tag d JOIN public.node_tags t USING (node_id, tag_key)
        WHERE t.id <> d.id
    ) THEN
        RAISE EXCEPTION 'Demo tag already has another UUID';
    END IF;
    IF EXISTS (
        SELECT FROM demo_container d JOIN demo_node n ON n.node_id = d.host
        JOIN public.containers c ON c.id = d.id OR (c.node_id = n.id AND c.name = d.name)
        WHERE (c.id, c.node_id, c.name) IS DISTINCT FROM (d.id, n.id, d.name)
    ) THEN
        RAISE EXCEPTION 'Demo container identity conflict';
    END IF;
    IF EXISTS (
        SELECT FROM demo_map d JOIN public.services s
          ON s.id = d.id OR (s.environment_id = d.environment_id AND s.endpoint_url = d.endpoint_url
                             AND s.deleted_at IS NULL)
        WHERE (s.id, s.environment_id, s.name) IS DISTINCT FROM (d.id, d.environment_id, d.name)
           OR s.deleted_at IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'Demo service identity conflict, reused endpoint or deleted service';
    END IF;
END;
$check$;

-- Update only managed fields. Skip unchanged rows to preserve updated_at.
INSERT INTO public.environments AS e (id, name, type, metadata)
SELECT id, name, type, metadata FROM demo_env
ON CONFLICT (id) DO UPDATE SET metadata = e.metadata || EXCLUDED.metadata
WHERE NOT e.metadata @> EXCLUDED.metadata;

INSERT INTO public.nodes AS n (id, node_id, environment_id, hostname, ip_address, os_info,
                               provider, region, dc, rack, metadata)
SELECT d.id, d.node_id, e.id, d.hostname, d.ip_address, d.os_info,
       e.metadata->>'provider', e.metadata->>'region', e.metadata->>'dc', d.rack,
       jsonb_build_object('simulation', e.metadata->'simulation')
FROM demo_node d JOIN demo_env e ON e.name = d.env
ON CONFLICT (id) DO UPDATE SET
    hostname = EXCLUDED.hostname, ip_address = EXCLUDED.ip_address, os_info = EXCLUDED.os_info,
    provider = EXCLUDED.provider, region = EXCLUDED.region, dc = EXCLUDED.dc, rack = EXCLUDED.rack,
    metadata = n.metadata || EXCLUDED.metadata
WHERE (n.hostname, n.ip_address, n.os_info, n.provider, n.region, n.dc, n.rack) IS DISTINCT FROM
      (EXCLUDED.hostname, EXCLUDED.ip_address, EXCLUDED.os_info, EXCLUDED.provider,
       EXCLUDED.region, EXCLUDED.dc, EXCLUDED.rack)
   OR NOT n.metadata @> EXCLUDED.metadata;

INSERT INTO public.node_tags AS t (id, node_id, tag_key, tag_value)
SELECT id, node_id, tag_key, tag_value FROM demo_tag
ON CONFLICT (node_id, tag_key) DO UPDATE SET tag_value = EXCLUDED.tag_value
WHERE t.tag_value IS DISTINCT FROM EXCLUDED.tag_value;

INSERT INTO public.containers AS c (id, node_id, runtime_id, name, image)
SELECT d.id, n.id, d.runtime_id, d.name, d.image
FROM demo_container d JOIN demo_node n ON n.node_id = d.host
ON CONFLICT (id) DO UPDATE SET
    runtime_id = EXCLUDED.runtime_id, image = EXCLUDED.image,
    started_at = CASE WHEN c.runtime_id = EXCLUDED.runtime_id THEN c.started_at END
WHERE (c.runtime_id, c.image) IS DISTINCT FROM (EXCLUDED.runtime_id, EXCLUDED.image);

INSERT INTO public.services AS s (id, environment_id, name, protocol, endpoint_url)
SELECT id, environment_id, name, protocol, endpoint_url FROM demo_map
ON CONFLICT (id) DO UPDATE SET protocol = EXCLUDED.protocol, endpoint_url = EXCLUDED.endpoint_url
WHERE (s.protocol, s.endpoint_url) IS DISTINCT FROM (EXCLUDED.protocol, EXCLUDED.endpoint_url);

-- Restore missing demo links without removing any other links.
INSERT INTO public.service_nodes (service_id, node_id)
SELECT id, node_id FROM demo_map
ON CONFLICT (service_id, node_id) DO NOTHING;

INSERT INTO public.service_containers (service_id, container_id)
SELECT id, container_id FROM demo_map
ON CONFLICT (service_id, container_id) DO NOTHING;

COMMIT;
