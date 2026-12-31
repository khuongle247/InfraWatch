# Thiết kế Cơ sở Dữ liệu (Database Design)

## 1. Phương án Tổ chức Cơ sở Dữ liệu Kết hợp (Polyglot Persistence)

Đối với hệ thống giám sát hạ tầng Hybrid Cloud & On-Premise, dữ liệu thu thập và xử lý có đặc điểm khác nhau về cấu trúc, tần suất phát sinh và vòng đời lưu trữ. Hệ thống áp dụng kiến trúc lưu trữ kết hợp giữa **PostgreSQL** và **Prometheus** (tuân thủ `CON-004`):

### 1.1. PostgreSQL — Lưu trữ dữ liệu nghiệp vụ, cấu hình và lịch sử sự kiện

PostgreSQL đóng vai trò cơ sở dữ liệu quan hệ chính, đảm bảo tính toàn vẹn dữ liệu (ACID) và hỗ trợ truy vấn phân trang/lọc nhanh trên các nhóm dữ liệu:

* **User & RBAC Management:** Thông tin tài khoản, mật khẩu băm (bcrypt/argon2) và phân quyền theo 5 vai trò hệ thống (SRS 1.3).
* **Infrastructure & Service Inventory:** Danh mục Environment (`CLOUD`, `ON_PREM`), Node (kèm thuộc tính `provider`, `region`, `dc`, `rack`), Container, Service và bảng ánh xạ quan hệ $N\text{-}N$.
* **Alert History:** Lịch sử các cảnh báo đã kích hoạt và phục hồi (Alert History) nhận qua Alertmanager Webhook (`FR-ALT-012/013`).
* **Incident Management & Timeline:** Vòng đời sự cố (Incident), các mốc thời gian KPI ($T_0, T_1, T_2, T_{\text{stop}}, T_3, T_4$), nhật ký xử lý (timeline) và liên kết alert (`FR-INC-001→012`).
* **Audit Logs:** Nhật ký kiểm toán ghi nhận thao tác thay đổi cấu hình và xử lý sự cố kèm `X-Request-ID` (`NFR-021`).

### 1.2. Prometheus — Lưu trữ dữ liệu giám sát chuỗi thời gian (Time-Series)

Dữ liệu metrics thu thập định kỳ mỗi 5–15 giây từ Node Exporter, cAdvisor và Blackbox Exporter được lưu trữ chuyên biệt trong Prometheus (không lưu trong PostgreSQL theo `CON-004`) để tối ưu dung lượng nén và tốc độ truy vấn khoảng thời gian (`/range`):

* **Metrics phạm vi Node:** `cpu_usage_percent`, `memory_usage_percent`, `disk_usage_percent`, `disk_read_bytes_per_sec`, `disk_write_bytes_per_sec`, `network_receive_bytes_per_sec`, `network_transmit_bytes_per_sec`, `temperature_celsius`.
* **Metrics phạm vi Container:** `container_cpu_usage_percent`, `container_memory_usage_bytes`.
* **Metrics phạm vi Service:** `service_up`, `service_response_time_ms` (Blackbox Exporter / Service Probe phục vụ `FR-SVC-003`).

---

## 2. Định nghĩa Kiểu Enum trong PostgreSQL

Toàn bộ giá trị Enum được lưu dạng chuỗi viết **HOA** thống nhất với tầng Pydantic v2 / REST API:

| Tên Enum PostgreSQL | Giá trị hợp lệ | Bảng & Cột sử dụng |
| :--- | :--- | :--- |
| `user_role_enum` | `ADMIN`, `CLOUD_OPERATOR`, `ONPREM_OPERATOR`, `SERVICE_OWNER`, `VIEWER` | `users.role` |
| `environment_type_enum` | `CLOUD`, `ON_PREM` | `environments.type` |
| `service_protocol_enum` | `HTTP`, `HTTPS`, `TCP`, `GRPC` | `services.protocol` |
| `alert_state_enum` | `FIRING`, `INHIBITED`, `SUPPRESSED`, `RESOLVED` | `alert_history.status` |
| `severity_enum` | `CRITICAL`, `WARNING`, `INFO` | `alert_history.severity`, `incidents.severity` |
| `incident_status_enum` | `DETECTED`, `ACKNOWLEDGED`, `INVESTIGATING`, `RESOLVED`, `CLOSED` | `incidents.status`, `incident_events.from_status` / `to_status` |
| `incident_event_type_enum` | `CREATED`, `STATUS_CHANGED`, `NOTE_ADDED`, `ALERT_LINKED`, `REOPENED`, `UPDATED` | `incident_events.event_type` |

