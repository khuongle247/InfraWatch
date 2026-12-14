-- Chạy trong schema kiểm thử đã có các bảng environments, nodes và containers.
-- Hai node dùng chung một runtime_id mẫu để kiểm tra định danh theo từng node.
DO $seed$
BEGIN
    INSERT INTO environments (id, name, type)
    VALUES
        ('d4675b03-319d-4998-9b54-ffe20c651001', 'QA Container Mapping Local', 'ON_PREM'),
        ('d4675b03-319d-4998-9b54-ffe20c651002', 'QA Container Mapping Cloud', 'CLOUD')
    ON CONFLICT (id) DO NOTHING;

    INSERT INTO nodes (id, node_id, environment_id, hostname, ip_address)
    VALUES
        (
            '71a379bc-580f-4395-acea-2ea192692001', 'qa-mapping-local-01',
            'd4675b03-319d-4998-9b54-ffe20c651001', 'qa-local-vm', '192.0.2.11'
        ),
        (
            '71a379bc-580f-4395-acea-2ea192692002', 'qa-mapping-cloud-01',
            'd4675b03-319d-4998-9b54-ffe20c651002', 'qa-cloud-vm', '198.51.100.21'
        )
    ON CONFLICT (id) DO NOTHING;

    INSERT INTO containers (id, node_id, runtime_id, name, image, started_at)
    VALUES
        (
            'ea58ad09-8378-4923-826d-b65363833001', '71a379bc-580f-4395-acea-2ea192692001',
            repeat('a', 64), 'qa-nginx', 'nginx:alpine', TIMESTAMPTZ '2026-12-13 02:00:00+00'
        ),
        (
            'ea58ad09-8378-4923-826d-b65363833002', '71a379bc-580f-4395-acea-2ea192692001',
            repeat('b', 64), 'qa-worker', 'example/worker:1.0', TIMESTAMPTZ '2026-12-13 02:30:00+00'
        ),
        (
            'ea58ad09-8378-4923-826d-b65363833003', '71a379bc-580f-4395-acea-2ea192692002',
            repeat('a', 64), 'qa-api', 'example/api:1.0', TIMESTAMPTZ '2026-12-13 03:00:00+00'
        ),
        (
            'ea58ad09-8378-4923-826d-b65363833004', '71a379bc-580f-4395-acea-2ea192692002',
            repeat('c', 64), 'qa-cache', 'redis:alpine', NULL
        )
    ON CONFLICT (id) DO NOTHING;
END;
$seed$;

SELECT
    c.id AS container_uuid,
    c.name AS container_name,
    c.runtime_id,
    c.node_id AS node_uuid,
    n.node_id AS node_code,
    n.hostname,
    e.type AS environment_type
FROM containers AS c
JOIN nodes AS n ON n.id = c.node_id
JOIN environments AS e ON e.id = n.environment_id
WHERE c.id IN (
    'ea58ad09-8378-4923-826d-b65363833001',
    'ea58ad09-8378-4923-826d-b65363833002',
    'ea58ad09-8378-4923-826d-b65363833003',
    'ea58ad09-8378-4923-826d-b65363833004'
)
ORDER BY c.id;
