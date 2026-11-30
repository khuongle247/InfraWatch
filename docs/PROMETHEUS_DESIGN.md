# Thiết Kế Prometheus — Scrape Targets, Metrics, PromQL & Alert Flow

**Dự án:** InfraWatch (N4.7)  
**Nhánh:** `infra/prometheus-blackbox-alert-flow`  
**Ngày cập nhật:** 2026-11-30

---

## 1. Scrape Targets

Danh sách 7 scrape job được định nghĩa trong `infrastructure/prometheus/prometheus.yml` kèm `relabel_configs` để chuẩn hóa nhãn (`environment`, `node_id`, `service_name`):

| Job | Mục tiêu | Port | Nhãn định danh (Relabel) | Mô tả |
|-----|----------|------|--------------------------|-------|
| `prometheus` | `localhost:9090` | 9090 | — | Giám sát chính máy chủ Prometheus (self-monitoring) |
| `node-exporter-local` | `node-exporter:9100` | 9100 | `environment="local"`, `node_id="infrawatch-server-01"` | Metrics hệ điều hành máy chủ local |
| `node-exporter-cloud` | `[]` *(placeholder)* | 9100 | `environment="cloud"`, `node_id="cloud-vm-01"` | Metrics máy chủ Cloud (AWS `ap-southeast-1`) |
| `node-exporter-dc` | `[]` *(placeholder)* | 9100 | `environment="dc"`, `node_id="dc-rack-a-node-01"` | Metrics máy chủ Data Center (`DC-HCM-01`) |
| `cadvisor` | `cadvisor:8080` | 8080 | `environment="local"`, `node_id="infrawatch-server-01"` | Metrics tài nguyên từng Docker Container |
| `blackbox-http` | `backend:8000`, `frontend:80`, `prometheus:9090`, `grafana:3000` | 9115 | `environment="local"`, `node_id="infrawatch-server-01"`, `service_name="infrawatch-$1"` | Kiểm tra sẵn sàng HTTP (2xx) qua Blackbox từ các cổng container nội bộ |
| `blackbox-tcp` | `node-exporter:9100`, `cadvisor:8080`, `alertmanager:9093` | 9115 | `environment="local"`, `node_id="infrawatch-server-01"`, `service_name="infrawatch-$1"` | Kiểm tra kết nối cổng TCP qua Blackbox |

**Chu kỳ hoạt động mặc định (`global`):**
* `scrape_interval`: `15s`
* `evaluation_interval`: `15s`
* `scrape_timeout`: `10s`

---

## 2. Catalog Metrics & PromQL

### 2.1. Metrics Máy chủ (Host / Node Exporter)

| KPI | Metric | PromQL |
|-----|--------|--------|
| CPU Utilization % | `node_cpu_seconds_total` | `100 - (avg by (instance, environment, node_id) (rate(node_cpu_seconds_total{mode="idle"}[3m])) * 100)` |
| Memory Utilization % | `node_memory_MemAvailable_bytes`, `node_memory_MemTotal_bytes` | `(1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)) * 100` |
| Disk Utilization % | `node_filesystem_free_bytes`, `node_filesystem_size_bytes` | `(1 - (node_filesystem_free_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"})) * 100` |
| Network Receive Bytes/s | `node_network_receive_bytes_total` | `rate(node_network_receive_bytes_total{device!~"lo\|veth.*\|br-.*\|docker0"}[5m])` |
| Network Transmit Bytes/s | `node_network_transmit_bytes_total` | `rate(node_network_transmit_bytes_total{device!~"lo\|veth.*\|br-.*\|docker0"}[5m])` |
| Load Average 1m | `node_load1` | `node_load1` |
| Target Up | `up` | `up{job=~"node-exporter-.*"}` |

### 2.2. Metrics Container (cAdvisor)

| KPI | Metric | PromQL |
|-----|--------|--------|
| CPU Cores | `container_cpu_usage_seconds_total` | `sum by (name, instance, node_id) (rate(container_cpu_usage_seconds_total{name!=""}[3m]))` |
| Memory Working Set (MiB) | `container_memory_working_set_bytes` | `container_memory_working_set_bytes{name!=""} / 1024 / 1024` |
| Network RX Bytes/s | `container_network_receive_bytes_total` | `sum by (name) (rate(container_network_receive_bytes_total{name!=""}[5m]))` |
| Network TX Bytes/s | `container_network_transmit_bytes_total` | `sum by (name) (rate(container_network_transmit_bytes_total{name!=""}[5m]))` |
| Container Heartbeat Staleness | `container_last_seen` | `time() - last_over_time(container_last_seen{name=~"infrawatch-.*"}[10m])` |