---

## 3. Thiết kế Chi tiết Các Bảng Dữ liệu (PostgreSQL)

### Bảng 1. Bảng `users` (Quản lý người dùng & phân quyền)

| Tên trường | Kiểu dữ liệu | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK`, `DEFAULT gen_random_uuid()` | Mã định danh duy nhất người dùng (UUID v4) |
| `username` | `VARCHAR(50)` | `UNIQUE`, `NOT NULL` | Tên đăng nhập hệ thống |
| `email` | `VARCHAR(255)` | `UNIQUE`, `NOT NULL` | Địa chỉ email liên hệ và đăng nhập |
| `full_name` | `VARCHAR(120)` | `NOT NULL` | Họ và tên hiển thị của người dùng (`API-036..041`) |
| `password_hash` | `VARCHAR(255)` | `NOT NULL` | Mật khẩu đã băm bằng thuật toán Argon2id / Bcrypt |
| `role` | `user_role_enum` | `NOT NULL`, `DEFAULT 'VIEWER'` | Vai trò phân quyền (`ADMIN`, `CLOUD_OPERATOR`, `ONPREM_OPERATOR`, `SERVICE_OWNER`, `VIEWER`) |
| `is_active` | `BOOLEAN` | `NOT NULL`, `DEFAULT true` | Trạng thái kích hoạt tài khoản (`false` = đã bị khóa) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()` | Thời điểm tạo tài khoản (UTC) |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()` | Thời điểm cập nhật thông tin gần nhất (UTC) |

### Bảng 2. Bảng `environments` (Môi trường hạ tầng)

| Tên trường | Kiểu dữ liệu | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK`, `DEFAULT gen_random_uuid()` | Mã định danh môi trường |
| `name` | `VARCHAR(100)` | `UNIQUE`, `NOT NULL` | Tên môi trường (VD: `AWS Production`, `HCM Core DC`) |
| `type` | `environment_type_enum` | `NOT NULL` | Phân loại môi trường: `CLOUD` hoặc `ON_PREM` |
| `description` | `TEXT` | `NULL` | Mô tả chi tiết phạm vi môi trường |
| `metadata` | `JSONB` | `NOT NULL`, `DEFAULT '{}'` | Thông tin cấu hình mở rộng của môi trường (`API-002/003`) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()` | Thời điểm tạo bản ghi |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()` | Thời điểm cập nhật gần nhất |

### Bảng 3. Bảng `nodes` (Danh mục máy chủ / thiết bị hạ tầng)

