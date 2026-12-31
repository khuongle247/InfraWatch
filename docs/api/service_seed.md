# Dữ liệu kiểm thử Service cho API-014 và API-015

[`scripts/seed-services.sql`](../../scripts/seed-services.sql) chạy độc lập với
[`seed-local-cloud-dc.sql`](../../scripts/seed-local-cloud-dc.sql). Script dùng
`psql`, một transaction và sáu bảng có sẵn trong schema `public`.
Hai database clean/test hỗ trợ Alembic `0002_integrity` và `0003_event_actor`. Database dev `InfraWatch`
có tùy chọn riêng cho revision `0001`. Không chạy trên production hoặc database dùng chung.

## Chạy từ thư mục gốc bằng Windows PowerShell

Chỉ đặt `private_local` sau khi xác minh database dành riêng cho phát triển hoặc kiểm thử cá nhân.
Tên database và kết nối local chưa đủ để xác nhận điều này. Chọn **một** cách bên dưới.

### InfraWatch dev trên Windows

Chỉ dùng cho bản `InfraWatch` local riêng đã đối chiếu sáu bảng, enum và ràng buộc
với phần cuối tài liệu. Dùng role chủ sở hữu. Giá trị `private_local=yes` vẫn bị
chặn trên database này. Lệnh seed giữ nguyên revision và không chạy Alembic.

```powershell
$psql = (Get-Command psql.exe -ErrorAction SilentlyContinue).Source
if (-not $psql) { $psql = Read-Host 'Đường dẫn đầy đủ tới psql.exe' }
$role = Read-Host 'Role sở hữu database dev local'
& $psql -X -W -h 127.0.0.1 -p 5432 -U $role -d InfraWatch -v private_local=InfraWatch -f .\scripts\seed-services.sql
if ($LASTEXITCODE -ne 0) { throw 'Seed Service thất bại.' }
```

### PostgreSQL của Docker Compose clean-migration

Dùng container local đã chạy với cấu hình mặc định của
[`docker-compose.clean-migration.yml`](../../docker-compose.clean-migration.yml).
Lệnh dùng socket trong container và không cần in biến môi trường hay mật khẩu.

```powershell
$engine = 'npipe:////./pipe/dockerDesktopLinuxEngine'
$pg = @(docker --host $engine ps --quiet --filter 'label=com.docker.compose.project=infrawatch-clean-migration' --filter 'label=com.docker.compose.service=postgres')
if ($LASTEXITCODE -ne 0 -or $pg.Count -ne 1) { throw 'Không xác định được một container PostgreSQL local.' }
Get-Content -Raw -Encoding UTF8 .\scripts\seed-services.sql |
    docker --host $engine exec -i $pg[0] sh -c 'exec psql -X -w -h /var/run/postgresql -U $POSTGRES_USER -d $POSTGRES_DB -v private_local=yes'
if ($LASTEXITCODE -ne 0) { throw 'Seed Service thất bại.' }
```

### PostgreSQL test cài trực tiếp trên Windows

Chỉ dùng khi chủ sở hữu database `infra_watch_test` đã xác nhận sáu bảng và
`public.alembic_version` có sẵn. Các schema tạm do pytest tạo không phải đích seed.

```powershell
$psql = (Get-Command psql.exe -ErrorAction SilentlyContinue).Source
if (-not $psql) { $psql = Read-Host 'Đường dẫn đầy đủ tới psql.exe' }
$role = Read-Host 'Role sở hữu database test local'
& $psql -X -W -h 127.0.0.1 -p 5432 -U $role -d infra_watch_test -v private_local=yes -f .\scripts\seed-services.sql
if ($LASTEXITCODE -ne 0) { throw 'Seed Service thất bại.' }
```

Kết quả thành công kết thúc bằng `COMMIT`. Chạy lại trên dữ liệu ban đầu giữ nguyên
11 tài nguyên, 3 liên kết node và 3 liên kết container. Script chỉ thêm mapping khi
vừa tạo service. Nếu trùng khóa với dữ liệu khác, gặp node/service đã xóa mềm,
endpoint, tên hoặc mapping đã thay đổi, script dừng và rollback toàn bộ lần chạy.
Các bản ghi có sẵn không bị cập nhật hay xóa.

