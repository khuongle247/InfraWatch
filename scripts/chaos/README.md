# Chaos Engineering & Fault Injection Framework — InfraWatch

Thư mục này chứa các kịch bản mô phỏng sự cố thực nghiệm (Chaos Tests) nhằm kiểm chứng khả năng phát hiện bất thường, kích hoạt cảnh báo và phục hồi (`RESOLVED`) của hệ thống giám sát **InfraWatch**.

---

## ⚠️ NGUYÊN TẮC AN TOÀN BẮT BUỘC (SAFETY PROTOCOLS)

1. **CHỈ CHẠY TRÊN VM LAB CÔ LẬP (`infrawatch-server`):** Tuyệt đối không chạy trên máy cục bộ có dữ liệu quan trọng hoặc môi trường sản xuất; luôn đảm bảo M02 đã chụp **VMware Snapshot** trước khi chạy Chaos Test.
2. **AN TOÀN SCRIPT:** Các script Bash dùng `set -euo pipefail` và cleanup trap. Script PowerShell dùng `try/finally`, có whitelist cố định và hỏi xác nhận trước khi tác động.
3. **BẪY `/tmp` LÀ `tmpfs` (2.7 GB trên RAM):** Trên VM lab, `/tmp` nằm trên RAM. Script `disk-usage.sh` **bắt buộc** ghi tệp tạm vào `/var/tmp/infrawatch_chaos_disk_fill.tmp` (thuộc phân vùng gốc `/` 74 GB), tính dung lượng từ `Used + Avail` của `df -BM /var/tmp` và **luôn chừa tối thiểu `1500 MB` trống**.
4. **WHITELIST CONTAINER:** `service-down.sh` chỉ dừng các container monitoring trong whitelist. `simulate-cloud-dc-fault.ps1` chỉ tác động một trong bốn container mô phỏng; nó không dừng Prometheus hoặc Alertmanager trong lúc fault đang diễn ra (chúng chỉ được recreate trước để nạp cấu hình alert).
5. **GHI LOG CHUẨN KPI (`UTC`):** Mọi kịch bản tự động ghi 2 mốc thời gian chuẩn UTC ra tệp `/var/tmp/chaos_*.log` theo định dạng:
   - `[KPI_TIMESTAMP] T0=YYYY-MM-DDTHH:MM:SSZ ...`
   - `[KPI_TIMESTAMP] T_stop=YYYY-MM-DDTHH:MM:SSZ ...`

---

## Danh mục kịch bản Chaos & Cách sử dụng

| Script | Mục tiêu & Chế độ hỗ trợ | Tham số mặc định & Log KPI | Chỉ số Prometheus chịu ảnh hưởng |
| :--- | :--- | :--- | :--- |
| `high-cpu.sh` | Mô phỏng tải CPU cao bằng `stress-ng` (fallback bash loop). Hỗ trợ cả `TC-CHAOS-01` (bền vững `Config-Aware`) và `TC-CHAOS-04` (Short Spike `20s`). | Mặc định: `240s`, `$(nproc)` (`4` cores trên VM lab).<br>Log: `/var/tmp/chaos_high_cpu.log` | `node_cpu_seconds_total`, `node_load1` |
| `disk-usage.sh` | Tạo tệp tạm tại `/var/tmp/infrawatch_chaos_disk_fill.tmp` để đẩy mức dùng phân vùng `/` vượt ngưỡng cảnh báo (>85%) mà vẫn chừa `>= 1500 MB` trống. | Mặc định: `auto` (~87% từ `Used + Avail`), giữ `120s`.<br>Log: `/var/tmp/chaos_disk_usage.log` | `node_filesystem_free_bytes`, `node_filesystem_size_bytes` |
| `service-down.sh` | Dừng container thuộc whitelist (`infrawatch-backend`, `infrawatch-grafana`, `infrawatch-node-exporter`) rồi tự động `docker start` lại. | Mặc định: `infrawatch-backend`, `75s`.<br>Log: `/var/tmp/chaos_service_down.log` | `up`, `container_last_seen`, `probe_success` |
| `simulate-cloud-dc-fault.ps1` | Chọn Cloud/DC, node 01/02, rồi chọn lỗi logic, CPU, disk hoặc dừng container; tự phục hồi. Prometheus và Alertmanager được recreate trước để nạp rule/Telegram route mới. | Mặc định: `90s`, cho phép `90–300s`; xác nhận tương tác bắt buộc. | Theo mode: zone/rack availability, cAdvisor CPU, bounded disk file, hoặc Blackbox endpoint down |

### Ví dụ lệnh kiểm thử trên `infrawatch-server`

```bash
# 1. Kiểm tra cú pháp (chạy an toàn ở bất kỳ đâu, không tiêm lỗi)
bash -n scripts/chaos/*.sh

# 2. TC-CHAOS-01: High CPU bền vững (mặc định 240s, toàn bộ CPU cores)
./scripts/chaos/high-cpu.sh

# 3. TC-CHAOS-04: Short CPU Spike (Negative/Boundary Test 20s < for)
./scripts/chaos/high-cpu.sh 20

# 4. TC-CHAOS-02: Disk Pressure an toàn tại /var/tmp (auto tính từ Used+Avail, chừa >= 1500 MB)
./scripts/chaos/disk-usage.sh auto 120

# 5. TC-CHAOS-03: Service Down trong whitelist (mặc định infrawatch-backend, 75s)
./scripts/chaos/service-down.sh infrawatch-backend 75
```

### Cloud/DC trên Windows PowerShell

Chạy tại thư mục repository:

```powershell
.\scripts\chaos\simulate-cloud-dc-fault.ps1
```

Chọn `cloud` hoặc `dc`, node `01` hoặc `02`, rồi chọn:

- `container-down`: dừng Docker container thật trong 90 giây; Blackbox sẽ thấy `/health` không phản hồi và gửi `CloudSimulationServiceDown` hoặc `DCSimulationServiceDown`.
- `logical`: chọn zone/rack của node đó và đánh dấu entity unavailable; endpoint `/health` vẫn hoạt động, gửi `CloudZoneUnavailable` hoặc `DCRackUnavailable`.
- `cpu`: chạy tải CPU có giới hạn bên trong container; cAdvisor đo mức dùng và gửi cảnh báo CPU theo Cloud/DC.
- `disk`: ghi file thử nghiệm tối đa 64 MiB trong container; metric riêng theo dõi kích thước file và xóa khi kết thúc.

Script tự khôi phục service sau khoảng thời gian chọn. Telegram cần có bot token/chat ID hợp lệ trong `.env`; không chia sẻ file này. Kiểm tra `.env` đã cấu hình đúng trước khi chạy.

> Đây là sự cố thật ở cấp container/service trong lab VMware chung, không phải outage của nhà cung cấp Cloud, rack vật lý, nguồn điện hoặc thiết bị DC. Muốn mô phỏng các lỗi vật lý/đa node cần thêm hạ tầng/target tương ứng và failure domain riêng.

CPU/RAM/network/uptime của container lấy từ cAdvisor; CPU/RAM/disk/network/uptime của host lấy từ Node Exporter; endpoint lấy từ Blackbox. Container disk test là file scratch có giới hạn, không được xem như ổ đĩa vật lý/host bị đầy.

Mỗi lượt chạy được ghi vào `$env:TEMP\infrawatch-cloud-dc-chaos.csv`, gồm thời điểm fault bắt đầu (`T0`), lúc Prometheus thấy alert `firing`, detection latency, thời điểm dừng và kết quả. CSV không chứng minh Telegram đã giao tin; cần đối chiếu chat Telegram riêng.