| Tên trường | Kiểu dữ liệu | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK`, `DEFAULT gen_random_uuid()` | Khóa chính UUID dùng trên REST API (`/api/nodes/{id}`) |
| `node_id` | `VARCHAR(120)` | `UNIQUE`, `NOT NULL` | Khóa định danh nghiệp vụ khớp nhãn `instance`/`node_id` trên Prometheus (`DR-002`) |
| `environment_id` | `UUID` | `FK → environments(id)`, `NOT NULL` | Mã môi trường chứa node (phục vụ cô lập dữ liệu môi trường) |
| `hostname` | `VARCHAR(255)` | `NOT NULL` | Tên máy chủ (hostname) |
| `ip_address` | `INET` | `NOT NULL` | Địa chỉ IP quản lý hoặc IP nội bộ của máy chủ |
| `provider` | `VARCHAR(50)` | `NULL` | Nhà cung cấp Cloud hoặc nền tảng ảo hóa (`aws`, `gcp`, `vmware`, `baremetal`) |
| `region` | `VARCHAR(80)` | `NULL` | Vùng địa lý Cloud (VD: `ap-southeast-1`) — phục vụ `API-004/005/006` |
| `dc` | `VARCHAR(80)` | `NULL` | Mã trung tâm dữ liệu On-Premise (VD: `DC-HCM-01`) — phục vụ `FR-DC-008` |
| `rack` | `VARCHAR(80)` | `NULL` | Mã tủ rack vật lý (VD: `RACK-A04`) — phục vụ `API-006` (`/nodes/grouped`) |
| `os_info` | `VARCHAR(150)` | `NULL` | Thông tin hệ điều hành (VD: `Ubuntu 24.04 LTS`) |
| `agent_version` | `VARCHAR(50)` | `NULL` | Phiên bản Node Exporter / Monitoring Agent |
| `metadata` | `JSONB` | `NOT NULL`, `DEFAULT '{}'` | Nhãn bổ sung và thông số cấu hình tùy biến |
| `is_monitored` | `BOOLEAN` | `NOT NULL`, `DEFAULT true` | Cờ bật/tắt giám sát đối với node |
| `last_seen_at` | `TIMESTAMPTZ` | `NULL` | Mốc thời gian gần nhất đồng bộ thấy target trên Prometheus (`FR-NODE-003`) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()` | Thời điểm nạp node vào hệ thống |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()` | Thời điểm cập nhật metadata gần nhất |
| `deleted_at` | `TIMESTAMPTZ` | `NULL` | Mốc xóa mềm (Soft Delete); `NULL` nếu đang hoạt động |

### Bảng 4. Bảng `node_tags` (Nhãn thuộc tính động cho Node)

| Tên trường | Kiểu dữ liệu | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK`, `DEFAULT gen_random_uuid()` | Mã định danh nhãn |
| `node_id` | `UUID` | `FK → nodes(id) ON DELETE CASCADE`, `NOT NULL` | Khóa ngoại trỏ tới bảng `nodes` |
| `tag_key` | `VARCHAR(80)` | `NOT NULL` | Tên khóa nhãn (đồng bộ từ nhãn Prometheus hoặc gắn tay, `DR-010`) |
| `tag_value` | `VARCHAR(255)` | `NOT NULL` | Giá trị của nhãn (Ràng buộc `UNIQUE(node_id, tag_key)`) |

### Bảng 5. Bảng `containers` (Danh mục Container trên các Node)

| Tên trường | Kiểu dữ liệu | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK`, `DEFAULT gen_random_uuid()` | Khóa chính UUID dùng trên REST API (`/api/containers/{id}`) |
| `node_id` | `UUID` | `FK → nodes(id) ON DELETE CASCADE`, `NOT NULL` | Node chủ quản đang chạy container (Quan hệ $1\text{-}N$, không đặt `UNIQUE`) |
| `runtime_id` | `VARCHAR(128)` | `NOT NULL` | ID container trong Docker / Containerd (khớp nhãn `id`/`container_id` trên cAdvisor) |
| `name` | `VARCHAR(255)` | `NOT NULL` | Tên container (Ràng buộc `UNIQUE(node_id, runtime_id)`) |
| `image` | `VARCHAR(255)` | `NULL` | Tên Docker image và tag (VD: `postgres:16-alpine`) |
| `started_at` | `TIMESTAMPTZ` | `NULL` | Thời điểm container khởi chạy gần nhất (dùng để sort ở `API-010`) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()` | Thời điểm ghi nhận container vào CSDL |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()` | Thời điểm cập nhật thông tin container gần nhất |

### Bảng 6. Bảng `services` (Danh mục Dịch vụ nghiệp vụ cần giám sát)

| Tên trường | Kiểu dữ liệu | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK`, `DEFAULT gen_random_uuid()` | Mã định danh dịch vụ (`/api/services/{id}`) |
| `environment_id` | `UUID` | `FK → environments(id)`, `NOT NULL` | Môi trường triển khai của dịch vụ |
| `name` | `VARCHAR(120)` | `NOT NULL` | Tên dịch vụ (Ràng buộc `UNIQUE(environment_id, name)`) |
| `protocol` | `service_protocol_enum` | `NOT NULL`, `DEFAULT 'HTTP'` | Giao thức kiểm tra sức khỏe: `HTTP`, `HTTPS`, `TCP`, `GRPC` (`API-012/014`) |
| `endpoint_url` | `VARCHAR(500)` | `NULL` | URL hoặc địa chỉ `host:port` để Blackbox Exporter probe (`FR-SVC-003`) |
| `description` | `TEXT` | `NULL` | Mô tả chức năng dịch vụ |
| `is_monitored` | `BOOLEAN` | `NOT NULL`, `DEFAULT true` | Cờ kích hoạt giám sát dịch vụ |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()` | Thời điểm khai báo dịch vụ |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()` | Thời điểm cập nhật cấu hình dịch vụ gần nhất |
| `deleted_at` | `TIMESTAMPTZ` | `NULL` | Mốc xóa mềm (Soft Delete) |

