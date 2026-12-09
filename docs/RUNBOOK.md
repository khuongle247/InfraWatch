# Sổ tay Vận hành & Xử lý Sự cố (Runbook) — InfraWatch (N4.7)

Tài liệu này hướng dẫn kỹ sư trực ban (On-call Engineer) quy trình điều tra và xử lý các sự cố vận hành thường gặp trên hệ thống **InfraWatch**.
Cloud/DC trong cấu hình hiện tại là simulation; chỉ chạy kịch bản gây tải hoặc dừng dịch vụ trên lab cô lập sau khi operator xác nhận.

---

## 1. Sự cố 1: Không nhận được cảnh báo trên Telegram

### Dấu hiệu nhận biết:
- Prometheus hiển thị alert ở trạng thái `Firing`, nhưng không có tin nhắn nào được gửi tới nhóm Telegram.

### Các bước điều tra & khắc phục:
1. **Kiểm tra logs của container Alertmanager:**
   ```bash
   docker logs infrawatch-alertmanager --tail 100
   ```
2. **Kiểm tra kết nối mạng từ Alertmanager tới Telegram API:**
   ```bash
   docker exec -it infrawatch-alertmanager wget -qO- https://api.telegram.org > /dev/null && echo "Kết nối thành công" || echo "Mất kết nối Internet"
   ```
3. **Kiểm tra Bot Token và Chat ID trong `.env`:**
   - Đảm bảo Chat ID có dấu âm (`-`) nếu là nhóm/kênh (ví dụ: `-1001234567890`).
   - Kiểm tra xem Bot đã được mời vào nhóm và được cấp quyền gửi tin nhắn chưa.
   - Không tạo file `alertmanager.yml` riêng; Compose thay biến môi trường vào template `.example` khi khởi động.
4. **Nạp lại cấu hình Alertmanager sau khi sửa `.env`:**
   ```bash
   docker compose up -d --force-recreate alertmanager
   ```

---

## 2. Sự cố 2: Target Prometheus bị `DOWN` (State = DOWN)

### Dấu hiệu nhận biết:
- Trên Prometheus UI (`http://localhost:9090/targets`), một trong các job `node-exporter-local`, `node-exporter-cloud`, `node-exporter-dc` hoặc `cadvisor` chuyển sang màu đỏ và hiển thị `DOWN`.

### Các bước điều tra & khắc phục:
1. **Kiểm tra container exporter có đang chạy không:**
   ```bash
   docker ps -a | grep -E "node-exporter|cadvisor"
   ```
2. **Nếu container bị thoát (Exited), kiểm tra log lý do crash:**
   ```bash
   docker logs infrawatch-node-exporter --tail 50
   docker logs infrawatch-cadvisor --tail 50
   ```
3. **Khởi động lại container bị lỗi:**
   ```bash
   docker compose restart node-exporter
   # hoặc
   docker compose restart cadvisor
   ```

---

## 3. Sự cố 3: Ổ đĩa máy chủ đầy do dữ liệu Prometheus TSDB

### Dấu hiệu nhận biết:
- Máy chủ báo hết dung lượng đĩa cứng (`df -h` báo `/` đạt 100%), container Prometheus tự động tắt.

### Các bước xử lý khẩn cấp:
1. **Xác định nguyên nhân và mức sử dụng trước khi xóa dữ liệu:**
   ```bash
   docker system df
   docker compose exec prometheus df -h /prometheus
   docker compose exec prometheus du -sh /prometheus
   ```
   Không dùng `docker system prune --volumes` hoặc `docker compose down -v` để xử lý sự cố thường ngày; các lệnh này có thể xóa dữ liệu TSDB, Grafana hoặc Alertmanager.
2. **Giảm thời gian lưu trữ dữ liệu (Retention time) của Prometheus:**
   - Mở `docker-compose.yml`, sửa tham số:
     `--storage.tsdb.retention.time=7d` (giảm từ 15 ngày xuống 7 ngày).
   - Xác nhận retention mới phù hợp chính sách lưu trữ và đã có backup nếu cần giữ lịch sử.
3. **Khởi động lại dịch vụ:**
   ```bash
   docker compose up -d prometheus
   ```
4. Chạy `scripts/health-check.sh`, kiểm tra dung lượng và xác nhận target/rule trở lại bình thường.

---

## 4. Node Exporter DOWN hoặc host metrics stale

### Dấu hiệu
- `NodeDown` hoặc `ScrapeTargetDown` đang firing; hoặc `HostMetricsStale` báo `metric_group` là `cpu`, `memory` hay `filesystem`.
- Target có `health != up` tại `http://localhost:9090/targets`.

### Điều tra và khắc phục
```bash
docker compose ps
docker compose logs --tail 100 node-exporter prometheus
curl -fsS http://localhost:9090/api/v1/targets \
  | jq '.data.activeTargets[] | select(.labels.job | test("node-exporter")) | {labels, health, lastError, lastScrape}'
curl -fsSG --data-urlencode 'query=infrawatch:host_metric_freshness' \
  http://localhost:9090/api/v1/query | jq '.data.result'
```
- Kiểm tra Node Exporter đang lắng nghe `:9100`, cấu hình mount `/proc`, `/sys`, `/rootfs` và đường mạng giữa Prometheus với exporter.
- Nếu target `up=1` nhưng freshness bằng `0`, xác minh metric tương ứng tồn tại tại `http://localhost:9100/metrics`; kiểm tra collector, quyền mount và thời điểm `lastScrape`.
- Chỉ restart exporter sau khi xác định nguyên nhân; không thay `0` hoặc thiếu series thành một giá trị giả.
- Sau khắc phục, xác nhận target `UP`, freshness `1`, alert chuyển `resolved`, và không còn lỗi scrape.

