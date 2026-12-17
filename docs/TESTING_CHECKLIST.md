# Hướng dẫn Kiểm Tra & Validate — Prometheus Alert Flow

**Dự án:** InfraWatch (N4.7)  
**Nhánh:** `infra/metric-label-convention`
**Yêu cầu:** Docker Desktop đang chạy, Telegram Bot Token + Chat ID đã được cấu hình

---

## 1. Trước khi kiểm tra

### 1.1. Cấu hình Telegram Bot Token
1. Tạo Bot qua `@BotFather` trên Telegram, nhận `BOT_TOKEN`.
2. Lấy `CHAT_ID` (gửi tin nhắn cho bot, rồi truy cập `https://api.telegram.org/bot<BOT_TOKEN>/getUpdates`).
3. Điền `TELEGRAM_BOT_TOKEN` và `TELEGRAM_CHAT_ID` vào file `.env` tại repository root.
   > ⚠️ Không commit `.env`; Compose nạp các giá trị này khi khởi động Alertmanager. Không tạo bản cấu hình Alertmanager riêng.

### 1.2. Khởi động hệ thống
```bash
docker compose up -d --build
```

---

## 2. Kiểm tra Scrape Targets

Truy cập `http://localhost:9090/targets`, xác nhận các job local bắt buộc có trạng thái `UP`. Cloud/DC đang để `targets: []` nên chưa được tính là target hoạt động.

| Job | Mục tiêu |
|-----|----------|
| prometheus | `localhost:9090` |
| node-exporter-local | `node-exporter:9100` |
| alertmanager | `alertmanager:9093` |
| blackbox-exporter | `blackbox-exporter:9115` |
| cadvisor | `cadvisor:8080` |
| blackbox-http | backend `/health`, frontend `/`, Prometheus `/-/healthy`, Grafana `/api/health` |
| blackbox-tcp | node-exporter:9100, cadvisor:8080, alertmanager:9093, blackbox-exporter:9115 |

**Lệnh kiểm tra nhanh:**
```bash
curl -s http://localhost:9090/api/v1/targets | jq '.data.activeTargets[].labels.job'
```

---

## 3. Kiểm tra Alert Rules đã load

Truy cập `http://localhost:9090/alerts`, xác nhận các rule sau đang được evaluasi:

**Host alerts:**
- `NodeDown`
- `ScrapeTargetDown` (non-Node-Exporter scrape jobs)
- `HostMetricsStale` (CPU, RAM, filesystem; 30s freshness window)
- `HostHighCpuUsageWarning`, `HostHighCpuUsageCritical`
- `HostHighMemoryUsageWarning`, `HostHighMemoryUsageCritical`
- `HostDiskSpaceFillingWarning`, `HostDiskSpaceFillingCritical`
- `HostHighNetworkUsage`

**Container alerts:**
- `ContainerHighCpuUsage`
- `ContainerHighMemoryUsage`
- `ContainerDown`

**Blackbox alerts:**
- `ServiceEndpointDown`
- `BlackboxHighLatency`

**Lệnh kiểm tra nhanh:**
```bash
curl -s http://localhost:9090/api/v1/rules | jq '.data.groups[].name'
```

Kiểm tra labels trên target và probe:
```bash
curl -s http://localhost:9090/api/v1/targets | jq '.data.activeTargets[] | {job: .labels.job, instance: .labels.instance, environment: .labels.environment, site: .labels.site, cluster: .labels.cluster, node_id: .labels.node_id, service_name: .labels.service_name, health: .health}'
curl -sG --data-urlencode 'query=probe_success{job=~"blackbox-http|blackbox-tcp"}' http://localhost:9090/api/v1/query | jq '.data.result[] | {service: .metric.service_name, target: .metric.instance, success: .value[1]}'
```

Chạy unit tests cho alert rules từ repository root (cần `promtool`):
```bash
promtool test rules infrastructure/prometheus/tests/alert_rules.test.yml
```

Fixtures xác nhận scrape target DOWN phát cảnh báo sau 30s, target khỏe không phát cảnh báo, metrics CPU mới không stale và CPU không cập nhật trong 30s phát `HostMetricsStale` với đúng `environment`/`node_id`. Metrics stale chỉ được đánh giá khi scrape target đang UP.

---

## 4. Kiểm tra Alert Flow (End-to-End)