### Bảng 7. Bảng `service_nodes` & `service_containers` (Ánh xạ Service với Node/Container)

Hai bảng trung gian hiện thực quan hệ nhiều-nhiều ($N\text{-}N$) phục vụ `API-009`, `API-013`, `API-014` và `API-015`:

| Tên bảng | Tên trường | Kiểu dữ liệu | Ràng buộc & Mô tả |
| :--- | :--- | :--- | :--- |
| `service_nodes` | `service_id` | `UUID` | `PK (composite)`, `FK → services(id) ON DELETE CASCADE` — Mã dịch vụ |
| `service_nodes` | `node_id` | `UUID` | `PK (composite)`, `FK → nodes(id) ON DELETE CASCADE` — Mã node vận hành dịch vụ |
| `service_nodes` | `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()` — Thời điểm gắn node vào dịch vụ |
| `service_containers` | `service_id` | `UUID` | `PK (composite)`, `FK → services(id) ON DELETE CASCADE` — Mã dịch vụ |
| `service_containers` | `container_id` | `UUID` | `PK (composite)`, `FK → containers(id) ON DELETE CASCADE` — Mã container chạy dịch vụ |
| `service_containers` | `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()` — Thời điểm gắn container vào dịch vụ |

### Bảng 8. Bảng `alert_history` (Lịch sử cảnh báo kích hoạt & phục hồi — `FR-ALT-012/013`)

Lưu trữ lịch sử cảnh báo nhận từ Alertmanager Webhook (`API-026`) để phục vụ tra cứu lịch sử (`API-025`) và tự động cập nhật mốc $T_{\text{stop}}$ của Incident:

| Tên trường | Kiểu dữ liệu | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK`, `DEFAULT gen_random_uuid()` | Mã bản ghi lịch sử lần kích hoạt cảnh báo |
| `fingerprint` | `VARCHAR(64)` | `NOT NULL`, `INDEX` | Fingerprint chuỗi hex 16 ký tự từ Alertmanager |
| `alertname` | `VARCHAR(150)` | `NOT NULL` | Tên luật cảnh báo (VD: `HighNodeCPU`, `InstanceDown`) |
| `severity` | `severity_enum` | `NOT NULL` | Mức độ nghiêm trọng: `CRITICAL`, `WARNING`, `INFO` |
| `status` | `alert_state_enum` | `NOT NULL` | Trạng thái ghi nhận: `FIRING` hoặc `RESOLVED` |
| `environment_id` | `UUID` | `FK → environments(id) ON DELETE SET NULL`, `NULL` | Môi trường phát sinh cảnh báo |
| `node_id` | `UUID` | `FK → nodes(id) ON DELETE SET NULL`, `NULL` | Node liên quan (ánh xạ từ nhãn `instance`) |
| `service_id` | `UUID` | `FK → services(id) ON DELETE SET NULL`, `NULL` | Service liên quan (nếu có) |
| `instance` | `VARCHAR(255)` | `NOT NULL` | Giá trị nhãn `instance` gốc từ Alertmanager |
| `summary` | `TEXT` | `NOT NULL` | Tóm tắt nội dung cảnh báo (`annotations.summary`) |
| `description` | `TEXT` | `NULL` | Mô tả chi tiết cảnh báo (`annotations.description`) |
| `labels` | `JSONB` | `NOT NULL`, `DEFAULT '{}'` | Toàn bộ tập `labels` gốc của alert |
| `annotations` | `JSONB` | `NOT NULL`, `DEFAULT '{}'` | Toàn bộ tập `annotations` gốc của alert |
| `starts_at` | `TIMESTAMPTZ` | `NOT NULL` | Thời điểm alert bắt đầu `FIRING` |
| `ends_at` | `TIMESTAMPTZ` | `NULL` | Thời điểm alert phục hồi (`RESOLVED`); `NULL` nếu đang kích hoạt |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()` | Thời điểm webhook ghi nhận bản ghi |

