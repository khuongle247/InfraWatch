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

# 6. TC-CLOUD-02 / TC-DC-02: Dừng 01 container mô phỏng đơn lẻ (CLD-01 / DC-01)
./scripts/chaos/service-down.sh infrawatch-cloud-instance-01 75
./scripts/chaos/service-down.sh infrawatch-dc-node-01 75
```

---

## Danh mục Kịch bản Sự cố Mô phỏng Cloud & Data Center `[Proposed]` (Phối hợp M03 – W07/IF-018)

Danh mục dưới đây chuẩn hóa các kịch bản diễn tập sự cố cho 4 container mô phỏng trong `docker-compose.simulation.yml` (`PR #31`: `infrawatch-cloud-instance-01..02`, `infrawatch-dc-node-01..02`, cổng nội bộ `8001`, endpoints `/metrics` và `/health`). Toàn bộ trạng thái định lượng giữ nhãn `[Proposed]` theo `CON-007` cho đến khi M03 hoàn thiện exporter/rules và M06 chạy đo thực nghiệm trên lab.

### 1. 4 Kịch bản Sự cố Cloud (`CLD-01..04`)

| Mã kịch bản | Tên kịch bản & Mục tiêu | Cơ chế tiêm lỗi & Thông số vận hành | Alert Rules & Hành vi kỳ vọng (`INH-01..04`) |
| :--- | :--- | :--- | :--- |
| **CLD-01** | **Instance Crash / Spot Preemption**<br>*(TC-CLOUD-02, TC-ENV-02)* | Dừng riêng `infrawatch-cloud-instance-01` (hoặc `02`) trong `75s` bằng `./scripts/chaos/service-down.sh infrawatch-cloud-instance-01 75`. | Kích hoạt `ContainerDown` (`for: 30s`) cho đúng instance bị dừng và **`INH-03` ức chế `ServiceEndpointDown`** cùng `environment="cloud"`, `cluster="infrawatch-lab"`, `service_name`. `cloud-instance-02` và cụm `dc`/`local` vẫn `UP`. |
| **CLD-02** | **Traffic Burst & Short CPU Spike**<br>*(TC-CLOUD-02, TC-CHAOS-04)* | Phát burst qua workload replay hoặc ép tải CPU `> 120s` (kèm pha Short Spike `15s–20s` `< for` để đo `True Negative`).<br>*Lưu ý Config-Aware:* `PR #31` khóa `cpus: 0.5`; nếu test rule `ContainerHighCpuUsage > 1 core` qua cAdvisor phải **nới tạm `cpus: 1.5` trên duy nhất 01 container mục tiêu**, còn phát burst qua replay metric thì giữ `cpus: 0.5`. | Pha Short Spike `15s–20s` không được chuyển `Firing` (`FP = 0`); pha tải bền vững vượt cửa sổ `[3m]` + `for: 60s` kích hoạt `ContainerHighCpuUsage` và tự `Resolved` sau `T_stop`. |
| **CLD-03** | **Service Latency Degradation**<br>*(FR-SVC-004)* | Giả lập `/health` trên `cloud-instance-01` phản hồi trễ `2.5s–3.0s` (`> 2s`, `for: 60s`) trong khi vẫn trả HTTP `200`. | Kích hoạt `BlackboxHighLatency` (`warning`) cho riêng `cloud-instance-01`; không kích hoạt nhầm `ServiceEndpointDown` hoặc `ContainerDown`. |
| **CLD-04** | **App Unhealthy HTTP `503`**<br>*(Kiểm chứng vế ngược `INH-03`)* | Container `infrawatch-cloud-instance-01` vẫn chạy (`UP` trên cAdvisor) nhưng `/health` trả HTTP `503` liên tục `75s`. | **Chỉ nổ `ServiceEndpointDown` (`critical`, `for: 30s`)**; `ContainerDown` không kích hoạt (xác nhận vế ngược của `INH-03` khi tiến trình sống nhưng app lỗi). |

### 2. 4 Kịch bản Sự cố Data Center (`DC-01..04`)

