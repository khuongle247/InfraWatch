# Đặc tả Quy tắc Cảnh báo & Ức chế (Alert & Inhibition Rules Specification) — InfraWatch (N4.7)

- **Người đề xuất (QA Specification):** M06 – QA & Testing Engineer 
- **Người tiếp nhận triển khai:** M03 – Monitoring & Alerting Engineer
- **Trạng thái tài liệu:** `[Draft / Proposed - Pending M03 & Leader Review]` (Phục vụ chốt `OI-004`, `OI-005` trong `InfraWatch - SRS.docx` v1.0)

> **Nguyên tắc thiết kế & Ràng buộc môi trường Lab (`infrawatch-server`):**
> 1. Toàn bộ ngưỡng định lượng và thời gian duy trì (`for`) dưới đây mang nhãn `[Proposed]`, chỉ khóa chính thức sau khi chạy thực nghiệm đo baseline 5–10 lần và được PM/mentor VNPT NET xác nhận (`CON-007`).
> 2. **Phân tầng thời gian duy trì (`for`) trên môi trường lab** để cân bằng tốc độ phát hiện và chống báo động giả (`KPI-006`, `KPI-008`): giữ **`for: 30s`** cho nhóm Availability (`NodeDown`, `ContainerDown`, `ServiceEndpointDown`) và mức **`Critical`** (`CPU > 90%` dùng `rate(...[2m])`, `RAM > 95%`, `Disk > 95%`) để đạt mục tiêu **`MTTD < 60s`** (`KPI-001`); dùng **`for: 60s`** cho các cảnh báo **`Warning`** tài nguyên Host/Container & độ trễ (`CPU > 80%` dùng `[3m]`, `RAM > 85%`, `Disk > 85%`, `Container CPU > 1 core` dùng `[3m]`, `Container RAM > 512 MiB`, `Blackbox Latency > 2s`); dùng cửa sổ **`[5m]`** kèm **`for: 120s`** cho `HostHighNetworkUsage` (`> 100 MB/s`) để chống nhiễu lưu lượng mạng tức thời.
> 3. Các kịch bản tiêm lỗi Disk bắt buộc ghi tệp thử nghiệm tại `/var/tmp` (thuộc phân vùng gốc `/` dung lượng `74 GB`), tuyệt đối không ghi vào `/tmp` (`tmpfs` `2.7 GB` nằm trên RAM).

---

## 1. Danh mục 13 Alert Rules Cốt lõi (Prometheus — `FR-ALT-001..003`)

Bám sát các kịch bản kiểm thử `TC-001` đến `TC-009` trong `SRS v1.0` và bộ `docs/TEST_CASES.md`:

