# Đặc tả Quy tắc Cảnh báo & Ức chế (Alert & Inhibition Rules Specification) — InfraWatch (N4.7)

- **Người đề xuất (QA Specification):** M06 – QA & Testing Engineer 
- **Người tiếp nhận triển khai:** M03 – Monitoring & Alerting Engineer
- **Trạng thái tài liệu:** `[Draft / Proposed - Pending M03 & Leader Review]` (Phục vụ chốt `OI-004`, `OI-005` trong `InfraWatch - SRS.docx` v1.0)

> **Nguyên tắc thiết kế & Ràng buộc môi trường Lab (`infrawatch-server`):**
> 1. Toàn bộ ngưỡng định lượng và thời gian duy trì (`for`) dưới đây mang nhãn `[Proposed]`, chỉ khóa chính thức sau khi chạy thực nghiệm đo baseline 5–10 lần và được PM/mentor VNPT NET xác nhận (`CON-007`).
> 2. Để đảm bảo mục tiêu KPI phát hiện sự cố **`MTTD < 60s`** (`KPI-001`) với `scrape_interval: 15s` và `evaluation_interval: 15s`, thời gian duy trì trên môi trường lab được đề xuất là **`for: 30s`** (tổng độ trễ lý thuyết $15\text{s} + 15\text{s} + 30\text{s} \approx 45\text{s}\text{–}60\text{s}$).
> 3. Các kịch bản tiêm lỗi Disk bắt buộc ghi tệp thử nghiệm tại `/var/tmp` (thuộc phân vùng gốc `/` dung lượng `74 GB`), tuyệt đối không ghi vào `/tmp` (`tmpfs` `2.7 GB` nằm trên RAM).

---

## 1. Danh mục 8 Alert Rules Cốt lõi (Prometheus — `FR-ALT-001..003`)

Bám sát các kịch bản kiểm thử `TC-001` đến `TC-009` trong `SRS v1.0` và bộ `docs/TEST_CASES.md`:

| Mã Rule (`alertname`) | Nhóm & Mã SRS | Biểu thức PromQL Đề xuất | Ngưỡng & `for` (`[Proposed]`) | Severity | Labels Bắt buộc (`FR-ALT-003`) | Kịch bản QA Kiểm chứng |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **NodeDown** | Node / Cloud / DC<br>*(FR-NODE-003, FR-CLOUD-007, FR-DC-007)* | `up{job=~"node-exporter\|cloud-nodes\|dc-nodes"} == 0` | `== 0`<br>`for: 30s` | `critical` | `environment`, `instance`, `node_id` *(kèm `provider/region` hoặc `dc_id/rack_id`)* | `TC-CHAOS-03`<br>`TC-ENV-02` |
| **HostHighCpuUsageWarning** | Host Resource<br>*(FR-NODE-004)* | `100 - (avg by (instance, environment) (rate(node_cpu_seconds_total{mode="idle"}[2m])) * 100) > 80` | `> 80%`<br>`for: 30s` | `warning` | `environment`, `instance`, `alert_group="cpu"` | `TC-CHAOS-01`<br>`TC-CHAOS-04` *(spike 10s)* |
| **HostHighCpuUsageCritical** | Host Resource<br>*(FR-NODE-004)* | `100 - (avg by (instance, environment) (rate(node_cpu_seconds_total{mode="idle"}[2m])) * 100) > 90` | `> 90%`<br>`for: 30s` | `critical` | `environment`, `instance`, `alert_group="cpu"` | `TC-CHAOS-01` |
| **HostHighMemoryUsage** | Host Resource<br>*(FR-NODE-005)* | `(1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)) * 100 > 85` *(và `> 95` cho Critical)* | `> 85%` *(Warning)*<br>`> 95%` *(Critical)*<br>`for: 30s` | `warning` / `critical` | `environment`, `instance`, `alert_group="memory"` | `SRS TC-002` |
| **HostDiskSpaceFilling** | Host Resource<br>*(FR-NODE-006)* | `(1 - (node_filesystem_free_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"})) * 100 > 85` *(và `> 95` cho Critical)* | `> 85%` *(Warning)*<br>`> 95%` *(Critical)*<br>`for: 30s` | `warning` / `critical` | `environment`, `instance`, `mountpoint="/"`, `alert_group="disk"` | `TC-CHAOS-02` *(test tại `/var/tmp`)* |
| **ContainerDown** | Container<br>*(FR-CON-006)* | `(time() - last_over_time(container_last_seen{name=~"infrawatch-.*"}[10m])) > 30` | `> 30s`<br>`for: 30s` | `critical` | `environment`, `instance`, `name`, `service_name` | `TC-CHAOS-03`<br>`TC-CHAOS-05` *(Flapping)* |
| **ContainerHighMemory** | Container<br>*(FR-CON-004)* | `container_memory_working_set_bytes{name!=""} / 1024 / 1024 > 512` | `> 512 MiB` *(hoặc `> 80%` limit)*<br>`for: 30s` | `warning` | `environment`, `instance`, `name` | `TC-DATA-02` |
| **ServiceEndpointDown** | Service Probe<br>*(FR-SVC-005)* | `probe_success{job=~"blackbox-http\|blackbox-tcp"} == 0` | `== 0`<br>`for: 30s` | `critical` | `environment`, `instance`, `job`, `service_name` | `TC-CHAOS-03`<br>`SRS TC-009` |