### Bảng 9. Bảng `incidents` (Quản lý sự cố & Mốc KPI thời gian — `FR-INC-001→012`)

| Tên trường | Kiểu dữ liệu | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK`, `DEFAULT gen_random_uuid()` | Mã định danh duy nhất của Incident (`/api/incidents/{id}`) |
| `code` | `VARCHAR(30)` | `UNIQUE`, `NOT NULL` | Mã hiển thị thân thiện sinh tự động (VD: `INC-2026-0042`) |
| `environment_id` | `UUID` | `FK → environments(id)`, `NOT NULL` | Môi trường xảy ra sự cố (đảm bảo cô lập môi trường `BR-009`) |
| `title` | `VARCHAR(255)` | `NOT NULL` | Tiêu đề tóm tắt sự cố |
| `description` | `TEXT` | `NULL` | Mô tả chi tiết phạm vi ảnh hưởng và nguyên nhân ban đầu |
| `severity` | `severity_enum` | `NOT NULL` | Mức độ nghiêm trọng: `CRITICAL`, `WARNING`, `INFO` |
| `status` | `incident_status_enum` | `NOT NULL`, `DEFAULT 'DETECTED'` | Trạng thái vòng đời: `DETECTED`, `ACKNOWLEDGED`, `INVESTIGATING`, `RESOLVED`, `CLOSED` |
| `assignee_id` | `UUID` | `FK → users(id) ON DELETE SET NULL`, `NULL` | Người phụ trách xử lý sự cố (`API-028/031`) |
| `created_by` | `UUID` | `FK → users(id) ON DELETE SET NULL`, `NULL` | Người tạo sự cố (`NULL` nếu hệ thống tự động tạo từ alert) |
| `resolution_note` | `TEXT` | `NULL` | Ghi chú nguyên nhân gốc & cách khắc phục (bắt buộc khi chuyển sang `RESOLVED` — `FR-INC-006`) |
| `started_at` | `TIMESTAMPTZ` | `NOT NULL` | **Mốc $T_0$:** Thời điểm sự cố bắt đầu phát sinh (min `starts_at` của alert hoặc nhập tay) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()` | **Mốc $T_1$:** Thời điểm sự cố được ghi nhận vào hệ thống |
| `acknowledged_at` | `TIMESTAMPTZ` | `NULL` | **Mốc $T_2$:** Thời điểm xác nhận tiếp nhận sự cố (tính $\text{MTTA} = T_2 - T_1$) |
| `impact_stopped_at` | `TIMESTAMPTZ` | `NULL` | **Mốc $T_{\text{stop}}$:** Thời điểm các alert liên kết đều `RESOLVED` (`FR-INC-012`) |
| `resolved_at` | `TIMESTAMPTZ` | `NULL` | **Mốc $T_3$:** Thời điểm sự cố được giải quyết xong (tính $\text{MTTR} = T_3 - T_0$) |
| `closed_at` | `TIMESTAMPTZ` | `NULL` | **Mốc $T_4$:** Thời điểm xác nhận đóng hoàn toàn sự cố |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()` | Thời điểm cập nhật bản ghi gần nhất |

### Bảng 10. Bảng `incident_alerts` (Liên kết Alert với Incident — `BR-009`)

| Tên trường | Kiểu dữ liệu | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK`, `DEFAULT gen_random_uuid()` | Mã định danh bản ghi liên kết |
| `incident_id` | `UUID` | `FK → incidents(id) ON DELETE CASCADE`, `NOT NULL` | Khóa ngoại trỏ tới Incident (Quan hệ $1\text{-}N$: một incident gắn được nhiều alert) |
| `alert_fingerprint` | `VARCHAR(64)` | `NOT NULL` | Fingerprint của alert (Ràng buộc `UNIQUE(incident_id, alert_fingerprint)`) |
| `alert_name` | `VARCHAR(150)` | `NOT NULL` | Tên alert tại thời điểm liên kết |
| `labels_snapshot` | `JSONB` | `NOT NULL`, `DEFAULT '{}'` | Bản chụp `labels` của alert tại thời điểm gắn vào incident |
| `linked_by` | `UUID` | `FK → users(id) ON DELETE SET NULL`, `NULL` | Người thực hiện gắn alert (`API-028/033`) |
| `linked_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()` | Thời điểm gắn alert vào incident |

