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
| `simulation-exporter` | `cloud-instance-01:8001`, `cloud-instance-02:8001`, `dc-node-01:8001`, `dc-node-02:8001` | 8001 | Cloud: `entity_type=cloud_instance`, `region/zone`; DC: `entity_type=dc_node`, `dc/rack`; tất cả `simulation=true` | Workload replay/baseline và trạng thái entity logic |
| `cadvisor` | `cadvisor:8080` | 8080 | Nhãn của `monitoring-vm-01` | Metrics container trên VM monitoring |
| `alertmanager` | `alertmanager:9093` | 9093 | Nhãn của `monitoring-vm-01` | Self-monitoring Alertmanager |
| `blackbox-exporter` | `blackbox-exporter:9115` | 9115 | Nhãn của `monitoring-vm-01` | Self-monitoring Blackbox Exporter |
| `blackbox-http` | Backend `/health`, frontend `/`, Prometheus `/-/healthy`, Grafana `/api/health` | 9115 | Nhãn node sở hữu và `service_name` tường minh | Probe HTTP qua cổng nội bộ Docker |
| `blackbox-tcp` | Node Exporter, cAdvisor, Alertmanager, Blackbox Exporter | 9115 | Nhãn node sở hữu và `service_name` tường minh | Probe kết nối TCP |

`environment`, `site` và `cluster` lần lượt dùng `local|cloud|dc`, `lab-site-01`, `infrawatch-lab`. Hai target Node Exporter Cloud/DC vẫn là placeholder; simulation exporter là bốn container logic trên Compose.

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
| Host metric freshness | `infrawatch:host_metric_freshness` | Per Node Exporter and metric group, `1` means CPU idle, memory, root filesystem, or network receive metrics were present within `30s`; `0` means stale |

### 2.2. Metrics Container (cAdvisor)

| KPI | Metric | PromQL |
|-----|--------|--------|
| CPU Cores | `container_cpu_usage_seconds_total` | `sum by (name, instance, environment, site, cluster, node_id) (rate(container_cpu_usage_seconds_total{name=~"/?infrawatch-.*"}[3m]))` |
| Memory Working Set (MiB) | `container_memory_working_set_bytes` | `container_memory_working_set_bytes{name!=""} / 1024 / 1024` |
| Network RX Bytes/s | `container_network_receive_bytes_total` | `sum by (name) (rate(container_network_receive_bytes_total{name!=""}[5m]))` |
| Network TX Bytes/s | `container_network_transmit_bytes_total` | `sum by (name) (rate(container_network_transmit_bytes_total{name!=""}[5m]))` |
| Container Heartbeat Staleness | `container_last_seen` | `time() - max by (service_name, environment, site, cluster, node_id) (last_over_time(container_last_seen{name=~"/?infrawatch-.*",service_name=~"infrawatch-.*"}[10m]))` |
| Container Uptime | `container_start_time_seconds` | `time() - container_start_time_seconds{name=~"/?infrawatch-(cloud-instance|dc-node)-0[12]"}` |

### 2.3. Metrics Blackbox Exporter

| KPI | Metric | PromQL |
|-----|--------|--------|
| Probe Success | `probe_success` | `probe_success{job=~"blackbox-http\|blackbox-tcp"}` |
| Probe Duration | `probe_duration_seconds` | `probe_duration_seconds{job="blackbox-http"}` |

### 2.4. Metrics Cloud/DC Simulation

| Tín hiệu | Metric | Ý nghĩa |
|---|---|---|
| Workload CPU Google Cluster | `infrawatch_simulation_workload_cpu_usage` | CPU workload tổng hợp cấp cell theo source units; không phải CPU đo trên instance/node cụ thể |
| Workload RAM Google Cluster | `infrawatch_simulation_workload_memory_usage` | RAM workload tổng hợp cấp cell theo source units; không phải bytes hay RAM đo trên instance/node cụ thể |
| Workload log/HTTP/NAB | `infrawatch_simulation_*` | Counters/gauges theo bucket của dataset lịch sử; không phải log, HTTP traffic hoặc throughput live |
| Trạng thái entity | `infrawatch_simulation_entity_available` | `1` healthy hoặc `0` unavailable theo kịch bản mô phỏng; có thêm labels `scenario`, `fault_domain` cùng topology |
| Scenario hiện tại | `infrawatch_simulation_scenario_info` | Metric one-hot với `healthy`, `instance-unavailable`, `node-unavailable`, `zone-unavailable` hoặc `rack-unavailable` |
| Disk test file | `infrawatch_simulation_disk_pressure_bytes` | Bytes của file thử nghiệm có giới hạn trong container; không phải tổng disk của container/host |
| Scrape health | `up{job="simulation-exporter"}` | Cho biết Prometheus scrape được exporter hay không; độc lập với trạng thái entity |
| HTTP probe | `probe_success{job="blackbox-http"}` | Cho biết endpoint `/health` phản hồi; entity-unavailable không làm endpoint này fail |

