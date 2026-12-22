# Chaos Engineering & Fault Injection Framework — InfraWatch

Thư mục này chứa các kịch bản mô phỏng sự cố thực nghiệm (Chaos Tests) nhằm kiểm chứng khả năng phát hiện bất thường, kích hoạt cảnh báo và phục hồi (`RESOLVED`) của hệ thống giám sát **InfraWatch**.

---

## ⚠️ NGUYÊN TẮC AN TOÀN BẮT BUỘC (SAFETY PROTOCOLS)

1. **CHỈ CHẠY TRÊN VM LAB CÔ LẬP (`infrawatch-server`):** Tuyệt đối không chạy trên máy cục bộ có dữ liệu quan trọng hoặc môi trường sản xuất; luôn đảm bảo M02 đã chụp **VMware Snapshot** trước khi chạy Chaos Test.
2. **AN TOÀN SHELL (`set -euo pipefail` & `CLEANED_UP=0`):** Cả 3 script đều bật `set -euo pipefail`, sử dụng `trap cleanup EXIT INT TERM` kèm cờ chống chạy lặp `CLEANED_UP=0` để đảm bảo nhấn `Ctrl + C` hoặc kết thúc đột ngột vẫn thu hồi sạch tài nguyên đúng 1 lần.
3. **BẪY `/tmp` LÀ `tmpfs` (2.7 GB trên RAM):** Trên VM lab, `/tmp` nằm trên RAM. Script `disk-usage.sh` **bắt buộc** ghi tệp tạm vào `/var/tmp/infrawatch_chaos_disk_fill.tmp` (thuộc phân vùng gốc `/` 74 GB), tính dung lượng từ `Used + Avail` của `df -BM /var/tmp` và **luôn chừa tối thiểu `1500 MB` trống**.
4. **WHITELIST CONTAINER:** Script `service-down.sh` chỉ cho phép dừng `7` container trong whitelist (`infrawatch-backend`, `infrawatch-grafana`, `infrawatch-node-exporter`, cùng 4 container mô phỏng của PR `#31`: `infrawatch-cloud-instance-01`, `infrawatch-cloud-instance-02`, `infrawatch-dc-node-01`, `infrawatch-dc-node-02`), tuyệt đối không cho phép dừng `prometheus`, `alertmanager`, `postgres` hoặc `cadvisor` ngoài ý muốn.
5. **GHI LOG CHUẨN KPI (`UTC`):** Mọi kịch bản tự động ghi 2 mốc thời gian chuẩn UTC ra tệp `/var/tmp/chaos_*.log` theo định dạng:
   - `[KPI_TIMESTAMP] T0=YYYY-MM-DDTHH:MM:SSZ ...`
   - `[KPI_TIMESTAMP] T_stop=YYYY-MM-DDTHH:MM:SSZ ...`

---

## Danh mục kịch bản Chaos & Cách sử dụng

| Script | Mục tiêu & Chế độ hỗ trợ | Tham số mặc định & Log KPI | Chỉ số Prometheus chịu ảnh hưởng |
| :--- | :--- | :--- | :--- |
| `high-cpu.sh` | Mô phỏng tải CPU cao bằng `stress-ng` (fallback bash loop). Hỗ trợ cả `TC-CHAOS-01` (bền vững `Config-Aware`) và `TC-CHAOS-04` (Short Spike `20s`). | Mặc định: `240s`, `$(nproc)` (`4` cores trên VM lab).<br>Log: `/var/tmp/chaos_high_cpu.log` | `node_cpu_seconds_total`, `node_load1` |
| `disk-usage.sh` | Tạo tệp tạm tại `/var/tmp/infrawatch_chaos_disk_fill.tmp` để đẩy mức dùng phân vùng `/` vượt ngưỡng cảnh báo (>85%) mà vẫn chừa `>= 1500 MB` trống. | Mặc định: `auto` (~87% từ `Used + Avail`), giữ `120s`.<br>Log: `/var/tmp/chaos_disk_usage.log` | `node_filesystem_free_bytes`, `node_filesystem_size_bytes` |
| `service-down.sh` | Dừng container thuộc whitelist (`infrawatch-backend`, `infrawatch-grafana`, `infrawatch-node-exporter`, `infrawatch-cloud-instance-01..02`, `infrawatch-dc-node-01..02`) rồi tự động `docker start` lại. | Mặc định: `infrawatch-backend`, `75s`.<br>Log: `/var/tmp/chaos_service_down.log` | `up`, `container_last_seen`, `probe_success` |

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

