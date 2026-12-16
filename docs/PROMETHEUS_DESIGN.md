# Thiết Kế Prometheus — Scrape Targets, Metrics, PromQL & Alert Flow

**Dự án:** InfraWatch (N4.7)  
**Nhánh:** `infra/metric-label-convention`

---

## 1. Scrape Targets

Chín scrape jobs được định nghĩa trong `infrastructure/prometheus/prometheus.yml`. Target dùng chung các nhãn `environment`, `site`, `cluster`, `node_id`; Blackbox probes có `service_name` tường minh:

| Job | Mục tiêu | Port | Nhãn định danh (Relabel) | Mô tả |
|-----|----------|------|--------------------------|-------|
| `prometheus` | `localhost:9090` | 9090 | — | Giám sát chính máy chủ Prometheus (self-monitoring) |
| `node-exporter-local` | `node-exporter:9100` | 9100 | `local`, `lab-site-01`, `infrawatch-lab`, `monitoring-vm-01` | Metrics OS của VM chạy monitoring |
| `node-exporter-cloud` | `[]` *(placeholder)* | 9100 | `cloud`, `lab-site-01`, `infrawatch-lab`, `cloud-vm-01` | VM Cloud giả lập; điền địa chỉ khi VM sẵn sàng |
| `node-exporter-dc` | `[]` *(placeholder)* | 9100 | `dc`, `lab-site-01`, `infrawatch-lab`, `dc-vm-01`, `rack-sim-01` | VM DC giả lập; điền địa chỉ khi VM sẵn sàng |
| `cadvisor` | `cadvisor:8080` | 8080 | Nhãn của `monitoring-vm-01` | Metrics container trên VM monitoring |
| `alertmanager` | `alertmanager:9093` | 9093 | Nhãn của `monitoring-vm-01` | Self-monitoring Alertmanager |
| `blackbox-exporter` | `blackbox-exporter:9115` | 9115 | Nhãn của `monitoring-vm-01` | Self-monitoring Blackbox Exporter |
| `blackbox-http` | Backend `/health`, frontend `/`, Prometheus `/-/healthy`, Grafana `/api/health` | 9115 | Nhãn node sở hữu và `service_name` tường minh | Probe HTTP qua cổng nội bộ Docker |
| `blackbox-tcp` | Node Exporter, cAdvisor, Alertmanager, Blackbox Exporter | 9115 | Nhãn node sở hữu và `service_name` tường minh | Probe kết nối TCP |

`environment`, `site` và `cluster` lần lượt dùng `local|cloud|dc`, `lab-site-01`, `infrawatch-lab`. Hai target Cloud/DC đang để trống; chúng không đại diện endpoint hoạt động cho đến khi điền địa chỉ thật.

**Chu kỳ hoạt động mặc định (`global`):**
* `scrape_interval`: `15s`
* `evaluation_interval`: `15s`
* `scrape_timeout`: `10s`

---

## 2. Catalog Metrics & PromQL

### 2.1. Metrics Máy chủ (Host / Node Exporter)

| KPI | Metric | PromQL |
|-----|--------|--------|
| CPU Utilization % | `node_cpu_seconds_total` | `100 - (avg by (instance, environment, site, cluster, node_id) (rate(node_cpu_seconds_total{mode="idle"}[3m])) * 100)` |
| Memory Utilization % | `node_memory_MemAvailable_bytes`, `node_memory_MemTotal_bytes` | `(1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)) * 100` |
| Disk Utilization % | `node_filesystem_free_bytes`, `node_filesystem_size_bytes` | `(1 - (node_filesystem_free_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"})) * 100` |
| Network Receive Bytes/s | `node_network_receive_bytes_total` | `rate(node_network_receive_bytes_total{device!~"lo\|veth.*\|br-.*\|docker0"}[5m])` |
| Network Transmit Bytes/s | `node_network_transmit_bytes_total` | `rate(node_network_transmit_bytes_total{device!~"lo\|veth.*\|br-.*\|docker0"}[5m])` |
| Load Average 1m | `node_load1` | `node_load1` |
| Target Up | `up` | `up` (all configured scrape jobs; Cloud/DC placeholders have no active series) |
| Host metric freshness | `infrawatch:host_metric_freshness` | Per Node Exporter, `1` means CPU, memory, or filesystem metrics were present within `30s`; `0` means stale |

### 2.2. Metrics Container (cAdvisor)

| KPI | Metric | PromQL |
|-----|--------|--------|
| CPU Cores | `container_cpu_usage_seconds_total` | `sum by (name, instance, environment, site, cluster, node_id) (rate(container_cpu_usage_seconds_total{name=~"/?infrawatch-.*"}[3m]))` |
| Memory Working Set (MiB) | `container_memory_working_set_bytes` | `container_memory_working_set_bytes{name!=""} / 1024 / 1024` |
| Network RX Bytes/s | `container_network_receive_bytes_total` | `sum by (name) (rate(container_network_receive_bytes_total{name!=""}[5m]))` |
| Network TX Bytes/s | `container_network_transmit_bytes_total` | `sum by (name) (rate(container_network_transmit_bytes_total{name!=""}[5m]))` |
| Container Heartbeat Staleness | `container_last_seen` | `time() - last_over_time(container_last_seen{name=~"/?infrawatch-.*"}[10m])` |

