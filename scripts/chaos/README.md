# Chaos Engineering & Fault Injection Framework — InfraWatch

Thư mục này chứa các kịch bản mô phỏng sự cố thực nghiệm (Chaos Tests) nhằm kiểm chứng khả năng phát hiện bất thường, kích hoạt cảnh báo và phục hồi (`RESOLVED`) của hệ thống giám sát **InfraWatch**.

---

## ⚠️ NGUYÊN TẮC AN TOÀN BẮT BUỘC (SAFETY PROTOCOLS)

1. **CHỈ CHẠY TRÊN VM LAB CÔ LẬP (`infrawatch-server`):** Tuyệt đối không chạy trên máy cục bộ có dữ liệu quan trọng hoặc môi trường sản xuất; luôn đảm bảo M02 đã chụp **VMware Snapshot** trước khi chạy Chaos Test.
2. **AN TOÀN SHELL (`set -euo pipefail` & `CLEANED_UP=0`):** Cả 3 script đều bật `set -euo pipefail`, sử dụng `trap cleanup EXIT INT TERM` kèm cờ chống chạy lặp `CLEANED_UP=0` để đảm bảo nhấn `Ctrl + C` hoặc kết thúc đột ngột vẫn thu hồi sạch tài nguyên đúng 1 lần.
3. **BẪY `/tmp` LÀ `tmpfs` (2.7 GB trên RAM):** Trên VM lab, `/tmp` nằm trên RAM. Script `disk-usage.sh` **bắt buộc** ghi tệp tạm vào `/var/tmp/infrawatch_chaos_disk_fill.tmp` (thuộc phân vùng gốc `/` 74 GB), tính dung lượng từ `Used + Avail` của `df -BM /var/tmp` và **luôn chừa tối thiểu `1500 MB` trống**.
4. **WHITELIST CONTAINER:** Script `service-down.sh` chỉ cho phép dừng 3 container trong whitelist (`infrawatch-backend`, `infrawatch-grafana`, `infrawatch-node-exporter`), tuyệt đối không cho phép dừng Prometheus hoặc Alertmanager ngoài ý muốn.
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