| Mã Rule (`alertname`) | Nhóm & Mã SRS | Biểu thức PromQL Đề xuất | Ngưỡng & `for` (`[Proposed]`) | Severity | Labels Bắt buộc (`FR-ALT-003`) | Kịch bản QA Kiểm chứng |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **NodeDown** | Node / Cloud / DC<br>*(FR-NODE-003, FR-CLOUD-007, FR-DC-007)* | `up{job=~"node-exporter-.*"} == 0` | `== 0`<br>`for: 30s` | `critical` | `environment`, `instance`, `node_id` | `TC-CHAOS-03`<br>`TC-ENV-02` |
| **HostHighCpuUsageWarning** | Host Resource<br>*(FR-NODE-004)* | `100 - (avg by (instance, environment, node_id) (rate(node_cpu_seconds_total{mode="idle"}[3m])) * 100) > 80` | `> 80%`<br>`for: 60s` | `warning` | `environment`, `instance`, `node_id`, `alert_group="cpu"` | `TC-CHAOS-01`<br>`TC-CHAOS-04` |
| **HostHighCpuUsageCritical** | Host Resource<br>*(FR-NODE-004)* | `100 - (avg by (instance, environment, node_id) (rate(node_cpu_seconds_total{mode="idle"}[2m])) * 100) > 90` | `> 90%`<br>`for: 30s` | `critical` | `environment`, `instance`, `node_id`, `alert_group="cpu"` | `TC-CHAOS-01` |
| **HostHighMemoryUsageWarning** | Host Resource<br>*(FR-NODE-005)* | `(1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)) * 100 > 85` | `> 85%`<br>`for: 60s` | `warning` | `environment`, `instance`, `node_id`, `alert_group="memory"` | `SRS TC-002` |
| **HostHighMemoryUsageCritical** | Host Resource<br>*(FR-NODE-005)* | `(1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)) * 100 > 95` | `> 95%`<br>`for: 30s` | `critical` | `environment`, `instance`, `node_id`, `alert_group="memory"` | `SRS TC-002` |
| **HostDiskSpaceFillingWarning** | Host Resource<br>*(FR-NODE-006)* | `(1 - (node_filesystem_free_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"})) * 100 > 85` | `> 85%`<br>`for: 60s` | `warning` | `environment`, `instance`, `node_id`, `mountpoint="/"`, `alert_group="disk"` | `TC-CHAOS-02` |
| **HostDiskSpaceFillingCritical** | Host Resource<br>*(FR-NODE-006)* | `(1 - (node_filesystem_free_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"})) * 100 > 95` | `> 95%`<br>`for: 30s` | `critical` | `environment`, `instance`, `node_id`, `mountpoint="/"`, `alert_group="disk"` | `TC-CHAOS-02` |
| **HostHighNetworkUsage** | Host Resource<br>*(FR-NODE-007)* | `rate(node_network_receive_bytes_total{device!~"lo\|veth.*\|br-.*\|docker0"}[5m]) > 100000000` | `> 100 MB/s`<br>`for: 120s` | `warning` | `environment`, `instance`, `node_id`, `alert_group="network"` | `SRS TC-004` (`FR-NODE-007`) |
| **ContainerHighCpuUsage** | Container<br>*(FR-CON-004)* | `sum by (name, instance, node_id) (rate(container_cpu_usage_seconds_total{name!=""}[3m])) > 1` | `> 1 core`<br>`for: 60s` | `warning` | `environment`, `node_id`, `name`, `alert_group="cpu"` | `TC-DATA-02` |
| **ContainerHighMemoryUsage** | Container<br>*(FR-CON-004)* | `container_memory_working_set_bytes{name!=""} / 1024 / 1024 > 512` | `> 512 MiB`<br>`for: 60s` | `warning` | `environment`, `node_id`, `name`, `alert_group="memory"` | `TC-DATA-02` |
| **ContainerDown** | Container<br>*(FR-CON-006)* | `(time() - last_over_time(container_last_seen{name=~"infrawatch-.*"}[10m])) > 25` | `> 25s`<br>`for: 30s` | `critical` | `environment`, `node_id`, `name`, `service_name` | `TC-CHAOS-03`<br>`TC-CHAOS-05` |
| **ServiceEndpointDown** | Service Probe<br>*(FR-SVC-005)* | `probe_success{job=~"blackbox-http\|blackbox-tcp"} == 0` *(kèm `unless on(service_name)` container down)* | `== 0`<br>`for: 30s` | `critical` | `environment`, `node_id`, `instance`, `job`, `service_name` | `TC-CHAOS-03`<br>`SRS TC-009` |
| **BlackboxHighLatency** | Service Probe<br>*(FR-SVC-004)* | `probe_duration_seconds{job="blackbox-http"} > 2` | `> 2s`<br>`for: 60s` | `warning` | `environment`, `node_id`, `instance`, `service_name` | `FR-SVC-004` |

*(Ghi chú kỹ thuật cho M03 & QA: (1) Nhóm CPU phân tầng dùng `rate(...[2m])` + `for: 30s` cho mức Critical và `rate(...[3m])` + `for: 60s` cho mức Warning để lọc nhiễu `Short CPU Spike` 10 giây ở `TC-CHAOS-04`; khi chạy `TC-CHAOS-01` cần duy trì tải tối thiểu `220s–240s` để đẩy trung bình 3 phút vượt ngưỡng. (2) Ở rule `ContainerDown`, dùng `last_over_time(container_last_seen[10m]) > 25` thay vì `absent()` để bắt chính xác từng container đơn lẻ bị dừng, giữ nguyên nhãn `name` và tránh mất series do staleness của `cAdvisor v0.61.1`.)*