`provider=vmware-lab`, `region/zone`, `dc/rack` là metadata topology logic cho
demo. Cả bốn container chạy trên cùng host; metrics cAdvisor là container
resource trên host Compose, không phải tài nguyên của Cloud thật hoặc phần cứng DC.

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
| `CloudInstanceUnavailable` | `infrawatch_simulation_entity_available{environment="cloud",entity_type="cloud_instance",simulation="true"} == 0` | `= 0` | `30s` | `critical` | `availability` | Simulation-only; includes `region/zone` |
| `DCNodeUnavailable` | `infrawatch_simulation_entity_available{environment="dc",entity_type="dc_node",simulation="true"} == 0` | `= 0` | `30s` | `critical` | `availability` | Simulation-only; includes `dc/rack` |
| `CloudZoneUnavailable` | `infrawatch_simulation_entity_available{environment="cloud",scenario="zone-unavailable",fault_domain="zone"} == 0` | `= 0` | `30s` | `critical` | `availability` | Simulated zone failure; exporter remains healthy |
| `DCRackUnavailable` | `infrawatch_simulation_entity_available{environment="dc",scenario="rack-unavailable",fault_domain="rack"} == 0` | `= 0` | `30s` | `critical` | `availability` | Simulated rack failure; exporter remains healthy |
| `CloudSimulationServiceDown` | `probe_success{job="blackbox-http",environment="cloud",simulation="true"} == 0` | `= 0` | `30s` | `critical` | `availability` | Container/endpoint stopped; simulation labels route to Telegram |
| `DCSimulationServiceDown` | `probe_success{job="blackbox-http",environment="dc",simulation="true"} == 0` | `= 0` | `30s` | `critical` | `availability` | Container/endpoint stopped; simulation labels route to Telegram |
| `CloudSimulationContainerHighCpu` | Sum of cAdvisor CPU rate for Cloud simulation container `> 0.4` | `> 0.4 core` | `30s` | `warning` | `resource` | 80% of 0.5-core container quota |
| `DCSimulationContainerHighCpu` | Sum of cAdvisor CPU rate for DC simulation container `> 0.4` | `> 0.4 core` | `30s` | `warning` | `resource` | 80% of 0.5-core container quota |
| `CloudSimulationContainerHighMemory` | Cloud simulation working set `> 192 MiB` | `> 192 MiB` | `30s` | `warning` | `resource` | 75% of 256 MiB container limit |
| `DCSimulationContainerHighMemory` | DC simulation working set `> 192 MiB` | `> 192 MiB` | `30s` | `warning` | `resource` | 75% of 256 MiB container limit |
| `CloudSimulationDiskPressure` | `infrawatch_simulation_disk_pressure_bytes{environment="cloud"} > 33554432` | `> 32 MiB` | `30s` | `warning` | `resource` | Bounded scratch-file test only |
| `DCSimulationDiskPressure` | `infrawatch_simulation_disk_pressure_bytes{environment="dc"} > 33554432` | `> 32 MiB` | `30s` | `warning` | `resource` | Bounded scratch-file test only |
| `SimulationWorkloadCpuHigh` | Workload CPU > domain maximum normal reference | Cloud `> 3967.06189156`; DC `> 4585.47689152` source units | `30s` | `warning` | `workload` | All 287 Google samples are reference |
| `SimulationWorkloadMemoryHigh` | Workload memory > domain maximum normal reference | Cloud `> 2812.87496662`; DC `> 3462.8265295` source units | `30s` | `warning` | `workload` | All 287 Google samples are reference; source units, not bytes |
| `SimulationWorkloadLogErrorsHigh` | Log error count > normal maximum | Cloud `> 0`; DC `> 39` per bucket | `30s` | `warning` | `workload` | DC normal reference excludes BGL anomaly-labeled buckets |
| `CloudWorkloadDiskWriteHigh` | NAB disk-write peak > Cloud reference maximum | `> 547457000` | `30s` | `warning` | `workload` | Not disk-capacity pressure |
| `CloudWorkloadNetworkInHigh` | NAB network-in peak > Cloud reference maximum | `> 245126000` | `30s` | `warning` | `workload` | Not live host throughput |
| `CloudWorkloadHttpErrorsHigh` | 4xx count `> 1` or 5xx count `> 0`, and request count `> 0` | Per replay bucket | `30s` | `warning` | `workload` | Cloud OpenStack LogHub |
| `CloudWorkloadHttpLatencyHigh` | Historical HTTP latency > Cloud reference maximum | `> 0.5021981s` | `30s` | `warning` | `workload` | Not Blackbox probe latency |
| `DCWorkloadFatalEventsHigh` | BGL fatal count > normal maximum | `> 15` per bucket | `30s` | `warning` | `workload` | Normal reference excludes anomaly-labeled buckets |
| `DCWorkloadAnomaliesHigh` | BGL anomaly label count | `> 0` | `30s` | `warning` | `workload` | Known positive labels, not normal reference |