## UUID dùng trong request

Các UUID dưới đây là khóa chính cố định do script khai báo. Dùng `nodes.id` cho
`node_ids` và `containers.id` cho `container_ids`. Cột tên của node là
`nodes.node_id` dạng chuỗi. Environment của container được xác định qua node.

| Tài nguyên | Tên hoặc mã | UUID | Environment |
| --- | --- | --- | --- |
| Environment A | `qa-svc-env-a` | `f0140015-0001-4ac0-8e10-00000000000a` | A · ON_PREM |
| Environment B | `qa-svc-env-b` | `f0140015-0001-4ac0-8e10-00000000000b` | B · CLOUD |
| Node A1 | `qa-svc-node-a1` | `f0140015-0002-4ac0-8e10-0000000000a1` | A |
| Node A2 | `qa-svc-node-a2` | `f0140015-0002-4ac0-8e10-0000000000a2` | A |
| Node B1 | `qa-svc-node-b1` | `f0140015-0002-4ac0-8e10-0000000000b1` | B |
| Container A1 | `qa-svc-container-a1` | `f0140015-0003-4ac0-8e10-0000000000a1` | A |
| Container A2 | `qa-svc-container-a2` | `f0140015-0003-4ac0-8e10-0000000000a2` | A |
| Container B1 | `qa-svc-container-b1` | `f0140015-0003-4ac0-8e10-0000000000b1` | B |
| Service A1 | `qa-svc-a1` | `f0140015-0004-4ac0-8e10-0000000000a1` | A |
| Service A2 | `qa-svc-a2` | `f0140015-0004-4ac0-8e10-0000000000a2` | A |
| Service B1 | `qa-svc-b1` | `f0140015-0004-4ac0-8e10-0000000000b1` | B |

Mỗi service ban đầu liên kết với node và container cùng hậu tố. Service A1 dùng
HTTP, A2 và B1 dùng HTTPS. Các URL `*.example.test` chỉ là dữ liệu mẫu.

- Với POST, dùng tên mới trong A cùng node và container A1/A2. Tên `qa-svc-a1` đã có trong A nhưng chưa có trong B ở bộ dữ liệu ban đầu.
- Với PATCH, có thể chuyển Service A1 sang node và container A2, thêm A2 hoặc gửi mảng rỗng để thử bỏ mapping. Tên `qa-svc-a2` dùng để thử trùng tên trong A.
- B1 dùng cho trường hợp tham chiếu khác environment. Các FK hiện tại chỉ kiểm tra sự tồn tại của bản ghi đích.

## SQL kiểm tra

Chạy trên đúng database vừa seed. Trước khi PATCH, kết quả cần có sáu dòng,
mỗi service có một dòng `node` và một dòng `container` cùng `node_uuid`.
Đối chiếu UUID với bảng trên và kiểm tra `same_env_active` đều là `true`.
Hai loại liên kết được liệt kê riêng để tránh nhân số dòng khi PATCH nhiều mapping.

```sql
WITH links AS (
    SELECT service_id, 'node' AS kind, node_id, NULL::uuid AS container_id, NULL AS container
    FROM public.service_nodes
    UNION ALL
    SELECT sc.service_id, 'container', c.node_id, c.id, c.name
    FROM public.service_containers sc
    JOIN public.containers c ON c.id = sc.container_id
)
SELECT e.name AS environment, e.type, e.id AS environment_id,
       s.name AS service, s.id AS service_id, s.protocol, s.endpoint_url,
       l.kind, n.node_id AS node_code, n.id AS node_uuid, l.container, l.container_id,
       (n.environment_id = e.id AND s.deleted_at IS NULL
        AND n.deleted_at IS NULL) IS TRUE AS same_env_active
FROM public.services s
JOIN public.environments e ON e.id = s.environment_id
LEFT JOIN links l ON l.service_id = s.id
LEFT JOIN public.nodes n ON n.id = l.node_id
WHERE s.id IN ('f0140015-0004-4ac0-8e10-0000000000a1',
               'f0140015-0004-4ac0-8e10-0000000000a2',
               'f0140015-0004-4ac0-8e10-0000000000b1')
ORDER BY s.name, l.kind;
```