---

## 2. Danh mục 3 Inhibition Rules (Quy tắc Ức chế Chống Spam — `FR-ALT-009`, `BR-007`)

Cấu hình trong `infrastructure/alertmanager/alertmanager.yml` (`inhibit_rules`) nhằm ngăn gửi các cảnh báo hệ quả (cảnh báo phụ) khi nguyên nhân gốc (cảnh báo cấp cao) đã kích hoạt, phục vụ kiểm thử `TC-ALT-01` (`SRS TC-013`):

| Mã Quy tắc | Cảnh báo Nguồn (`source_matchers`) | Cảnh báo Bị Ức chế (`target_matchers`) | Nhãn Khớp (`equal`) | Mục đích Nghiệp vụ & Kịch bản Test (`TC-ALT-01`) |
| :--- | :--- | :--- | :--- | :--- |
| **INH-01**<br>*(Node Down ức chế lỗi thành phần trên Node)* | `alertname = "NodeDown"`<br>`severity = "critical"` | `alertname =~ "ServiceEndpointDown\|ContainerDown\|HostHighCpuUsage.*\|HostHighMemoryUsage.*\|HostDiskSpaceFilling.*\|HostHighNetworkUsage"` | `['environment', 'node_id']` | Khi máy chủ/node bị sập (`NodeDown`), các container và dịch vụ trên node đó đương nhiên mất kết nối. Quy tắc này chặn toàn bộ cảnh báo phụ trên cùng `instance`, chỉ gửi **01 tin Telegram** báo `NodeDown`. |
| **INH-02**<br>*(Critical ức chế Warning cùng nhóm tài nguyên)* | `severity = "critical"` | `severity = "warning"` | `['environment', 'instance', 'alert_group']` | Khi CPU, RAM hoặc Disk của cùng một node vượt ngưỡng `Critical` (`> 90%` / `> 95%`), ẩn thông báo mức `Warning` (`> 80%` / `> 85%`) cùng nhóm `alert_group` (`cpu`, `memory`, `disk`) để tránh gửi 2 tin nhắn trùng lặp cho cùng 1 sự cố đang leo thang mà không chặn nhầm cảnh báo của tài nguyên khác. |
| **INH-03**<br>*(Container Down ức chế Blackbox Service Down)* | `alertname = "ContainerDown"`<br>`severity = "critical"` | `alertname =~ "ServiceEndpointDown\|BlackboxHighLatency"` | `['environment', 'service_name']` | Khi container ứng dụng (ví dụ `infrawatch-backend`, `infrawatch-grafana`) đã dừng hoặc treo (`ContainerDown`), tự động chặn cả cảnh báo mất kết nối (`ServiceEndpointDown`) lẫn cảnh báo độ trễ cao (`BlackboxHighLatency`) của dịch vụ đó, chỉ gửi **01 tin Telegram** gốc. |

---

## 3. Đề xuất Tham số Grouping & Deduplication trên Alertmanager (`FR-ALT-007`, `FR-ALT-008`, `OI-004`)

Đảm bảo mục tiêu KPI **`Notification Time < 15s`** (`KPI-002`) và chống lặp thông báo khi kiểm thử `TC-CHAOS-05` (Alert Flapping):

- **`group_by`:** `['alertname', 'environment', 'instance']` *(gom nhóm các cảnh báo cùng loại trên cùng môi trường/node nhưng vẫn tách bạch rõ `Local`, `Cloud`, `DC` theo `OI-004`)*.
- **`group_wait`:** `10s` *(chờ 10 giây để gom các alert bùng phát cùng lúc trước khi gửi gói tin Telegram đầu tiên, đảm bảo `T2 - T1 < 15s`)*.
- **`group_interval`:** `30s` *(khoảng cách tối thiểu trước khi gửi cập nhật nếu có thêm alert mới vào cùng group)*.
- **`repeat_interval`:** `1h` *(chống gửi lặp lại cùng một cảnh báo chưa xử lý trong 1 giờ — Deduplication)*.