### 2.3. Metrics Blackbox Exporter

| KPI | Metric | PromQL |
|-----|--------|--------|
| Probe Success | `probe_success` | `probe_success{job=~"blackbox-http\|blackbox-tcp"}` |
| Probe Duration | `probe_duration_seconds` | `probe_duration_seconds{job="blackbox-http"}` |

---

## 3. Alert Rules (Danh sách quy tắc cảnh báo)

### 3.1. Host Alerts (`infrastructure/prometheus/rules/host_alerts.yml`)

| Alert | Expression | Ngưỡng | For | Severity | Class | Alert Group |
|-------|------------|--------|-----|----------|-------|-------------|
| `NodeDown` | `up{job=~"node-exporter-.*"} == 0` | `= 0` | `30s` | `critical` | `availability` | — |
| `ScrapeTargetDown` | `up{job!~"node-exporter-.*"} == 0` | `= 0` | `30s` | `critical` | `monitoring_health` | — |
| `HostMetricsStale` | `infrawatch:host_metric_freshness == 0` | Required metric absent for `30s` | Immediate | `warning` | `monitoring_health` | `metric_group` |
| `HostHighCpuUsageWarning` | CPU utilization by `instance,environment,site,cluster,node_id` > 80 | `> 80%` | `60s` | `warning` | `resource` | `cpu` |
| `HostHighCpuUsageCritical` | CPU utilization by `instance,environment,site,cluster,node_id` > 90 | `> 90%` | `30s` | `critical` | `resource` | `cpu` |
| `HostHighMemoryUsageWarning` | `(1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)) * 100 > 85` | `> 85%` | `60s` | `warning` | `resource` | `memory` |
| `HostHighMemoryUsageCritical` | `(1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)) * 100 > 95` | `> 95%` | `30s` | `critical` | `resource` | `memory` |
| `HostDiskSpaceFillingWarning` | `(1 - (node_filesystem_free_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"})) * 100 > 85` | `> 85%` | `60s` | `warning` | `resource` | `disk` |
| `HostDiskSpaceFillingCritical` | `(1 - (node_filesystem_free_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"})) * 100 > 95` | `> 95%` | `30s` | `critical` | `resource` | `disk` |
| `HostHighNetworkUsage` | `rate(node_network_receive_bytes_total{device!~"lo\|veth.*\|br-.*\|docker0"}[5m]) > 100000000` | `> 100 MB/s` | `120s` | `warning` | `resource` | `network` |

### 3.2. Container Alerts (`infrastructure/prometheus/rules/container_alerts.yml`)

| Alert | Expression | Ngưỡng | For | Severity | Ghi chú |
|-------|------------|--------|-----|----------|---------|
| `ContainerHighCpuUsage` | CPU usage grouped by name and canonical node labels > 1 | `> 1 core` | `60s` | `warning` | `resource`, `cpu` |
| `ContainerHighMemoryUsage` | Working set for `infrawatch-*` > 512 MiB | `> 512 MiB` | `60s` | `warning` | `resource`, `memory` |
| `ContainerDown` | `time() - last_over_time(container_last_seen{name=~"/?infrawatch-.*"}[10m]) > 25`, with normalized `service_name` | `> 25s` | `30s` | `critical` | `availability` |

### 3.3. Blackbox Alerts (`infrastructure/prometheus/rules/blackbox_alerts.yml`)

| Alert | Expression | Ngưỡng | For | Severity | Ghi chú |
|-------|------------|--------|-----|----------|---------|
| `ServiceEndpointDown` | `probe_success == 0 unless on(environment,cluster,service_name)` matching stale container heartbeat | `= 0` | `30s` | `critical` | `availability`; avoids duplicate local container/probe outage alerts |
| `BlackboxHighLatency` | `probe_duration_seconds{job="blackbox-http"} > 2 and probe_success == 1`, excluding stale container heartbeat | `> 2s` | `60s` | `warning` | `performance`; only reports latency for successful probes |

---

## 4. Alert Flow & Cấu Hình Alertmanager