Các UUID bên dưới dành cho tham chiếu không tồn tại. Script không chèn chúng.
Trước khi thử lỗi, kiểm tra cả bốn dòng đều có `absent = true`, kể cả khi có
bản ghi đã xóa mềm.

```sql
WITH missing(field, id) AS (VALUES
    ('environment_id', 'f0140015-0001-4ac0-8e10-ffffffffffff'::uuid),
    ('node_ids[]',     'f0140015-0002-4ac0-8e10-ffffffffffff'::uuid),
    ('container_ids[]','f0140015-0003-4ac0-8e10-ffffffffffff'::uuid),
    ('services/{id}',  'f0140015-0004-4ac0-8e10-ffffffffffff'::uuid)
)
SELECT m.field, m.id, NOT EXISTS (
    SELECT 1 FROM public.environments WHERE id = m.id
    UNION ALL SELECT 1 FROM public.nodes WHERE id = m.id
    UNION ALL SELECT 1 FROM public.containers WHERE id = m.id
    UNION ALL SELECT 1 FROM public.services WHERE id = m.id
) AS absent
FROM missing m;
```

## Ràng buộc liên quan đến seed

Đối chiếu [model](../../backend/app/models/infrastructure.py),
[migration](../../backend/alembic/versions/0001_inventory.py),
[thiết kế database](database.md) và [API Contract](api_contract_v1.md).
Bốn bảng tài nguyên đều có `id UUID` làm PK, mặc định `gen_random_uuid()`,
`created_at` và `updated_at` kiểu `TIMESTAMPTZ NOT NULL DEFAULT now()`.
Hai bảng liên kết chỉ có `created_at` với cùng kiểu và mặc định.

| Bảng | Các cột NOT NULL còn lại | Cột cho phép NULL | Khóa và ràng buộc |
| --- | --- | --- | --- |
| `environments` | `name varchar(100)`, `type environment_type_enum`, `metadata jsonb` | `description text` | UNIQUE `name`. Enum gồm `ON_PREM`, `CLOUD`. |
| `nodes` | `node_id varchar(120)`, `environment_id uuid`, `hostname varchar(255)`, `ip_address inet`, `metadata jsonb`, `is_monitored boolean` | `provider varchar(50)`, `region varchar(80)`, `dc varchar(80)`, `rack varchar(80)`, `os_info varchar(150)`, `agent_version varchar(50)`, `last_seen_at timestamptz`, `deleted_at timestamptz` | UNIQUE `node_id`. FK `environment_id → environments.id`. |
| `containers` | `node_id uuid`, `runtime_id varchar(128)`, `name varchar(255)` | `image varchar(255)`, `started_at timestamptz` | UNIQUE `(node_id, runtime_id)`. FK `node_id → nodes.id` ON DELETE CASCADE. |
| `services` | `environment_id uuid`, `name varchar(120)`, `protocol service_protocol_enum`, `is_monitored boolean` | `endpoint_url varchar(500)`, `description text`, `deleted_at timestamptz` | FK `environment_id → environments.id`. UNIQUE `(environment_id, name)` khi `deleted_at IS NULL`. Enum gồm `HTTP`, `HTTPS`, `TCP`, `GRPC`. |
| `service_nodes` | `service_id uuid`, `node_id uuid` | Không có | PK `(service_id, node_id)`. FK tới `services.id`, `nodes.id`, đều ON DELETE CASCADE. |
| `service_containers` | `service_id uuid`, `container_id uuid` | Không có | PK `(service_id, container_id)`. FK tới `services.id`, `containers.id`, đều ON DELETE CASCADE. |