### Bảng 11. Bảng `incident_events` (Nhật ký Timeline vòng đời Incident — `FR-INC-008`)

| Tên trường | Kiểu dữ liệu | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `id` | `BIGSERIAL` | `PK` | Mã sự kiện tự tăng theo thứ tự thời gian |
| `incident_id` | `UUID` | `FK → incidents(id) ON DELETE CASCADE`, `NOT NULL` | Khóa ngoại trỏ tới Incident (Quan hệ $1\text{-}N$, phục vụ `API-032`) |
| `event_type` | `incident_event_type_enum` | `NOT NULL` | Loại sự kiện: `CREATED`, `STATUS_CHANGED`, `NOTE_ADDED`, `ALERT_LINKED`, `REOPENED`, `UPDATED` |
| `from_status` | `incident_status_enum` | `NULL` | Trạng thái trước khi thay đổi (nếu là `STATUS_CHANGED` / `REOPENED`) |
| `to_status` | `incident_status_enum` | `NULL` | Trạng thái sau khi thay đổi |
| `note` | `TEXT` | `NULL` | Nội dung bình luận, ghi chú xử lý hoặc `resolution_note` |
| `actor_id` | `UUID` | `FK → users(id) ON DELETE SET NULL`, `NULL` | Người thực hiện thao tác (`NULL` nếu hệ thống tự động ghi nhận) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()` | Thời điểm phát sinh sự kiện trong timeline |

### Bảng 12. Bảng `audit_logs` (Nhật ký kiểm toán hệ thống — `NFR-021`)

| Tên trường | Kiểu dữ liệu | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `id` | `BIGSERIAL` | `PK` | Mã bản ghi audit log tự tăng |
| `user_id` | `UUID` | `FK → users(id) ON DELETE SET NULL`, `NULL` | Người dùng thực hiện hành động (`NULL` nếu thao tác hệ thống/worker) |
| `action` | `VARCHAR(100)` | `NOT NULL` | Mã hành động (VD: `SERVICE_CREATED`, `INCIDENT_RESOLVED`, `USER_ROLE_UPDATED`) |
| `target_resource` | `VARCHAR(120)` | `NOT NULL` | Tài nguyên bị tác động (VD: `service:3f2b8c1e...`, `incident:9a1d4f2c...`) |
| `details` | `JSONB` | `NOT NULL`, `DEFAULT '{}'` | Dữ liệu thay đổi trước/sau (diff) và ngữ cảnh bổ sung |
| `request_id` | `UUID` | `NULL` | Mã `X-Request-ID` của HTTP request tương ứng để truy vết (`NFR-021`) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()` | Thời điểm ghi nhận log |

### Bảng 13. Bảng `notification_channels` (Cấu hình kênh thông báo — Phạm vi mở rộng)

