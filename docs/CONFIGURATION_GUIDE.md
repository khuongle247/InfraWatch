# Hướng dẫn Cấu hình Hệ thống (Configuration Guide) — InfraWatch (N4.7)

Tài liệu này hướng dẫn chi tiết cách tùy biến và tinh chỉnh các tệp cấu hình cốt lõi của **InfraWatch**.

---

## 1. Cấu hình Prometheus (`infrastructure/prometheus/prometheus.yml`)

### 1.1. Tinh chỉnh chu kỳ thu thập (Scrape Intervals)
Mặc định hệ thống thiết lập chu kỳ 15 giây:
```yaml
global:
  scrape_interval: 15s      # Khoảng thời gian cào dữ liệu từ exporters
  evaluation_interval: 15s  # Khoảng thời gian đánh giá quy tắc cảnh báo
  scrape_timeout: 10s       # Thời gian chờ tối đa cho mỗi lần scrape
```
- Nếu muốn giảm tải CPU của Prometheus trong phòng lab nhỏ: tăng lên `30s`.
- Nếu muốn độ chi tiết cao hơn trong diễn tập sự cố: giảm xuống `10s`.
- Hiện các scrape jobs đang hoạt động cùng kế thừa chính sách `15s` / `10s`; các target chung một job dùng chung interval và timeout. Chỉ đặt override ở cấp job hoặc tách job khi đã duyệt chính sách khác.

### 1.2. Target health và freshness

- `NodeDown` theo dõi các Node Exporter. `ScrapeTargetDown` theo dõi các scrape jobs khác; `up` phản ánh khả năng Prometheus scrape target, không phải kết quả probe của dịch vụ.
- `HostMetricsStale` kiểm tra CPU idle, RAM, mount `/` và network receive metrics được Node Exporter xuất ra khi target đang scrape được. Recording rule `infrawatch:host_metric_freshness` trả `1` khi metric group có dữ liệu trong 30 giây, `0` khi stale.
- `ContainerDown` lấy inventory từ blackbox targets có label `container_expected: 'true'`; giữ `service_name`, `environment`, `site`, `cluster` và `node_id` ổn định trên target đó. `up` của blackbox scrape target vẫn làm inventory tồn tại khi endpoint probe thất bại; rule chỉ kết luận container down khi `up{job="cadvisor"} == 1`. Thêm label này cho mọi Compose container cần theo dõi; xóa target khỏi cấu hình đồng nghĩa container không còn thuộc inventory. Mỗi service hiện giả định một container trên mỗi node; replicas cần inventory/identity riêng.
- Cloud/DC vẫn là placeholder cho đến khi endpoint và kết nối được xác nhận; không điền địa chỉ giả.
- Nếu một target bị xóa khỏi cấu hình thì series `up` cũng biến mất; vì vậy việc bỏ target khỏi inventory cần được kiểm tra qua review cấu hình. `NodeDown`/`ScrapeTargetDown` vẫn chỉ theo dõi các target đang khai báo.

### 1.3. Thêm VM Cloud/DC lab vào danh sách giám sát
1. Cài đặt Node Exporter trên VM đích và xác nhận monitoring VM có thể kết nối tới `:9100`.
2. Thêm địa chỉ đã được xác nhận vào job tương ứng trong `infrastructure/prometheus/prometheus.yml`, giữ đúng target labels:
```yaml
  - job_name: 'node-exporter-cloud'
    static_configs:
      - targets: ['<CLOUD_VM_ADDRESS>:9100']
        labels:
          environment: 'cloud'
          site: 'lab-site-01'
          cluster: 'infrawatch-lab'
          node_id: 'cloud-vm-01'
          provider: 'vmware-lab'
```
Với VM DC dùng job `node-exporter-dc`, `environment: 'dc'`, `node_id: 'dc-vm-01'` và `rack: 'rack-sim-01'` nếu rack mô phỏng được sử dụng. Không gán AWS region/provider cho VM mô phỏng.
3. Nạp lại cấu hình Prometheus mà không cần dừng container:
```bash
curl -X POST http://localhost:9090/-/reload
```

Probe targets dùng service mapping tường minh trong cùng file; gán `service_name` ổn định và `node_id` của node sở hữu service. Với Compose, dùng cổng container (frontend `:80`, Grafana `:3000`), không dùng host-published port.

---

## 2. Cấu hình Alertmanager & Telegram (`.env` và `infrastructure/alertmanager/alertmanager.yml.example`)

### 2.1. Lấy thông tin Telegram Bot Token và Chat ID
1. **Tạo Bot:** Mở ứng dụng Telegram, tìm bot `@BotFather`, gửi lệnh `/newbot` và làm theo hướng dẫn để nhận API Token.
2. **Lấy Chat ID:** 
   - Thêm bot vừa tạo vào nhóm Telegram của bạn.
   - Gửi một tin nhắn bất kỳ vào nhóm (ví dụ: `Hello Bot`).
   - Mở trình duyệt truy cập: `https://api.telegram.org/bot<YOUR_BOT_TOKEN>/getUpdates`
   - Tìm giá trị `"chat":{"id": -100xxxxxxxxxx}`.

### 2.2. Tùy biến định dạng tin nhắn Telegram
Compose đọc `alertmanager.yml.example`, thay token/chat ID từ `.env` vào file tạm trong container rồi chạy Alertmanager. Sửa template `message` trong file `.example` nếu cần; không lưu secret trực tiếp vào file cấu hình:
```yaml
receivers:
  - name: 'telegram-notifications'
    telegram_configs:
      - bot_token: '${TELEGRAM_BOT_TOKEN}'
        chat_id: ${TELEGRAM_CHAT_ID}
        parse_mode: 'HTML'
        send_resolved: true
        message: >-
          {{ if eq .Status "firing" }}🔥 <b>[SỰ CỐ HẠ TẦNG PHÁT HIỆN]</b>{{ else }}✅ <b>[SỰ CỐ ĐÃ ĐƯỢC GIẢI QUYẾT]</b>{{ end }}
          <b>Tên cảnh báo:</b> {{ .CommonLabels.alertname }}
          <b>Mức độ:</b> {{ .CommonLabels.severity }}
          <b>Site:</b> {{ .CommonLabels.site }}
          {{ if .CommonLabels.cluster }}<b>Cluster:</b> {{ .CommonLabels.cluster }}{{ end }}
          <b>Chi tiết:</b> {{ .CommonAnnotations.description }}
```

---

## 3. Cấu hình Grafana Provisioning

### 3.1. Datasource (`infrastructure/grafana/provisioning/datasources/prometheus-datasource.yml`)
Grafana tự động kết nối với Prometheus qua mạng nội bộ Docker:
```yaml
url: http://prometheus:9090
```
Không nên đổi URL này thành `localhost:9090` vì container Grafana cần giao tiếp qua tên service trong mạng Docker.
Giữ `uid` của datasource đồng nhất với UID được tham chiếu trong các panel của dashboard; nếu lệch UID, panel có thể báo `No data` dù Prometheus vẫn có metrics.

### 3.2. Dashboard Provider (`infrastructure/grafana/provisioning/dashboards/dashboards.yml`)
Mọi tệp JSON dashboard trong `infrastructure/grafana/dashboards/` được tự động import vào thư mục `InfraWatch`. Dashboard `InfraWatch Overview` cung cấp bộ lọc `environment`, `site`, `cluster`, `node_id`, `service_name`; các query sử dụng canonical labels của dự án.