Danh mục dưới đây chuẩn hóa các kịch bản diễn tập sự cố cho 4 container mô phỏng trong `docker-compose.simulation.yml` (`PR #31` + `PR #42`: `infrawatch-cloud-instance-01..02` với `region="lab-region-01"`, `zone="lab-zone-01/02"`; `infrawatch-dc-node-01..02` với `dc="lab-dc-01"`, `rack="lab-rack-01/02"`, cổng nội bộ `8001`, endpoints `/metrics` và `/health`). Toàn bộ ngưỡng định lượng giữ nhãn `[Proposed]` theo `CON-007` cho đến khi M06 hoàn tất đo thực nghiệm trên lab.

> **Lưu ý an toàn khi dùng `scripts/simulate-cloud-dc-fault.ps1` (PR `#42`):**
> - Trong `container_alerts.yml`, rule `ContainerDown`, `ContainerHighCpuUsage`, `ContainerHighMemoryUsage` đã lọc `simulation!="true"` (và loại trừ 4 tên container mô phỏng) để tách biệt với `simulation_alerts.yml`. Vì vậy, khi dừng `infrawatch-cloud-instance-01` hoặc `infrawatch-dc-node-01`, cảnh báo kích hoạt trên Blackbox probe sẽ là **`CloudSimulationServiceDown`** / **`DCSimulationServiceDown`** (`for: 30s`, `simulation="true"`), còn lỗi logic zone/rack kích hoạt **`CloudZoneUnavailable`** (`INH-05` -> `CloudInstanceUnavailable`) / **`DCRackUnavailable`** (`INH-06` -> `DCNodeUnavailable`).
> - Chế độ `memory-container` trong `scripts/simulate-cloud-dc-fault.ps1` cấp phát `205 MiB` bên trong container có `mem_limit: 256m` (cận trần RAM của cgroup sau khi cộng process `simulation.py`). **Chỉ chạy tuần tự trên tối đa 01 container tại một thời điểm** (hoặc cân nhắc hạ mức cấp phát kiểm thử xuống `196–200 MiB` nếu cần giữ biên an toàn dưới `256m` mà vẫn vượt ngưỡng alert `192 MiB`).

### 1. 4 Kịch bản Sự cố Cloud (`CLD-01..04`)

| Mã kịch bản | Tên kịch bản & Mục tiêu | Cơ chế tiêm lỗi & Thông số vận hành | Alert Rules & Hành vi kỳ vọng (`INH-01..06`) |
| :--- | :--- | :--- | :--- |
| **CLD-01** | **Instance Crash / Spot Preemption**<br>*(TC-CLOUD-02, TC-ENV-02)* | Dừng riêng `infrawatch-cloud-instance-01` (`lab-zone-01`) trong `75s` bằng `./scripts/chaos/service-down.sh infrawatch-cloud-instance-01 75`, hoặc bật kịch bản `CloudInstanceUnavailable` / `CloudZoneUnavailable`. | Dừng container kích hoạt **`CloudSimulationServiceDown`** (`for: 30s`, `simulation="true"`, không trùng với `ContainerDown` đã lọc `simulation!="true"`); kịch bản domain `CloudZoneUnavailable` kích hoạt **`INH-05` ức chế `CloudInstanceUnavailable`** trên `['environment', 'region', 'zone']`. `cloud-instance-02` (`lab-zone-02`) và cụm `dc`/`local` vẫn `UP`. |
| **CLD-02** | **Traffic Burst & Short CPU Spike**<br>*(TC-CLOUD-02, TC-CHAOS-04)* | Phát burst qua `cpu-workload` hoặc `cpu-container` (`210s` mặc định trong `simulate-cloud-dc-fault.ps1`, khớp `rate[2m] + for: 30s`), kèm pha Short Spike `15s–20s` `< for` để đo `True Negative`.<br>*Lưu ý Config-Aware:* Container khóa `cpus: 0.5`; ngưỡng **`CloudSimulationContainerHighCpu`** là `> 0.4` core (`80%` giới hạn `0.5` core) trên `rate[2m]` + `for: 30s` (độ trễ $\le 180\text{s}$). | Pha Short Spike `15s–20s` không được chuyển `Firing` (`FP = 0`); pha tải bền vững kích hoạt **`CloudSimulationContainerHighCpu`** (`simulation="true"`) hoặc **`SimulationWorkloadCpuHigh`** (`cpu-workload`) và tự `Resolved` sau `T_stop`. |
| **CLD-03** | **Service Latency Degradation**<br>*(FR-SVC-004)* | Giả lập `/health` trên `cloud-instance-01` phản hồi trễ `2.5s–3.0s` hoặc bật workload `http-latency` (`> 0.502s`, `for: 30s`). | Kích hoạt **`CloudWorkloadHttpLatencyHigh`** (`warning`, chế độ workload replay) cho riêng `cloud-instance-01`; không kích hoạt nhầm `CloudSimulationServiceDown`. |
| **CLD-04** | **App Unhealthy HTTP `503`**<br>*(Kiểm chứng probe vs container sống)* | Container `infrawatch-cloud-instance-01` vẫn chạy (`UP` trên cAdvisor) nhưng `/health` trả HTTP `503` liên tục `75s`. | Chỉ nổ **`CloudSimulationServiceDown`** (`critical`, `for: 30s`, `simulation="true"`); `cAdvisor` vẫn xác nhận container sống, phân biệt rõ lỗi ứng dụng với lỗi dừng container. |