> **Ghi chú phạm vi:** Trong kiến trúc MVP, việc định tuyến và gửi cảnh báo ra Telegram/Email/Webhook do Alertmanager đảm nhiệm trực tiếp qua file cấu hình `alertmanager.yml`. Bảng `notification_channels` được giữ lại ở tầng CSDL để phục vụ quản trị cấu hình động ở giai đoạn sau MVP:

| Tên trường | Kiểu dữ liệu | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK`, `DEFAULT gen_random_uuid()` | Mã kênh thông báo |
| `name` | `VARCHAR(100)` | `UNIQUE`, `NOT NULL` | Tên kênh thông báo |
| `channel_type` | `VARCHAR(30)` | `NOT NULL` | Loại kênh: `TELEGRAM`, `EMAIL`, `WEBHOOK`, `SLACK` |
| `config_json` | `JSONB` | `NOT NULL`, `DEFAULT '{}'` | Thông số kết nối (`chat_id`, `webhook_url`, `email_list`) |
| `is_active` | `BOOLEAN` | `NOT NULL`, `DEFAULT true` | Trạng thái kích hoạt kênh |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()` | Thời điểm tạo cấu hình |

---

## 4. Chiến lược Đánh chỉ mục (Indexes) & Tính toàn vẹn Dữ liệu

Để đáp ứng yêu cầu hiệu năng truy vấn lọc, tìm kiếm và gom nhóm của REST API (`NFR-001/003`), các chỉ mục (Index) sau bắt buộc phải được tạo trong migration Alembic:

```sql
-- 1. Tối ưu lọc & gom nhóm Node theo môi trường, trạng thái và DC/Rack (API-004, API-005, API-006)
CREATE INDEX idx_nodes_env_dc_rack ON nodes (environment_id, dc, rack) WHERE deleted_at IS NULL;
CREATE INDEX idx_nodes_env_provider_region ON nodes (environment_id, provider, region) WHERE deleted_at IS NULL;

-- 2. Tối ưu danh sách Container & Service theo Node/Environment (API-008, API-010, API-012)
CREATE UNIQUE INDEX uq_containers_node_runtime ON containers (node_id, runtime_id);
CREATE UNIQUE INDEX uq_services_env_name ON services (environment_id, name) WHERE deleted_at IS NULL;

-- 3. Tối ưu tra cứu Alert History theo fingerprint, thời gian và trạng thái (API-025, API-026)
CREATE INDEX idx_alert_history_fingerprint_status ON alert_history (fingerprint, status);
CREATE INDEX idx_alert_history_env_starts_at ON alert_history (environment_id, starts_at DESC);

-- 4. Tối ưu danh sách Incident, Timeline & Liên kết Alert (API-027..033)
CREATE INDEX idx_incidents_env_status_created ON incidents (environment_id, status, created_at DESC);
CREATE UNIQUE INDEX uq_incident_alerts_pair ON incident_alerts (incident_id, alert_fingerprint);
CREATE INDEX idx_incident_events_incident_created ON incident_events (incident_id, created_at ASC);

-- 5. Tối ưu truy vết Audit Logs theo Request-ID (NFR-021)
CREATE INDEX idx_audit_logs_request_id ON audit_logs (request_id);
```

## 5. Đối chiếu với Database.docx tại revision `0002_integrity`

Đã đối chiếu mục 2–4 của `Database.docx` với [SQLAlchemy metadata](../../backend/app/models/__init__.py)
và schema `public` trên PostgreSQL 17 sau khi chạy [0001_inventory](../../backend/alembic/versions/0001_inventory.py)
và [0002_integrity](../../backend/alembic/versions/0002_integrity.py). Các số liệu dưới đây
chỉ tính bảng nghiệp vụ. Alembic tự quản lý `alembic_version`. Model cũ `Item` dùng
metadata riêng và nằm ngoài thiết kế này.