### 4.1. Luồng xử lý cảnh báo
1. **Phát hiện vi phạm:** Prometheus đánh giá các rule mỗi `15s`. Khi điều kiện vượt ngưỡng duy trì đủ thời gian `for`, trạng thái chuyển từ `PENDING` sang `FIRING`.
2. **Chuyển tiếp:** Prometheus gửi HTTP `POST /api/v2/alerts` tới Alertmanager (`alertmanager:9093`).
3. **Gom nhóm & Ức chế:** Alertmanager phân nhóm theo `['alertname', 'environment', 'site', 'node_id', 'service_name']`, áp dụng các quy tắc ức chế (`inhibit_rules`) để lọc cảnh báo hệ quả.
4. **Thông báo Telegram:** Alertmanager định dạng tin nhắn theo template HTML (lặp qua từng phần tử `{{ range .Alerts }}` để giữ đầy đủ `summary`, `description`, `StartsAt`, `EndsAt`) và gửi qua Telegram Bot API (`send_resolved: true`).

### 4.2. Tham số Routing & Throttling (`alertmanager.yml.example`)
* `group_by`: `['alertname', 'environment', 'site', 'node_id', 'service_name']`
* `group_wait`: `10s`
* `group_interval`: `30s`
* `repeat_interval`: `1h`
* `resolve_timeout`: `5m`

### 4.3. Quy tắc ức chế (Inhibition Rules)

| Mã quy tắc | Source Alert (`critical`) | Target Alert bị ẩn | Nhãn đối chiếu (`equal`) | Mục đích |
|------------|---------------------------|--------------------|--------------------------|----------|
| **INH-01** | `NodeDown` | `ScrapeTargetDown`, `ServiceEndpointDown`, `BlackboxHighLatency`, `ContainerDown`, host resource alerts | `environment`, `node_id` | Khi cả node mất kết nối, ẩn toàn bộ cảnh báo scrape, container, endpoint và tài nguyên trên node đó |
| **INH-02** | `severity="critical"` và `alert_class="resource"` | `severity="warning"` và `alert_class="resource"` | `environment`, `node_id`, `alert_group` | Khi tài nguyên cùng loại trên cùng node chạm mức Critical, ẩn Warning |
| **INH-03** | `ContainerDown` | `ServiceEndpointDown`, `BlackboxHighLatency` | `environment`, `cluster`, `service_name` | Khi container đã dừng, ẩn cảnh báo probe của đúng service |
| **INH-04** | `ScrapeTargetDown` với `job="cadvisor"` | `ContainerDown` | `environment`, `node_id` | Khi cAdvisor không scrape được, ưu tiên cảnh báo scrape thay vì các heartbeat container phụ thuộc cAdvisor |

---

## 5. Tệp Cấu Hình Liên Quan

| Tệp | Mục đích |
|-----|----------|
| `docker-compose.yml` | Khởi chạy monitoring stack. Service `alertmanager` dùng `entrypoint` chạy `sed` để thay `${TELEGRAM_BOT_TOKEN}` và `${TELEGRAM_CHAT_ID}` từ `.env` sang `/tmp/alertmanager.yml` |
| `infrastructure/prometheus/blackbox.yml` | Cấu hình module kiểm tra `http_2xx` và `tcp_connect` |
| `infrastructure/prometheus/prometheus.yml` | Định nghĩa 9 scrape jobs và target labels chuẩn hóa |
| `infrastructure/prometheus/rules/host_alerts.yml` | 10 alert rules cho Node Exporter/target health và tài nguyên host, cùng freshness recording rules |
| `infrastructure/prometheus/rules/container_alerts.yml` | 3 quy tắc cảnh báo cho Docker Container |
| `infrastructure/prometheus/rules/blackbox_alerts.yml` | 2 quy tắc cảnh báo cho HTTP/TCP Endpoints |
| `infrastructure/alertmanager/alertmanager.yml.example` | Template cấu hình Alertmanager (sử dụng biến môi trường, không hardcode token) |
| `infrastructure/grafana/dashboards/infrawatch-overview.json` | Dashboard provisioned, lọc theo environment/site/cluster/node/service |

---

## 6. Lệnh Kiểm Tra & Vận Hành

```bash
# 1. Kiểm tra cú pháp cấu hình Prometheus và toàn bộ Alert Rules
docker exec infrawatch-prometheus promtool check config /etc/prometheus/prometheus.yml
docker exec infrawatch-prometheus promtool check rules /etc/prometheus/rules/*.yml

# 2. Chạy unit tests, bao gồm target down và freshness (từ repository root)
promtool test rules infrastructure/prometheus/tests/alert_rules.test.yml

# 3. Reload nóng Prometheus sau khi sửa prometheus.yml hoặc rules/*.yml
docker exec infrawatch-prometheus kill -HUP 1

# 4. Khởi tạo lại Alertmanager khi thay đổi .env hoặc alertmanager.yml.example
docker compose up -d --force-recreate alertmanager
docker exec infrawatch-alertmanager amtool check-config /tmp/alertmanager.yml

# 5. Kiểm tra danh sách targets, labels và rule groups đang hoạt động qua API
curl -s http://localhost:9090/api/v1/targets | jq '.data.activeTargets[].labels.job'
curl -s http://localhost:9090/api/v1/rules | jq '.data.groups[].name'