| Mã kịch bản | Tên kịch bản & Mục tiêu | Cơ chế tiêm lỗi & Thông số vận hành | Alert Rules & Hành vi kỳ vọng (`INH-01..04`) |
| :--- | :--- | :--- | :--- |
| **DC-01** | **Single Node Outage**<br>*(TC-DC-02, TC-ENV-02)* | Dừng riêng `infrawatch-dc-node-01` trong `75s` bằng `./scripts/chaos/service-down.sh infrawatch-dc-node-01 75`, giữ nguyên `dc-node-02`. | Kích hoạt `ContainerDown` + `INH-03` ức chế `ServiceEndpointDown` cho `dc-node-01`; tỷ lệ cụm DC phản ánh đúng **`1 UP / 1 DOWN`** (`dc-node-02` & `local` không ảnh hưởng dù cùng `ON_PREM`). |
| **DC-02** | **Memory Leak / RAM Exhaustion**<br>*(An toàn RAM VM `< 4.0 GiB`)* | Replay hoặc ép tải RAM `> 512 MiB` trong `>= 60s` trên **duy nhất 01 container**.<br>*An toàn tài nguyên:* `PR #31` đặt `mem_limit: 256m`; khi test rule `ContainerHighMemoryUsage > 512 MiB` chỉ **nới tạm `mem_limit` lên tối đa `600m–768m` trên đúng 01 container mục tiêu và chạy tuần tự** (cấm ép đồng thời cả 4) để tổng RAM VM luôn `< 4.0 GiB`. | Kích hoạt `ContainerHighMemoryUsage` (`> 512 MiB`, `for: 60s`) cho container mục tiêu và tự giải phóng bộ nhớ/chuyển `Resolved` sau `T_stop`, không gây Linux OOM Killer. |
| **DC-03** | **Exporter Hang / Stale Metrics**<br>*(DR-009, FR-HLT-002)* | Giả lập `/metrics` của `dc-node-01` trả HTTP `503` hoặc timeout `> 10s` (`scrape_timeout`). | Kích hoạt `ScrapeTargetDown` (`for: 30s`, `critical`); dữ liệu stale phân biệt rõ trạng thái `missing / stale / UNKNOWN` với giá trị `0` hợp lệ (`DR-009`). |
| **DC-04** | **Flapping / Intermittent Link**<br>*(TC-CHAOS-05, FR-ALT-007/008)* | Đảo trạng thái `/health` `200 <-> 503` theo chu kỳ `20s–25s` lặp `3–4` lần. | Kiểm chứng Alertmanager gom nhóm & chống spam (`group_wait: 10s`, `group_interval: 30s`, `repeat_interval: 1h`); sau khi link ổn định `200`, không kẹt alert `Firing`. |

### 3. Kịch bản Gợi ý Tùy chọn & Khóa Phạm vi (`Out-of-Scope`)

- **`MULTI-01` `[Gợi ý tùy chọn — chờ M03/nhóm xác nhận]`:** Dừng đồng thời 2 DC nodes (`dc-node-01` + `dc-node-02`) hoặc 1 Cloud + 1 DC (`cloud-instance-01` + `dc-node-01`) trong `75s` bằng `docker stop` để kiểm chứng Alertmanager Grouping (`FR-ALT-007` — tách nhóm theo `environment` và `node_id`) mà không làm gián đoạn cụm `local`.
- **Khóa phạm vi Out-of-Scope (`CON-001..006`):**
  - Tuyệt đối **không** giả lập hạ tầng vật lý ngoài phạm vi (UPS, PDU, HVAC, cảm biến nhiệt độ), SNMP/DCIM, Cloud API thật hay Kubernetes.
  - Kịch bản làm đầy ổ cứng (**Disk Full**, `TC-CHAOS-02`) **chỉ chạy ở tầng host `local`** qua `disk-usage.sh` ghi vào `/var/tmp` (luôn chừa tối thiểu `1500 MB` trống; cấm ghi vào `/tmp` vì là `tmpfs` `2.7 GB` trên RAM).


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