| Hạng mục | Kết quả |
| --- | --- |
| Bảng và cột | Đủ 14 bảng, 122 cột. Mục 3 mô tả hai bảng liên kết trong cùng Bảng 7. |
| Kiểu dữ liệu | Khớp tên kiểu, độ dài `VARCHAR`, `UUID`, `INET`, `JSONB` và `TIMESTAMPTZ`. Hai cột `BIGSERIAL` dùng `BIGINT` với sequence. |
| Nullable và mặc định | 34 cột cho phép `NULL`, 88 cột `NOT NULL`. Có 43 giá trị mặc định khai báo trong tài liệu, ngoài hai sequence của `BIGSERIAL`. |
| Khóa chính | 12 khóa đơn `id` và hai khóa ghép trên `service_nodes` và `service_containers`. |
| Khóa ngoại | Đủ 19 liên kết, khớp cột đích và hành vi khi xóa. |
| Unique | 8 ràng buộc `UNIQUE` và 3 unique index ở mục 4. Tên dịch vụ chỉ cần duy nhất trong cùng môi trường khi `deleted_at IS NULL`. |
| Enum | Cả 7 kiểu khớp tên, giá trị và thứ tự. |
| Index | Đủ 10 index ở mục 4 và index riêng trên `alert_history.fingerprint`. PostgreSQL tạo thêm 22 index cho khóa chính và ràng buộc `UNIQUE`. |

### Quy tắc toàn vẹn khi ghi dữ liệu

Năm ràng buộc `CHECK` áp dụng cho các trường sau.

- `alert_history.status` chỉ nhận `FIRING` hoặc `RESOLVED` theo mô tả Bảng 8. Enum vẫn có đủ bốn trạng thái.
- `alert_history.fingerprint` phải có đúng 16 ký tự hex.
- `notification_channels.channel_type` nhận `TELEGRAM`, `EMAIL`, `WEBHOOK` hoặc `SLACK`.
- Khi sự cố ở trạng thái `RESOLVED`, dự án yêu cầu `resolution_note` có ít nhất 5 ký tự sau khi bỏ khoảng trắng hai đầu. Tài liệu chỉ yêu cầu có ghi chú.
- Với `STATUS_CHANGED` và `REOPENED`, dự án yêu cầu cả hai trạng thái cũ và mới có giá trị và khác nhau.

Dự án bổ sung `UNIQUE (fingerprint, starts_at)` để webhook có thể cập nhật cùng một lần
phát cảnh báo khi Alertmanager gửi lại. Revision `0002_integrity` tạo 8 trigger để
cập nhật `updated_at` trên 6 bảng, kiểm tra môi trường khi liên kết cảnh báo và ghi
sự kiện khi sự cố đổi trạng thái.

### Ghi người xử lý từ API-031

[Revision `0003_event_actor`](../../backend/alembic/versions/0003_event_actor.py) thay hàm của trigger
`infrawatch_record_incident_transition`. API-031 đặt `infrawatch.actor_id` trong phạm vi giao dịch.
Trigger ghi người thao tác vào `incident_events.actor_id` và dùng `statement_timestamp()` để lấy
thời điểm cập nhật sau khi đã lấy khóa. Khi không có danh tính, giá trị là `NULL`.
Migration giữ nguyên các sự kiện cũ. Cần nâng cấp trước khi triển khai API-031 để lưu đúng người thao tác.

### Kiểm tra lại

Từ thư mục `backend`, đặt `ALEMBIC_DATABASE_URL` trong phiên PowerShell theo
[hướng dẫn kết nối](../../backend/README.md#3-postgresql-và-migrations).
Khi chạy từ Windows, dùng `127.0.0.1` và `POSTGRES_PORT` trong `.env` ở thư mục gốc.
Trong mạng Compose, dùng `postgres:5432`. Kiểm tra đích bằng `current -v` trước khi nâng cấp.

```powershell
python -m alembic current -v
python -m alembic history
python -m alembic upgrade head
python -m alembic current
python -m alembic check
```

Để kiểm tra ràng buộc, index, trigger và quá trình nâng cấp rồi hạ phiên bản,
đặt `TEST_DATABASE_URL` trỏ đến PostgreSQL dành cho kiểm thử và chạy
`python -m pytest tests/test_database_integrity.py -q`. Bộ kiểm thử tạo schema tạm riêng.