*(Ghi chú kỹ thuật cho M03: (1) Ở 2 rule CPU, sử dụng cửa sổ trượt `rate(...[2m])` thay vì `[5m]` trên môi trường lab để mức trung bình phản ánh kịp thời trong 60–90 giây khi chạy `stress-ng`, đồng thời vẫn đủ độ trễ lọc nhiễu `Short CPU Spike` 10 giây ở `TC-CHAOS-04`. (2) Ở rule `ContainerDown`, dùng `last_over_time(container_last_seen[10m])` thay vì `absent()` để bắt chính xác từng container đơn lẻ bị dừng, giữ nguyên nhãn `name` và không bị mất series do cơ chế staleness của `cAdvisor v0.61.1`.)*

---

## 2. Danh mục 3 Inhibition Rules (Quy tắc Ức chế Chống Spam — `FR-ALT-009`, `BR-007`)

Cấu hình trong `infrastructure/alertmanager/alertmanager.yml` (`inhibit_rules`) nhằm ngăn gửi các cảnh báo hệ quả (cảnh báo phụ) khi nguyên nhân gốc (cảnh báo cấp cao) đã kích hoạt, phục vụ kiểm thử `TC-ALT-01` (`SRS TC-013`):

| Mã Quy tắc | Cảnh báo Nguồn (`source_matchers`) | Cảnh báo Bị Ức chế (`target_matchers`) | Nhãn Khớp (`equal`) | Mục đích Nghiệp vụ & Kịch bản Test (`TC-ALT-01`) |
| :--- | :--- | :--- | :--- | :--- |
| **INH-01**<br>*(Node Down ức chế lỗi thành phần trên Node)* | `alertname = "NodeDown"`<br>`severity = "critical"` | `alertname =~ "ServiceEndpointDown\|ContainerDown\|HostHighCpuUsage.*\|HostHighMemoryUsage\|HostDiskSpaceFilling"` | `['environment', 'instance']` | Khi máy chủ/node bị sập (`NodeDown`), các container và dịch vụ trên node đó đương nhiên mất kết nối. Quy tắc này chặn toàn bộ cảnh báo phụ trên cùng `instance`, chỉ gửi **01 tin Telegram** báo `NodeDown`. |
| **INH-02**<br>*(Critical ức chế Warning cùng nhóm tài nguyên)* | `severity = "critical"` | `severity = "warning"` | `['environment', 'instance', 'alert_group']` | Khi CPU, RAM hoặc Disk của cùng một node vượt ngưỡng `Critical` (`> 90%` / `> 95%`), ẩn thông báo mức `Warning` (`> 80%` / `> 85%`) cùng nhóm `alert_group` (`cpu`, `memory`, `disk`) để tránh gửi 2 tin nhắn trùng lặp cho cùng 1 sự cố đang leo thang mà không chặn nhầm cảnh báo của tài nguyên khác. |
| **INH-03**<br>*(Container Down ức chế Blackbox Service Down)* | `alertname = "ContainerDown"`<br>`severity = "critical"` | `alertname = "ServiceEndpointDown"` | `['environment', 'service_name']` | Khi container ứng dụng (ví dụ `infrawatch-grafana` hoặc `infrawatch-backend`) đã bị dừng (`ContainerDown`), chặn cảnh báo `ServiceEndpointDown` từ Blackbox Exporter có cùng nhãn `service_name` để tránh báo đôi. |

---

## 3. Đề xuất Tham số Grouping & Deduplication trên Alertmanager (`FR-ALT-007`, `FR-ALT-008`, `OI-004`)

Đảm bảo mục tiêu KPI **`Notification Time < 15s`** (`KPI-002`) và chống lặp thông báo khi kiểm thử `TC-CHAOS-05` (Alert Flapping):

- **`group_by`:** `['alertname', 'environment', 'instance']` *(gom nhóm các cảnh báo cùng loại trên cùng môi trường/node nhưng vẫn tách bạch rõ `Local`, `Cloud`, `DC` theo `OI-004`)*.
- **`group_wait`:** `10s` *(chờ 10 giây để gom các alert bùng phát cùng lúc trước khi gửi gói tin Telegram đầu tiên, đảm bảo `T2 - T1 < 15s`)*.
- **`group_interval`:** `30s` *(khoảng cách tối thiểu trước khi gửi cập nhật nếu có thêm alert mới vào cùng group)*.
- **`repeat_interval`:** `1h` *(chống gửi lặp lại cùng một cảnh báo chưa xử lý trong 1 giờ — Deduplication)*.