### 2. 4 Kịch bản Sự cố Data Center (`DC-01..04`)

| Mã kịch bản | Tên kịch bản & Mục tiêu | Cơ chế tiêm lỗi & Thông số vận hành | Alert Rules & Hành vi kỳ vọng (`INH-01..06`) |
| :--- | :--- | :--- | :--- |
| **DC-01** | **Single Node Outage**<br>*(TC-DC-02, TC-ENV-02)* | Dừng riêng `infrawatch-dc-node-01` (`lab-dc-01` / `lab-rack-01`) trong `75s` bằng `./scripts/chaos/service-down.sh infrawatch-dc-node-01 75`, giữ nguyên `dc-node-02` (`lab-rack-02`), hoặc bật `DCRackUnavailable`. | Dừng container kích hoạt **`DCSimulationServiceDown`** (`for: 30s`, `simulation="true"`) cho `dc-node-01`; lỗi rack kích hoạt **`DCRackUnavailable` + `INH-06` ức chế `DCNodeUnavailable`** theo `['environment', 'dc', 'rack']`. Tỷ lệ cụm DC phản ánh đúng **`1 UP / 1 DOWN`** (`dc-node-02` & `local` không ảnh hưởng dù cùng `ON_PREM`). |
| **DC-02** | **Memory Leak / RAM Exhaustion**<br>*(An toàn RAM VM `< 4.0 GiB`)* | Replay (`memory-workload` -> `SimulationWorkloadMemoryHigh`) hoặc `memory-container` (`> 192 MiB`, `for: 30s` trên **`DCSimulationContainerHighMemory`**) trên **duy nhất 01 container**.<br>*An toàn tài nguyên:* Do container đặt `mem_limit: 256m`, chế độ `memory-container` (`205 MiB`) chỉ chạy **tuần tự trên đúng 01 container** để tránh sát trần cgroup OOM và giữ tổng RAM VM `< 4.0 GiB`. | Kích hoạt **`DCSimulationContainerHighMemory`** (`> 192 MiB`, `for: 30s`, `simulation="true"`) hoặc **`SimulationWorkloadMemoryHigh`** cho container mục tiêu và tự giải phóng bộ nhớ/chuyển `Resolved` sau `T_stop`, không gây Linux OOM Killer. |
| **DC-03** | **Exporter Hang / Stale Metrics**<br>*(DR-009, FR-HLT-002)* | Giả lập `/metrics` của `dc-node-01` trả HTTP `503` hoặc timeout `> 10s` (`scrape_timeout`). | Kích hoạt `ScrapeTargetDown` (`for: 30s`, `critical`); dữ liệu stale phân biệt rõ trạng thái `missing / stale / UNKNOWN` với giá trị `0` hợp lệ (`DR-009`). |
| **DC-04** | **Flapping / Intermittent Link**<br>*(TC-CHAOS-05, FR-ALT-007/008)* | Đảo trạng thái `/health` `200 <-> 503` theo chu kỳ `20s–25s` lặp `3–4` lần. | Kiểm chứng Alertmanager gom nhóm & chống spam (`group_wait: 10s`, `group_interval: 30s`, `repeat_interval: 1h`); sau khi link ổn định `200`, không kẹt alert `Firing`. |

### 3. Kịch bản Gợi ý Tùy chọn & Khóa Phạm vi (`Out-of-Scope`)

- **`MULTI-01` `[Gợi ý tùy chọn — chờ M03/nhóm xác nhận]`:** Dừng đồng thời 2 DC nodes (`dc-node-01` + `dc-node-02`) hoặc 1 Cloud + 1 DC (`cloud-instance-01` + `dc-node-01`) trong `75s` bằng `docker stop` để kiểm chứng Alertmanager Grouping (`FR-ALT-007` — tách nhóm theo `environment` và `node_id`) mà không làm gián đoạn cụm `local`.
- **Khóa phạm vi Out-of-Scope (`CON-001..006`):**
  - Tuyệt đối **không** giả lập hạ tầng vật lý ngoài phạm vi (UPS, PDU, HVAC, cảm biến nhiệt độ), SNMP/DCIM, Cloud API thật hay Kubernetes.
  - Kịch bản làm đầy ổ cứng (**Disk Full**, `TC-CHAOS-02`) **chỉ chạy ở tầng host `local`** qua `disk-usage.sh` ghi vào `/var/tmp` (luôn chừa tối thiểu `1500 MB` trống; cấm ghi vào `/tmp` vì là `tmpfs` `2.7 GB` trên RAM).