## 5. Host CPU, RAM hoặc disk alert

### Điều tra
Xem alert labels/annotations tại `http://localhost:9090/alerts` và đối chiếu `environment`, `node_id`, `instance`, `alert_group`, `mountpoint`.

```promql
100 - (avg by (node_id) (rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100)
(1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)) * 100
(1 - (node_filesystem_free_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"})) * 100
```

- CPU: xác định process/container gây tải, mức tải có kéo dài qua `for` không, và phân biệt warning với critical.
- RAM: kiểm tra tiến trình tiêu thụ bộ nhớ và khả năng reclaim; không restart dịch vụ trước khi đánh giá tác động.
- Disk: kiểm tra `df -h`/`du` để tìm dữ liệu tăng bất thường; ưu tiên retention/rotation đã duyệt, không xóa trực tiếp TSDB block đang mở.
- Sau khi xử lý, xác nhận metric xuống dưới ngưỡng, alert resolved, và theo dõi ít nhất một chu kỳ scrape/evaluation.

## 6. Container hoặc cAdvisor alert

### Dấu hiệu
- `ContainerDown`, `ContainerHighCpuUsage` hoặc `ContainerHighMemoryUsage` đang firing.
- cAdvisor target `DOWN`, hoặc metrics `container_last_seen` / `container_*` không cập nhật.

### Điều tra và khắc phục
```bash
docker compose ps -a
docker compose logs --tail 100 cadvisor
docker compose logs --tail 100 <service>
curl -fsS http://localhost:9090/api/v1/targets \
  | jq '.data.activeTargets[] | select(.labels.job == "cadvisor") | {health, lastError, lastScrape}'
```
- Kiểm tra container cụ thể, health endpoint, exit code và cAdvisor scrape health trước khi restart.
- Với `ContainerDown`, xác minh tên `name` và mapping `service_name`; container không thuộc whitelist vận hành thì không dừng để thử nghiệm.
- Chỉ restart dịch vụ theo playbook/owner đã duyệt; xác nhận container running, cAdvisor target UP, heartbeat cập nhật và alert resolved.

## 7. Blackbox endpoint DOWN hoặc latency cao

### Điều tra
```bash
curl -fsSG --data-urlencode 'query=probe_success{job=~"blackbox-http|blackbox-tcp"}' \
  http://localhost:9090/api/v1/query | jq '.data.result[] | {service: .metric.service_name, target: .metric.instance, result: .value[1]}'
curl -fsSG --data-urlencode 'query=probe_duration_seconds{job="blackbox-http"}' \
  http://localhost:9090/api/v1/query | jq '.data.result[] | {service: .metric.service_name, target: .metric.instance, seconds: .value[1]}'
docker compose logs --tail 100 blackbox-exporter
```
- `up{job="blackbox-http"}`/`up{job="blackbox-tcp"}` cho biết Prometheus scrape probe được; `probe_success` cho biết endpoint đích có phản hồi.
- Kiểm tra DNS, route, firewall, container port (không dùng published host port từ trong Compose network), health path và module trong `blackbox.yml`.
- Kiểm tra `service_name` và node sở hữu của probe; không sửa `instance` thành địa chỉ Blackbox Exporter.
- Sau khắc phục xác nhận probe success bằng `1`, latency dưới ngưỡng và alert resolved.

## 8. Alertmanager, grouping, deduplication và inhibition

- Kiểm tra readiness: `curl -fsS http://localhost:9093/-/ready`.
- Kiểm tra trạng thái alert: `curl -fsS 'http://localhost:9093/api/v2/alerts?active=true' | jq '.[].labels'`.
- Xem logs Alertmanager cục bộ để biết lỗi delivery; rà soát và scrub log trước khi chia sẻ. Không in cấu hình đã render, bot token, chat ID hoặc nội dung `.env`.
- `.env` thay đổi cần recreate Alertmanager: `docker compose up -d --force-recreate alertmanager`. Xác nhận test Telegram chỉ với chat thử nghiệm đã được operator chọn; kiểm tra cả firing và resolved.
- `group_wait`, `group_interval`, `repeat_interval` có thể trì hoãn/gom notification; đợi khoảng thời gian cấu hình trước khi kết luận không gửi.
- INH-01/02/03 là hành vi cấu hình đang có; INH-04 và các inhibition chưa được duyệt phải được xem là Should/đề xuất. Kiểm tra `/api/v2/alerts?active=true&inhibited=true` và so sánh `environment`, `node_id`, `alert_group`, `cluster`, `service_name` để tránh ức chế chéo.
- Không gửi synthetic alert hay cố tình làm gián đoạn service nếu chưa xác nhận test chat, lab và người vận hành.

## 9. Backup, restore và xác nhận recovery

- Backup định kỳ phải theo chính sách lưu trữ đã duyệt và bao gồm các Docker named volumes cần bảo toàn (`prometheus_data`, `grafana_data`, `alertmanager_data`). Xác định volume thực bằng `docker volume ls`/`docker volume inspect`; không giả định tên volume Compose.
- Thực hiện backup khi có quy trình nhất quán dữ liệu, ghi nhận thời điểm, volume nguồn, checksum và vị trí lưu an toàn. Không đưa backup hoặc secrets vào Git.
- Restore chỉ vào volume đích mới/được chỉ định và sau khi xác minh backup; dừng service liên quan, xác minh target volume trước khi ghi. Không ghi đè volume đang chạy hoặc dùng `down -v` làm phương thức restore.
- Recovery hoàn tất khi các service readiness trả thành công, toàn bộ local scrape jobs UP, Blackbox probes có kết quả, alert chuyển resolved và Telegram nhận resolved nếu flow đó được kiểm thử.

