# Phạm vi dữ liệu demo Local, Cloud và DC

**Cần nạp 7 bảng PostgreSQL** cho 5 loại tài nguyên và 2 quan hệ của dịch vụ.
SRS 1.0 mục 2.3 đề xuất 1 máy chủ Local trong lab, 2 Cloud Instance và 2 node DC mô phỏng.
Với toàn bộ cấu hình Compose và các đích Blackbox hiện có, bộ demo đề xuất gồm
**81 bản ghi**. Đây là số lượng dự kiến của riêng bộ demo, chưa bao gồm dữ liệu QA.

Xem [danh sách VM đã được M02 xác nhận](asset-inventory.md) và
[hướng dẫn nạp demo](../../scripts/README.md#demo-vm). [Bảng Docker cục bộ](demo_inventory.md)
ghi nhận một lần kiểm tra riêng trên máy phát triển.

## Các bảng và thứ tự nạp

| Thứ tự | Tài nguyên / bảng | Seed Docker hiện tại¹ | Demo đề xuất | Dữ liệu cần chuẩn bị |
| --- | --- | ---: | ---: | --- |
| 1 | Environment · `environments` | 2 | 3 | `name` duy nhất, `type`, mô tả và `metadata` JSONB theo môi trường. |
| 2 | Node · `nodes` | 5 | 5 | `environment_id`, `node_id` duy nhất toàn hệ thống, `hostname`, `ip_address` kiểu INET và các cột phân loại bên dưới. |
| 3 | Node Label · `node_tags` | 10 | 24 | `node_id`, `tag_key`, `tag_value`. Mỗi khóa chỉ xuất hiện một lần trên mỗi node. |
| 4 | Container · `containers` | 5 | 13 | `node_id`, `runtime_id`, `name`. Bổ sung `image`, `started_at` khi có. Cặp `(node_id, runtime_id)` duy nhất. |
| 5 | Service · `services` | 5 | 12 | `environment_id`, `name`, `protocol`, `endpoint_url`. Tên duy nhất trong môi trường với các dòng có `deleted_at IS NULL`. |
| 6 | Service ↔ Node · `service_nodes` | 5 | 12 | Khóa chính ghép `(service_id, node_id)`. |
| 7 | Service ↔ Container · `service_containers` | 5 | 12 | Khóa chính ghép `(service_id, container_id)`. |
| | **Tổng** | **37** | **81** | |

¹ Số dòng do [seed-docker.sql](../../scripts/seed-docker.sql) tạo trên database trống đã migrate.
Hai bảng liên kết hỗ trợ quan hệ nhiều–nhiều. Trong bộ demo này, mỗi dịch vụ gắn với
một node và một container trên chính node đó, cùng môi trường với dịch vụ.

**Phân biệt hai loại định danh.** `nodes.node_id` là chuỗi khớp nhãn Prometheus.
`node_tags.node_id`, `containers.node_id`, `service_nodes.node_id` và tham số
`/nodes/{id}` dùng UUID `nodes.id`. Các khóa ngoại còn lại cũng dùng UUID của bảng đích.
Giữ `is_monitored = true` và `deleted_at IS NULL` cho node và dịch vụ demo.

## Môi trường, node và nhãn

| Tên đề xuất | `type` | `nodes.node_id` | Thuộc tính theo cấu hình giám sát |
| --- | --- | --- | --- |
| Local | `ON_PREM` | `monitoring-vm-01` | `hostname=InfraWatch-server`, `provider=local-virtualization`, target `node-exporter:9100` |
| Cloud | `CLOUD` | `cloud-instance-01` | `provider=vmware-lab`, `region=lab-region-01`, `zone=lab-zone-01` |
| Cloud | `CLOUD` | `cloud-instance-02` | `provider=vmware-lab`, `region=lab-region-01`, `zone=lab-zone-02` |
| DC | `ON_PREM` | `dc-node-01` | `provider=vmware-lab`, `dc=lab-dc-01`, `rack=lab-rack-01` |
| DC | `ON_PREM` | `dc-node-02` | `provider=vmware-lab`, `dc=lab-dc-01`, `rack=lab-rack-02` |

- Tạo 3 UUID môi trường riêng. Lọc theo `environment_id` để tách Local khỏi DC (BR-015).
  Tên đề xuất khi chuyển về chữ thường khớp nhãn `environment` của Prometheus.
  Các mã SRS `ENV-LOCAL`, `ENV-CLOUD`, `ENV-DC` có thể lưu trong `environments.metadata`
  nếu cần truy vết. Schema hiện tại không có cột `code` trên bảng này.
- Ghi `provider`, `region`, `dc`, `rack` vào các cột tương ứng của `nodes` để lọc và gom nhóm.
  Dùng `nodes.metadata` cho thông tin bổ sung như `instance_id`, `dc_name`, `row` khi có.
  Có thể dùng tên dịch vụ Compose làm hostname mô phỏng. Lấy IP Local và IP nội bộ
  của từng node mô phỏng từ lab khi nạp. Tên DNS kèm cổng không hợp lệ cho cột INET.
- Đề xuất 24 dòng `node_tags` từ nhãn của các job `node-exporter-local` và `simulation-exporter`.
  Cả 5 node có `site=lab-site-01` và `cluster=infrawatch-lab` (10 dòng).
  Bốn node mô phỏng có thêm `simulation=true`, `entity_type` (`cloud_instance` hoặc `dc_node`)
  và `workload_mode` (`replay` cho đuôi `01`, `baseline` cho `02`) (12 dòng).
  Hai node Cloud có thêm `zone` (2 dòng). API-007 trả nhãn đã lưu trong `tags[]` và
  nhãn giám sát trong `labels`. Không đưa bí mật hoặc token vào nhãn hay metadata.

## Container và dịch vụ giám sát

Chọn các target có địa chỉ trong `blackbox-http` và `blackbox-tcp`.
`services.name` khớp `service_name`, `endpoint_url` khớp chính xác nhãn `instance` của probe,
kể cả dấu gạch chéo cuối URL và dạng `host:port` của TCP. Schema còn hỗ trợ HTTPS và GRPC.

| Node | `services.name` | Giao thức | `endpoint_url` |
| --- | --- | --- | --- |
| `monitoring-vm-01` | `infrawatch-backend` | HTTP | `http://backend:8000/health` |
| `monitoring-vm-01` | `infrawatch-frontend` | HTTP | `http://frontend:80/` |
| `monitoring-vm-01` | `infrawatch-prometheus` | HTTP | `http://prometheus:9090/-/healthy` |
| `monitoring-vm-01` | `infrawatch-grafana` | HTTP | `http://grafana:3000/api/health` |
| `monitoring-vm-01` | `infrawatch-node-exporter` | TCP | `node-exporter:9100` |
| `monitoring-vm-01` | `infrawatch-cadvisor` | TCP | `cadvisor:8080` |
| `monitoring-vm-01` | `infrawatch-alertmanager` | TCP | `alertmanager:9093` |
| `monitoring-vm-01` | `infrawatch-blackbox-exporter` | TCP | `blackbox-exporter:9115` |
| `cloud-instance-01` | `cloud-instance-01` | HTTP | `http://cloud-instance-01:8001/health` |
| `cloud-instance-02` | `cloud-instance-02` | HTTP | `http://cloud-instance-02:8001/health` |
| `dc-node-01` | `dc-node-01` | HTTP | `http://dc-node-01:8001/health` |
| `dc-node-02` | `dc-node-02` | HTTP | `http://dc-node-02:8001/health` |

- **Local có 9 container.** Tám container trùng tên dịch vụ trong bảng và một container
  PostgreSQL do Compose đặt tên. PostgreSQL chưa có probe riêng nên chỉ nạp vào `containers`.
- **Cloud và DC có 4 container.** Mỗi node logic gắn với một container tên `infrawatch-<node_id>`
  theo nhãn cAdvisor. Ví dụ, `cloud-instance-01` gắn với `infrawatch-cloud-instance-01`.
- Lấy `runtime_id` đầy đủ từ Docker hoặc cAdvisor tại thời điểm nạp và đối chiếu lại khi
  tạo lại container. Backend ghép dữ liệu theo cặp mã node nghiệp vụ và `runtime_id`.

## Chênh lệch và cách kiểm tra

[seed.py](../../scripts/seed.py) chỉ chạy `seed-docker.sql`. Hai môi trường
`qa-svc-env-a` và `qa-svc-env-b` chứa 5 node `qa-svc-node-*`, ID container giả
và endpoint `*.example.test`. Cần bổ sung bộ demo riêng để khớp 5 node trong lab.
[seed-local-cloud-dc.sql](../../scripts/seed-local-cloud-dc.sql) dùng database
`infra_watch_clean`, chỉ nạp môi trường và node với mã khác cấu hình giám sát.
[seed-services.sql](../../scripts/seed-services.sql) dùng lại một phần dữ liệu QA.

Ngoài phạm vi 5 loại tài nguyên có 18 dòng QA trong `users`, `notification_channels`,
`alert_history`, `incidents`, `incident_alerts`, `incident_events` và `audit_logs`.
Không cần nạp thêm các bảng này để hiển thị danh mục tài nguyên.

1. Kiểm tra API-001 và API-004 dưới `/api/v1`. Lọc theo từng UUID demo phải trả
   đúng 1, 2, 2 node tương ứng. API-005/006 phải phân biệt được hai rack của DC.
2. Đối chiếu API-007 với các nhãn trên. Kiểm tra API-008/009 và API-010–013 để
   xác nhận container, dịch vụ và hai liên kết của mỗi dịch vụ thuộc đúng node.
3. Kiểm tra giám sát riêng. PostgreSQL lưu danh mục, còn trạng thái và metrics do
   Backend suy ra từ Prometheus. [Cấu hình mặc định](../../backend/app/core/config.py)
   của `PROMETHEUS_NODE_JOB_REGEX` là `node-exporter-(local|cloud|dc)`, chưa bao gồm
   `simulation-exporter`. Vì vậy 4 node mô phỏng có thể hiện `UNKNOWN` sau khi nạp.
   Không seed trạng thái hoặc thay số đo thiếu bằng 0.

## Tài liệu đối chiếu

- `InfraWatch - SRS.docx` v1.0, mục 2.3, 4.1–4.6, 7.1–7.3 và BR-015.
- `Database.docx` mục 3, bảng 2–7 và [thiết kế CSDL](database.md).
- `API_Contract.docx` mục 1.3, 3–4, 9.2 và [API Contract v1](api_contract_v1.md).
- [Model Backend](../../backend/app/models/infrastructure.py), [schema SQL](schema.sql),
  [0001_inventory](../../backend/alembic/versions/0001_inventory.py) và
  [0002_integrity](../../backend/alembic/versions/0002_integrity.py).
- [Compose](../../docker-compose.yml), [Compose mô phỏng](../../docker-compose.simulation.yml),
  [Prometheus](../../infrastructure/prometheus/prometheus.yml),
  [ghép probe](../../backend/app/services/service_telemetry.py),
  [ghép metrics](../../backend/app/services/node_telemetry.py) và
  [kiểm thử đa môi trường](../../tests/integration/test_multi_env_simulation.py).