### 2.3. Metrics Blackbox Exporter

| KPI | Metric | PromQL |
|-----|--------|--------|
| Probe Success | `probe_success` | `probe_success{job=~"blackbox-http\|blackbox-tcp"}` |
| Probe Duration | `probe_duration_seconds` | `probe_duration_seconds{job="blackbox-http"}` |

---

## 3. Alert Rules (Danh sách quy tắc cảnh báo)

### 3.1. Host Alerts (`infrastructure/prometheus/rules/host_alerts.yml`)

| Alert | Expression | Ngưỡng | For | Severity | Alert Group |
|-------|------------|--------|-----|----------|-------------|
| `NodeDown` | `up{job=~"node-exporter-.*"} == 0` | `= 0` | `30s` | `critical` | — |
| `HostHighCpuUsageWarning` | `100 - (avg by (instance, environment, node_id) (rate(node_cpu_seconds_total{mode="idle"}[3m])) * 100) > 80` | `> 80%` | `60s` | `warning` | `cpu` |
| `HostHighCpuUsageCritical` | `100 - (avg by (instance, environment, node_id) (rate(node_cpu_seconds_total{mode="idle"}[2m])) * 100) > 90` | `> 90%` | `30s` | `critical` | `cpu` |
| `HostHighMemoryUsageWarning` | `(1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)) * 100 > 85` | `> 85%` | `60s` | `warning` | `memory` |
| `HostHighMemoryUsageCritical` | `(1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)) * 100 > 95` | `> 95%` | `30s` | `critical` | `memory` |
| `HostDiskSpaceFillingWarning` | `(1 - (node_filesystem_free_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"})) * 100 > 85` | `> 85%` | `60s` | `warning` | `disk` |
| `HostDiskSpaceFillingCritical` | `(1 - (node_filesystem_free_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"})) * 100 > 95` | `> 95%` | `30s` | `critical` | `disk` |
| `HostHighNetworkUsage` | `rate(node_network_receive_bytes_total{device!~"lo\|veth.*\|br-.*\|docker0"}[5m]) > 100000000` | `> 100 MB/s` | `120s` | `warning` | `network` |

### 3.2. Container Alerts (`infrastructure/prometheus/rules/container_alerts.yml`)

| Alert | Expression | Ngưỡng | For | Severity | Ghi chú |
|-------|------------|--------|-----|----------|---------|
| `ContainerHighCpuUsage` | `sum by (name, instance, node_id) (rate(container_cpu_usage_seconds_total{name!=""}[3m])) > 1` | `> 1 core` | `60s` | `warning` | `alert_group: "cpu"` |
| `ContainerHighMemoryUsage` | `container_memory_working_set_bytes{name!=""} / 1024 / 1024 > 512` | `> 512 MiB` | `60s` | `warning` | `alert_group: "memory"` |
| `ContainerDown` | `(time() - last_over_time(container_last_seen{name=~"infrawatch-.*"}[10m])) > 25` | `> 25s` | `30s` | `critical` | Dùng `last_over_time` tránh staleness của cAdvisor; gán `service_name: "{{ $labels.name }}"` |

### 3.3. Blackbox Alerts (`infrastructure/prometheus/rules/blackbox_alerts.yml`)

| Alert | Expression | Ngưỡng | For | Severity | Ghi chú |
|-------|------------|--------|-----|----------|---------|
| `ServiceEndpointDown` | `probe_success{job=~"blackbox-http\|blackbox-tcp"} == 0 unless on(service_name) label_replace((time() - last_over_time(container_last_seen{name=~"infrawatch-.*"}[10m])) > 15, "service_name", "$1", "name", "(.*)")` | `= 0` | `30s` | `critical` | Tự động triệt tiêu nếu container tương ứng đã mất heartbeat (`unless`), tránh bắn trùng với `ContainerDown` |
| `BlackboxHighLatency` | `probe_duration_seconds{job="blackbox-http"} > 2 unless on(service_name) label_replace((time() - last_over_time(container_last_seen{name=~"infrawatch-.*"}[10m])) > 15, "service_name", "$1", "name", "(.*)")` | `> 2s` | `60s` | `warning` | Bỏ qua độ trễ khi container tương ứng đã mất heartbeat hơn `15s`, trước khi `ContainerDown` firing |

---

## 4. Alert Flow & Cấu Hình Alertmanager