### 4.1. Gửi alert test thủ công tới Alertmanager
```bash
curl -X POST http://localhost:9093/api/v2/alerts -d '[{
  "status": "firing",
  "labels": {
    "alertname": "TestAlert",
    "severity": "warning",
    "alert_class": "availability",
    "environment": "local",
    "site": "lab-site-01",
    "cluster": "infrawatch-lab",
    "node_id": "monitoring-vm-01",
    "instance": "test-instance"
  },
  "annotations": {
    "summary": "This is a test alert",
    "description": "Verifying Telegram notification flow"
  }
}]'
```

Kiểm tra nhóm Telegram đã nhận được tin nhắn định dạng HTML.

### 4.2. Chạy Chaos Testing

| Kịch bản | Script | Alert mong đợi |
|----------|--------|----------------|
| Tải CPU cao | `bash scripts/chaos/high-cpu.sh 60 2` | `HostHighCpuUsageWarning`/`HostHighCpuUsageCritical` (firing → resolved) |
| Ổ cứng đầy | `bash scripts/chaos/disk-usage.sh 1024` | `HostDiskSpaceFilling` (firing → resolved) |
| Dừng container | `bash scripts/chaos/service-down.sh infrawatch-backend 90` | `ContainerDown` (firing → resolved); probe alert cùng service bị ức chế theo INH-03 |

**Tiêu chí thành công:**
- Nhận được tin nhắn **FIRING** trong ngưỡng MTTD đã xác định cho alert đang kiểm thử; ghi nhận riêng mọi trường hợp vượt mục tiêu.
- Nhận được tin nhắn **RESOLVED** sau khi sự cố khắc phục.
- Với kịch bản dừng container, thời gian chạy phải vượt quá ngưỡng heartbeat `25s` + `for: 30s` và độ trễ scrape/evaluation; ghi lại MTTD thực đo thay vì suy ra từ `activeAt`.

`scripts/health-check.sh` cũng kiểm tra targets, rule count và kết quả probe; cần cài `jq` để chạy các kiểm tra API này.

---

## 5. Áp dụng thay đổi cấu hình

```bash
# Reload Prometheus sau khi thay đổi alert rules
curl -X POST http://localhost:9090/-/reload

# Template hoặc .env thay đổi cần render lại và restart Alertmanager
docker compose up -d --force-recreate alertmanager
```

### 5.1. Kiểm tra inhibition trong Alertmanager

Thực hiện trong lab và dùng Telegram chat thử nghiệm. Tạo alert test có nhãn đầy đủ, sau đó xem `status.state`/`inhibitedBy` tại `/api/v2/alerts?active=true&inhibited=true`:

- **INH-01:** `NodeDown` và alert host/service cùng `environment` + `node_id` phải ức chế target; alert của node khác không bị ảnh hưởng.
- **INH-02:** critical resource và warning có cùng `environment`, `node_id`, `alert_group` phải ức chế warning; khác `alert_group` hoặc node thì không.
- **INH-03:** `ContainerDown` phải ức chế `ServiceEndpointDown`/`BlackboxHighLatency` cùng `environment`, `cluster`, `service_name`; đổi service hoặc cluster thì target không bị ức chế.
- **INH-04:** `ScrapeTargetDown` của job `cadvisor` phải ức chế `ContainerDown` trên cùng `environment`/`node_id`; các scrape target khác không bị ảnh hưởng.
- **INH-05:** `CloudZoneUnavailable` phải ức chế `CloudInstanceUnavailable` cùng `environment`, `region`, `zone`; instance ở zone khác không bị ảnh hưởng.
- **INH-06:** `DCRackUnavailable` phải ức chế `DCNodeUnavailable` cùng `environment`, `dc`, `rack`; node ở rack khác không bị ảnh hưởng.

Prometheus `promtool test rules` không kiểm tra Alertmanager inhibition; lưu trạng thái API/ảnh chụp và Telegram notification làm evidence riêng.

---

## 6. Lưu bằng chứng kiểm tra

Lưu ảnh chụp màn hình hoặc log vào các thư mục sau:
- `evidence/chaos-results/` — Log kết quả chaos testing
- `evidence/test-results/` — Kết quả kiểm tra targets và alerts
- `evidence/screenshots/` — Ảnh chụp Prometheus UI, Alertmanager UI, tin nhắn Telegram

---

## 7. Lệnh dọn dẹp

```bash
# Dừng hệ thống giữ nguyên dữ liệu
docker compose down

# Dừng hệ thống và xóa toàn bộ dữ liệu volumes (CẢNH BÁO: mất metrics lịch sử)
docker compose down -v
```

---

*Tài liệu này đi kèm với nhánh `infra/metric-label-convention`.*