### 3.2. Container Alerts (`infrastructure/prometheus/rules/container_alerts.yml`)

| Alert | Expression | Ngưỡng | For | Severity | Ghi chú |
|-------|------------|--------|-----|----------|---------|
| `ContainerHighCpuUsage` | CPU usage grouped by name and canonical node labels > 1 | `> 1 core` | `60s` | `warning` | `resource`, `cpu` |
| `ContainerHighMemoryUsage` | Working set for `infrawatch-*` > 512 MiB | `> 512 MiB` | `60s` | `warning` | `resource`, `memory` |
| `ContainerDown` | Persistent expected inventory from blackbox targets labeled `container_expected="true"` minus services with a fresh `container_last_seen`; evaluate only while cAdvisor is scrapeable | `> 25s` | `30s` | `critical` | `availability`; stable service labels avoid old container IDs and keep down alerts beyond 10m |

### 3.3. Blackbox Alerts (`infrastructure/prometheus/rules/blackbox_alerts.yml`)

| Alert | Expression | Ngưỡng | For | Severity | Ghi chú |
|-------|------------|--------|-----|----------|---------|
| `ServiceEndpointDown` | `probe_success == 0` | `= 0` | `30s` | `critical` | `availability`; duplicate service/container outage notifications are inhibited by Alertmanager |
| `BlackboxHighLatency` | `probe_duration_seconds{job="blackbox-http"} > 2 and probe_success == 1` | `> 2s` | `60s` | `warning` | `performance`; only reports latency for successful probes |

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
| **INH-05** | `CloudZoneUnavailable` | `CloudInstanceUnavailable` | `environment`, `region`, `zone` | Trong mô phỏng Cloud, ẩn cảnh báo instance unavailable thuộc zone đã unavailable |
| **INH-06** | `DCRackUnavailable` | `DCNodeUnavailable` | `environment`, `dc`, `rack` | Trong mô phỏng DC, ẩn cảnh báo node unavailable thuộc rack đã unavailable |

---

## 5. Tệp Cấu Hình Liên Quan

| Tệp | Mục đích |
|-----|----------|
| `docker-compose.yml` | Khởi chạy monitoring stack. Service `alertmanager` dùng `entrypoint` chạy `sed` để thay `${TELEGRAM_BOT_TOKEN}` và `${TELEGRAM_CHAT_ID}` từ `.env` sang `/tmp/alertmanager.yml` |
| `infrastructure/prometheus/blackbox.yml` | Cấu hình module kiểm tra `http_2xx` và `tcp_connect` |
| `infrastructure/prometheus/prometheus.yml` | Định nghĩa 9 scrape jobs và target labels chuẩn hóa |
| `infrastructure/prometheus/rules/host_alerts.yml` | 10 alert rules cho Node Exporter/target health và tài nguyên host, cùng freshness recording rules |
| `infrastructure/prometheus/rules/simulation_alerts.yml` | Cloud/DC availability, container-resource, and workload alerts, isolated by `simulation=true` |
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