### 4.1. Luồng xử lý cảnh báo
1. **Phát hiện vi phạm:** Prometheus đánh giá các rule mỗi `15s`. Khi điều kiện vượt ngưỡng duy trì đủ thời gian `for`, trạng thái chuyển từ `PENDING` sang `FIRING`.
2. **Chuyển tiếp:** Prometheus gửi HTTP `POST /api/v2/alerts` tới Alertmanager (`alertmanager:9093`).
3. **Gom nhóm & Ức chế:** Alertmanager phân nhóm theo `['alertname', 'environment', 'instance']`, áp dụng các quy tắc ức chế (`inhibit_rules`) để lọc cảnh báo hệ quả.
4. **Thông báo Telegram:** Alertmanager định dạng tin nhắn theo template HTML (lặp qua từng phần tử `{{ range .Alerts }}` để giữ đầy đủ `summary`, `description`, `StartsAt`, `EndsAt`) và gửi qua Telegram Bot API (`send_resolved: true`).

### 4.2. Tham số Routing & Throttling (`alertmanager.yml.example`)
* `group_by`: `['alertname', 'environment', 'instance']`
* `group_wait`: `10s`
* `group_interval`: `30s`
* `repeat_interval`: `1h`
* `resolve_timeout`: `5m`

### 4.3. Quy tắc ức chế (Inhibition Rules)

| Mã quy tắc | Source Alert (`critical`) | Target Alert bị ẩn | Nhãn đối chiếu (`equal`) | Mục đích |
|------------|---------------------------|--------------------|--------------------------|----------|
| **INH-01** | `NodeDown` | `ServiceEndpointDown`, `ContainerDown`, `HostHighCpuUsage.*`, `HostHighMemoryUsage.*`, `HostDiskSpaceFilling.*`, `HostHighNetworkUsage` | `environment`, `node_id` | Khi cả node mất kết nối, ẩn toàn bộ cảnh báo container, endpoint và tài nguyên trên node đó |
| **INH-02** | Bất kỳ `severity="critical"` | Bất kỳ `severity="warning"` | `environment`, `instance`, `alert_group` | Khi tài nguyên (`cpu`, `memory`, `disk`) chạm mức Critical, ẩn cảnh báo Warning cùng loại |
| **INH-03** | `ContainerDown` | `ServiceEndpointDown`, `BlackboxHighLatency` | `environment`, `service_name` | Khi container đã dừng, ẩn cảnh báo endpoint và độ trễ Blackbox của chính service đó |

---

## 5. Tệp Cấu Hình Liên Quan

| Tệp | Mục đích |
|-----|----------|
| `docker-compose.yml` | Khởi chạy `prometheus`, `alertmanager`, `node-exporter`, `cadvisor`, `blackbox-exporter`. Service `alertmanager` dùng `entrypoint` chạy `sed` để thay `${TELEGRAM_BOT_TOKEN}` và `${TELEGRAM_CHAT_ID}` từ `.env` sang `/tmp/alertmanager.yml` |
| `infrastructure/prometheus/blackbox.yml` | Cấu hình module kiểm tra `http_2xx` và `tcp_connect` |
| `infrastructure/prometheus/prometheus.yml` | Định nghĩa 7 scrape jobs và `relabel_configs` chuẩn hóa nhãn |
| `infrastructure/prometheus/rules/host_alerts.yml` | 8 quy tắc cảnh báo cho tài nguyên máy chủ (Host) |
| `infrastructure/prometheus/rules/container_alerts.yml` | 3 quy tắc cảnh báo cho Docker Container |
| `infrastructure/prometheus/rules/blackbox_alerts.yml` | 2 quy tắc cảnh báo cho HTTP/TCP Endpoints |
| `infrastructure/alertmanager/alertmanager.yml.example` | Template cấu hình Alertmanager (sử dụng biến môi trường, không hardcode token) |

---

## 6. Lệnh Kiểm Tra & Vận Hành

```bash
# 1. Kiểm tra cú pháp cấu hình Prometheus và toàn bộ Alert Rules
docker exec infrawatch-prometheus promtool check config /etc/prometheus/prometheus.yml
docker exec infrawatch-prometheus promtool check rules /etc/prometheus/rules/*.yml

# 2. Reload nóng Prometheus sau khi sửa prometheus.yml hoặc rules/*.yml
docker exec infrawatch-prometheus kill -HUP 1

# 3. Khởi tạo lại Alertmanager khi thay đổi .env hoặc alertmanager.yml.example
docker compose up -d --force-recreate alertmanager

# 4. Kiểm tra danh sách targets và rule groups đang hoạt động qua API
curl -s http://localhost:9090/api/v1/targets | jq '.data.activeTargets[].labels.job'
curl -s http://localhost:9090/api/v1/rules | jq '.data.groups[].name'