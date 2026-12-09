# Kế hoạch Kiểm thử Toàn diện (Test Plan) — InfraWatch (N4.7)

Tài liệu này xác định mục tiêu, phạm vi, thông số môi trường lab, chiến lược kiểm thử theo cấu hình (**Config-Aware Testing**), quy chuẩn minh chứng, lộ trình **12 cổng kiểm soát (`G1–G12`)** và tiêu chí nghiệm thu cho hệ thống **InfraWatch** theo chuẩn **`InfraWatch - SRS.docx` (v1.0: 86 FR, 22 NFR, 15 BR, 18 AC)** và chiến lược kiểm thử sớm (**Shift-Left Testing**).

---

## 1. Mục tiêu Kiểm thử
- Đảm bảo hệ thống thu thập metrics chính xác từ host, containers và probe services với labels `environment`, `site`, `cluster`, `node_id`, `service_name` phù hợp.
- Đảm bảo cơ chế đánh giá quy tắc cảnh báo (Rule Evaluation) và thông báo qua Telegram hoạt động đúng ngưỡng và đúng độ trễ quy định.
- Đảm bảo Web Dashboard và Backend API hoạt động ổn định, không rò rỉ bộ nhớ hoặc nghẽn cổ chai khi truy vấn dữ liệu chuỗi thời gian.
- Kiểm chứng khả năng chịu lỗi, khả năng phục hồi (`Resolved`) và tính bền vững của hệ thống thông qua các kịch bản diễn tập sự cố (Chaos Testing).
## 1. Mục tiêu, Phạm vi & Cổng Tiếp nhận Kiểm thử

### 1.1. Mục tiêu Kiểm thử
- Đảm bảo hệ thống thu thập metrics liên tục, chính xác theo chu kỳ `15s`, phân tách dữ liệu độc lập giữa **3 môi trường** (`ENV-LOCAL`, `ENV-CLOUD`, `ENV-DC`) và phân biệt rõ giá trị `0` hợp lệ với trạng thái thiếu/cũ (`missing / stale / UNKNOWN` theo `DR-009`).
- Đảm bảo cơ chế đánh giá **13 Alert Rules**, **3 quy tắc ức chế (`INH-01..03`)** và định tuyến Telegram hoạt động đúng ngưỡng, chống spam (`Alert Flapping`) và đáp ứng độ trễ theo phân tầng `Config-Aware`.
- Đảm bảo vòng đời **Incident** (`DETECTED -> ACKNOWLEDGED -> INVESTIGATING -> RESOLVED -> CLOSED`) và quy tắc **`BR-011`** (Alert `RESOLVED` không tự động đóng Incident sang `CLOSED`), cũng như đối chiếu 3 nguồn dữ liệu (`PromQL <-> FastAPI/PostgreSQL <-> React/Grafana`).
- Kiểm chứng hiệu năng (`API p95`, `Resource Footprint`), khả năng chịu lỗi (Chaos Testing), an toàn bảo mật và tính tái lập hạ tầng.

### 1.2. Ranh giới Kiến trúc & Phạm vi Khóa (`SRS v1.0`)
- **Tách rời kho dữ liệu (`CON-004`):** `Prometheus TSDB` là nguồn lưu trữ time-series duy nhất (`retention 15d`); `PostgreSQL` chỉ lưu **7 entity nghiệp vụ** (`Environment`, `Node`, `Container`, `Service`, `Incident`, `IncidentAlert`, `IncidentHistory`), tuyệt đối không lưu raw time-series.
- **Phân định tầng trực quan hóa:** **React Dashboard (`:3000`)** là giao diện điều hành nghiệp vụ chính; **Grafana (`:3001`)** phục vụ phân tích kỹ thuật chuyên sâu và drill-down metrics.
- **Phạm vi mô phỏng đa môi trường (`BR-013`, `BR-015`):** `ENV-LOCAL` (`01` node) + `ENV-CLOUD` (tối thiểu `02` instances logic gắn nhãn `environment="cloud"`, `provider`, `region`, `zone`, `simulation="true"`) + `ENV-DC` (tối thiểu `02` nodes logic gắn nhãn `environment="dc"`, `site`, `room/cluster`, `rack`, `node_id`, `simulation="true"`).
- **Ngoài phạm vi (Out-of-Scope):** Không dựng Cloud thật, không triển khai Kubernetes, không SNMP/DCIM vật lý (UPS/PDU/HVAC), không AI anomaly prediction hay auto-remediation.

### 1.3. Điều kiện Tiếp nhận (Entry Criteria) & Nghiệm thu (DoD)
- **Entry Criteria:** QA chỉ thực thi kiểm thử tích hợp/hệ thống khi các thành viên M02–M05 bàn giao bản build/config có gắn **version/commit ID cụ thể**, kèm tài liệu đặc tả liên quan (`API_CONTRACT`, DB migration, Prometheus rules).
- **Definition of Done (DoD):** Hạng mục kiểm thử chỉ được đánh dấu `Done` khi đạt đủ bộ 8 tiêu chí chất lượng của dự án và có log/minh chứng thực tế lưu trong `evidence/`.

---

## 2. Thông số Môi trường Lab Đã Xác minh & Quy tắc An toàn (`infrawatch-server`)

### 2.1. Hạ tầng Máy chủ Lab (`[Verified]`)
- **Máy chủ:** VM `InfraWatch-Ubuntu2604` (Ubuntu Server `26.04.1 LTS` trên VMware Workstation Pro, vận hành theo phiên hẹn trước).
- **Kết nối:** Tailscale VPN `100.107.180.58` (SSH port `22`, user `phuong` thuộc nhóm `docker` không dùng `sudo`), SSH Local Port Forwarding cho `3000, 3001, 8000, 8080, 9090, 9093, 9100`.
- **Phần cứng xác minh:** **4 vCPU**, **5.2 GiB RAM** (4.0 GiB Swap), phân vùng gốc `/` dung lượng **74 GB** (trống `~62 GB`), thư mục `/tmp` là **`tmpfs` 2.7 GB (nằm trên RAM)**.
- **Ngăn xếp công cụ & dịch vụ:** Docker Engine `29.10.0`, Docker Compose Plugin `5.0.x`, `stress-ng 0.20.01`, `jq 1.8.1`, `Prometheus v2.52.0`, `Alertmanager v0.27.0`, `Node Exporter v1.8.1`, **`cAdvisor v0.61.1`**, **`Blackbox Exporter v0.25.0`** (`:9115`), `Grafana v10.4.2`, `FastAPI` + `PostgreSQL`, `React 18 + Vite`.
- **Baseline tham chiếu (26–27/11/2026):** `7/7` containers UP, `10/10` Prometheus targets `UP` (`15s`), footprint idle **`675.86 MiB RAM` (`0.66 GiB`)** & **`1.71% CPU`**, Host baseline `11.93% CPU` / `18.84% RAM` / `12.66% Disk /`.

### 2.2. Bẫy Kỹ thuật & Quy tắc An toàn Bắt buộc
1. **Execution Gate & Snapshot:** Tuyệt đối không chạy lệnh SSH gây tải/tiêm lỗi khi chưa có xác nhận trực tiếp từ người vận hành và xác nhận M02 đã chụp **VMware Snapshot**.
2. **Bẫy `/tmp` là `tmpfs` (`2.7 GB` trên RAM):** Khi thực hiện `TC-CHAOS-02` (`disk-usage.sh`), **bắt buộc** ghi tệp tạm vào **`/var/tmp`** (thuộc phân vùng `/` 74 GB) và tính dung lượng từ `df -BM /var/tmp`; luôn chừa tối thiểu `10%` dung lượng trống, cấm ghi vào `/tmp`.
3. **Giới hạn an toàn khi test RAM (`stress-ng --vm`):** Giữ mức tải kiểm thử Warning khoảng `3.5G` kèm `--vm-keep` và đặt trần an toàn tuyệt đối **`< 4.0G`** để tránh Linux OOM Killer đánh sập Prometheus hoặc SSH.
4. **Bẫy `cAdvisor v0.61.1`:** Không dùng `absent(container_last_seen{...})` để phát hiện dừng 1 container đơn lẻ; sử dụng `(time() - last_over_time(container_last_seen{name=~"infrawatch-.*"}[10m])) > 25` để giữ nguyên nhãn `name`.
5. **An toàn Script & Bảo mật Git (`NFR-SEC-01`):** Mọi script trong `scripts/chaos/*.sh` bắt buộc có tham số giới hạn thời gian (`--timeout`/duration) và `trap cleanup EXIT INT TERM`; tuyệt đối không commit `.env`, token hoặc thư mục `.agents/` cá nhân lên nhánh chung.

---

### Cấp độ 1: Kiểm thử Đơn vị & Tích hợp (Unit & Integration Testing — `tests/integration/`)
- **Backend API (`docs/api/API_CONTRACT.md`):** Kiểm thử các endpoint `/health`, `/api/v1/metrics/overview`, `/api/v1/hosts`, `/api/v1/containers`, `/api/v1/alerts/active` (kiểm tra status code `200`, schema JSON, xử lý lỗi `400/404`, và xử lý ngoại lệ `500 PROMETHEUS_UNAVAILABLE` khi Prometheus không phản hồi).
- **Đối chiếu 3 nguồn dữ liệu (Data Truth Triangulation):** So sánh giá trị metrics tại cùng thời điểm giữa **PromQL gốc $\leftrightarrow$ FastAPI Response $\leftrightarrow$ React Dashboard / Grafana** (sai số làm tròn cho phép $\Delta \le 0.1\%$, độ lệch chu kỳ polling $\Delta t \le 15\text{s}$).
- **Scrape Pipeline:** Kiểm tra các target local `prometheus`, `node-exporter-local`, `cadvisor`, `alertmanager`, `blackbox-exporter`, `blackbox-http` và `blackbox-tcp` ở trạng thái `UP`; xác nhận Cloud/DC placeholder chưa được tính là target active.
- **Label Contract:** Kiểm tra `site=lab-site-01`, `cluster=infrawatch-lab` và đúng `environment`/`node_id` qua Targets API; probe và container alert liên quan phải có cùng `service_name`.

### Cấp độ 2: Kiểm thử Toàn hệ thống (End-to-End System Testing — `tests/system/`)
- **E2E-01 (Auto Discovery & Sync):** Khởi chạy một container ứng dụng mới $\rightarrow$ cAdvisor phát hiện $\rightarrow$ Prometheus hiển thị metrics $\rightarrow$ Web Dashboard cập nhật container trong danh sách.
- **E2E-02 (Alert Lifecycle & Recovery):** Phát sinh sự cố ($T_0$) $\rightarrow$ Prometheus chuyển alert từ `Pending` sang `Firing` ($T_1$) $\rightarrow$ Alertmanager gửi tin Telegram ($T_2$) $\rightarrow$ dừng sự cố ($T_{\text{stop}}$) $\rightarrow$ hệ thống tự động phục hồi và gửi thông báo `RESOLVED` ($T_3$). Với container down, xác nhận `ContainerDown` ghép theo `environment`, `cluster`, `service_name` và INH-03 không chặn nhầm service khác.

### Cấp độ 3: Kiểm thử Chịu lỗi & Tình huống Biên (Chaos & Boundary Testing — `scripts/chaos/` & `tests/chaos/`)
- **Chaos-01 (High CPU — Positive):** Chạy `scripts/chaos/high-cpu.sh` vượt ngưỡng cảnh báo duy trì qua thời gian `for` $\rightarrow$ kiểm tra `HostHighCpuUsageWarning`/`HostHighCpuUsageCritical` chuyển `Firing` và tự động `Resolved` sau khi dừng script.
- **Chaos-02 (Disk Pressure — Positive):** Chạy `scripts/chaos/disk-usage.sh` trên phân vùng/volume thử nghiệm được cấp phép vượt ngưỡng `85%` $\rightarrow$ kiểm tra alert `HostDiskSpaceFilling` kích hoạt và tự động xóa file tạm (`cleanup`) để xác nhận `Resolved`.
- **Chaos-03 (Service Down — Positive):** Chạy `scripts/chaos/service-down.sh infrawatch-backend 90` $\rightarrow$ kiểm tra `ContainerDown` kích hoạt, probe alerts cùng service được ức chế theo INH-03, và container được khởi động lại.
- **Chaos-04 (Short CPU Spike — Negative / Boundary):** Tạo tải CPU tăng vọt trong thời gian ngắn (`5–10 giây`, thấp hơn thời gian `for` của Alert Rule) $\rightarrow$ xác nhận hệ thống **không** phát sinh cảnh báo giả (`True Negative` để tính `False Positive Rate`).
- **Chaos-05 (Alert Flapping — Boundary):** Bật/tắt liên tục dịch vụ trong khoảng thời gian ngắn $\rightarrow$ kiểm tra cơ chế gom nhóm (`group_wait` / `group_interval`) của Alertmanager để tránh gửi tin nhắn trùng lặp hàng loạt.

> **Lưu ý đồng bộ cấu hình kỹ thuật:** Thời gian dừng container phải vượt ngưỡng heartbeat `25s` + `for: 30s` và độ trễ scrape/evaluation. Ghi MTTD thực đo cho từng alert; không dùng `activeAt` làm thời điểm chuyển sang `firing`.
## 3. Các Cấp độ & Danh mục 41 Kịch bản Kiểm thử (`docs/TEST_CASES.md`)

Toàn bộ yêu cầu trong `SRS v1.0` được truy vết 1-1 qua `docs/TRACEABILITY_MATRIX.md` và chi tiết hóa thành **41 Test Cases** chia làm 4 cấp độ thực thi:

### Cấp độ 1: Kiểm thử Hạ tầng, Bảo mật & Tích hợp (`tests/integration/` — 16 Test Cases)
- **Hạ tầng & Bảo mật (`TC-INFRA-01..04`, `TC-SEC-01..02` — 6 TC):** Kiểm chứng triển khai Docker Compose (`unless-stopped`, retention `15d`), pipeline scrape `15s` của Node Exporter/cAdvisor/Blackbox, Grafana provisioning, khóa truy cập ẩn danh (`GF_USERS_ALLOW_SIGN_UP=false`) và rà soát lộ lọt secrets trên Git.
- **Backend REST API Contract (`TC-API-01..07` — 7 TC):** Kiểm thử các endpoint theo `API_CONTRACT` (16 endpoints SRS Mục 6.2), mã lỗi `400/404/422` và kịch bản cô lập lỗi `500 PROMETHEUS_UNAVAILABLE` khi mất kết nối Prometheus.
- **Đối chiếu 3 nguồn dữ liệu — Data Truth Triangulation (`TC-DATA-01..03` — 3 TC):** So sánh chéo giá trị, đơn vị, nhãn môi trường và timestamp giữa **Prometheus (PromQL gốc) $\leftrightarrow$ FastAPI / PostgreSQL $\leftrightarrow$ React Dashboard / Grafana** (sai số giá trị `<= 0.1%`, độ lệch polling `<= 15s`).

### Cấp độ 2: Kiểm thử Đa môi trường, Incident & Sức khỏe SRS v1.0 (`tests/system/` — 17 Test Cases)
- **Đa môi trường & Mô phỏng Cloud/DC (`TC-ENV-01..02`, `TC-CLOUD-01..02`, `TC-DC-01..02` — 6 TC):** Kiểm chứng phân tách 2 Cloud instances (`environment="cloud"`, badge `Simulation`), 2 DC nodes (`Site -> Room/Cluster -> Rack -> Node`), lọc độc lập không trộn lẫn dữ liệu (`BR-015`) và khoanh vùng lỗi đơn lẻ trên từng node.
- **Vòng đời Incident & PostgreSQL (`TC-INC-01..06` — 6 TC):** Kiểm chứng luồng `Alertmanager webhook -> FastAPI -> PostgreSQL`, chống trùng bản ghi khi nhận alert lặp (deduplication), audit timeline 5 trạng thái (`DETECTED -> ACKNOWLEDGED -> INVESTIGATING -> RESOLVED -> CLOSED`), tách rời time-series (`CON-004`) và quy tắc **`BR-011`** (Alert `RESOLVED` không tự đóng Incident).
- **Cảnh báo nâng cao & Trạng thái thiếu dữ liệu (`TC-ALT-01..02`, `TC-HLT-01..03` — 5 TC):** Kiểm chứng 3 quy tắc ức chế (`INH-01..03`), cơ chế ghi nhận lỗi khi gửi Telegram thất bại (`BR-008`), phân biệt giá trị `0` với `missing/stale/UNKNOWN` (`DR-009`), mất kết nối PostgreSQL và hiển thị `Loading / Error / Empty` trên UI.

### Cấp độ 3: Kiểm thử Diễn tập Sự cố & Tình huống Biên (`scripts/chaos/` & `tests/chaos/` — 5 Test Cases)
- **`TC-CHAOS-01` (High CPU — Positive):** Chạy `scripts/chaos/high-cpu.sh` duy trì tải **`220s–240s`** để đẩy cửa sổ `rate` vượt ngưỡng và xác nhận `Firing` $\rightarrow$ `Resolved`.
- **`TC-CHAOS-02` (Disk Pressure — Positive):** Chạy `scripts/chaos/disk-usage.sh` ghi tệp tạm vào `/var/tmp` vượt ngưỡng `85%`, xác nhận `HostDiskSpaceFilling` kích hoạt và tự xóa sạch sau cleanup.
- **`TC-CHAOS-03` (Service / Container Down — Positive):** Chạy `scripts/chaos/service-down.sh` dừng container mục tiêu (`for: 30s`), xác nhận `ContainerDown` / `ServiceEndpointDown` và `Resolved` khi khôi phục.
- **`TC-CHAOS-04` (Short CPU Spike — Negative / Boundary):** Tạo tải CPU ngắn `5–10s` (nhỏ hơn `for`), xác nhận **không** bắn cảnh báo giả (`True Negative` để đo `False Positive Rate`).
- **`TC-CHAOS-05` (Alert Flapping — Boundary):** Bật/tắt liên tục dịch vụ kiểm tra `group_wait: 10s`, `group_interval: 30s`, `repeat_interval: 1h` của Alertmanager chống spam.

### Cấp độ 4: Kiểm thử Hiệu năng & Độ ổn định (`tests/performance/` — 3 Test Cases)
- **`TC-PERF-01` (API Concurrency):** Kiểm tra độ trễ `p95 < 300ms` khi gửi `50` concurrent requests tới Backend API.
- **`TC-PERF-02` (Resource Footprint):** Đo tổng RAM/CPU toàn stack qua `docker stats` và PromQL (`<= 1.5 GB RAM`, `<= 10% CPU`).
- **`TC-PERF-03` (Stability Run):** Do VM lab vận hành theo phiên trên laptop M02, phiên đo ổn định chạy liên tục **`2h–4h`** ($\ge 480$ mẫu scrape chu kỳ `15s`, thay thế phiên `24h–48h`) với mục tiêu `Scrape Success Rate >= 99.5%`.

---

## 4. Quy tắc `Config-Aware`, 5 Mốc Thời gian (`CON-007`) & Minh chứng (`evidence/`)

### 4.1. Hệ quy chiếu 5 Mốc Thời gian Chuẩn UTC & Phân tầng Độ trễ (`Config-Aware`)
- **5 mốc chuẩn:** $T_0$ (bắt đầu tiêm lỗi) $\rightarrow$ $T_1$ (`activeAt` trên Prometheus chuyển `firing`) $\rightarrow$ $T_2$ (Telegram/UI nhận cảnh báo) $\rightarrow$ $T_{\text{stop}}$ (dừng lỗi/khôi phục) $\rightarrow$ $T_3$ (xác nhận `RESOLVED`).
- **Công thức đo:** `MTTD = T1 - T0`, `Alert Delivery = T2 - T1`, `E2E = T2 - T0`, `MTTR = T3 - T_stop`, `Incident Duration = T3 - T0`.
- **Phân tầng độ trễ theo cấu hình thực tế (`docs/ALERT_AND_INHIBITION_SPEC.md` & `docs/KPI_DEFINITIONS.md`):**
  - **Nhóm Availability & Critical tức thời (`for: 30s`):** `NodeDown`, `ContainerDown`, `ServiceEndpointDown`, `RAM > 95%`, `Disk > 95%` $\rightarrow$ mục tiêu **`MTTD < 60s`**.
  - **Nhóm dùng cửa sổ trượt (`rate` / `for: 60s–120s`):** `CPU Critical > 90% [2m] + 30s`, `CPU Warning > 80% [3m] + 60s`, `Container CPU [3m] + 60s`, `Network [5m] + 120s` $\rightarrow$ kỳ vọng độ trễ tính theo cấu hình thực tế (`~105s–200s`), kịch bản `high-cpu.sh` bắt buộc duy trì **`220s–240s`**.

### 4.2. Độ tin cậy Thống kê & Bộ 4 Minh chứng Bắt buộc (`evidence/`)
- **Cỡ mẫu thống kê:** Mỗi kịch bản đo độ trễ được lặp **5–10 lần** qua script tự động (trích `activeAt` từ Prometheus API), giữ nhãn `[Proposed]` cho đến khi chốt baseline với PM/mentor (`CON-007`).
- **Bộ 4 minh chứng cho mỗi kịch bản E2E/Chaos:**
  1. `evidence/chaos-results/`: Log terminal/JSON kèm timestamp UTC tại thời điểm tiêm lỗi và `cleanup`.
  2. `evidence/screenshots/`: Ảnh chụp/query trạng thái `Firing` và đồ thị metric trên Prometheus (`:9090`) & Alertmanager (`:9093`).
  3. `evidence/screenshots/`: Ảnh chụp tin nhắn Telegram hiển thị rõ giờ nhận `FIRING` và `RESOLVED`.
  4. `evidence/screenshots/`: Ảnh chụp dữ liệu tương ứng trên React Dashboard (`:3000`), Grafana (`:3001`) hoặc bản ghi PostgreSQL.

---

## 3. Quy chuẩn Đo lường & Đóng gói Minh chứng (`evidence/`)
- **Độ tin cậy thống kê:** Mỗi kịch bản đo độ trễ ($T_0 \rightarrow T_3, T_{\text{stop}}$) được thực thi lặp lại **5–10 lần**; ghi timestamp lúc lần đầu quan sát trạng thái `firing` qua API. `activeAt` chỉ biểu thị lúc alert bắt đầu pending.
- **Quy chuẩn bộ 4 minh chứng cho mỗi kịch bản E2E/Chaos:**
  1. Log terminal kèm timestamp UTC tại thời điểm kích hoạt và dừng sự cố (`evidence/chaos-results/`).
  2. Ảnh chụp trạng thái `Firing` / đồ thị metric trên Prometheus (`evidence/screenshots/`).
  3. Ảnh chụp tin nhắn Telegram hiển thị rõ thời gian nhận cảnh báo và `RESOLVED` (`evidence/screenshots/`).
  4. Ảnh chụp dữ liệu hiển thị tương ứng trên React Dashboard / Grafana (`evidence/screenshots/`).
## 5. Lộ trình Kiểm thử W05 – W18 & 12 Cổng Kiểm soát (`G1–G12`)

| Tuần | Mã Task & Cổng | Trọng tâm Hoạt động QA (M06) | Đầu ra / Bằng chứng Bắt buộc |
| :--- | :--- | :--- | :--- |
| **W05** | `IF-006` \| **`G1`** | Đồng bộ `TEST_PLAN`, `RTM`, 41 `TEST_CASES`, `ALERT_AND_INHIBITION_SPEC` theo SRS v1.0; rà soát an toàn `scripts/chaos/*.sh`; khởi tạo khung `pytest`; chốt Handshake W06 với M03 & M05. | PR tài liệu QA & pytest skeleton; log smoke test cơ bản. |
| **W06** | `IF-012` \| **`G2`** | Chuẩn hóa test data, test environment & checklist smoke test; kiểm tra DB migration 7 bảng PostgreSQL và relabeling targets. | Checklist smoke test `pytest`; bằng chứng 7 bảng DB & targets `UP`. |
| **W07** | `IF-018` \| **`G3`** | Kiểm thử độc lập `02` Cloud instances + `02` DC nodes, mapping label–metadata và tình huống `NodeDown` / `ServiceDown`. | Kết quả `TC-ENV-01..02`, `TC-CLOUD-01..02`, `TC-DC-01..02`. |
| **W08** | `IF-024` \| **`G4`** | Smoke test E2E luồng `Alertmanager webhook -> FastAPI -> PostgreSQL -> React`; lập danh sách lỗi tích hợp. | Log E2E webhook & defect log tích hợp. |
| **W09** | `IF-030` \| **`G5`** | **Midterm Demo:** Rehearsal demo trực tiếp kịch bản Chaos; ghi video/log minh chứng; tổng hợp defect & baseline KPI ban đầu. | Bộ 4 minh chứng demo & báo cáo baseline giữa kỳ. |
| **W10** | `IF-036` | Kiểm thử ngưỡng cảnh báo, `Short CPU Spike` (`TC-CHAOS-04`), `Alert Flapping` (`TC-CHAOS-05`), chống trùng & ức chế (`INH-01..03`); **bắt đầu đo lặp 5–10 lần độ trễ `T0 -> T1 -> T2`**. | Bảng log đo lặp độ trễ & ma trận `TP/FP/TN/FN`. |
| **W11** | `IF-042` \| **`G6`** | Kiểm thử vòng đời Incident (`DETECTED -> ... -> CLOSED`), quy tắc `BR-011` và `Recovery Detection Time` (`T3 - T_stop`). | Kết quả `TC-INC-01..06` & log đo `MTTR`. |
| **W12** | `IF-048` | Đối chiếu 3 nguồn dữ liệu (`PromQL <-> FastAPI/DB <-> React/Grafana`), bộ lọc đa môi trường và xử lý `missing/stale` (`0` vs `null`). | Kết quả `TC-DATA-01..03`, `TC-HLT-01..03`. |
| **W13** | `IF-054` \| **`G7`** | **Feature Complete:** Chạy full functional test theo RTM; **hoàn tất đo lặp KPI trước kỳ nghỉ Tết**; đóng toàn bộ defect Blocker/Critical. | Báo cáo full test RTM & bộ số liệu KPI hoàn chỉnh. |
| **W14–W15** | `IF-060` \| **`G8`**<br>`IF-066` \| **`G9`** | Đo đạc & đối chiếu KPI theo từng môi trường/sự cố; chạy regression, reliability (`TC-PERF-03`) và negative tests; xác nhận defect đã đóng bằng evidence. | KPI Comparison Report & Regression Log (`evidence/`). |
| **W16** | `IF-072` \| **`G10`** | Hoàn thiện bộ hồ sơ nghiệm thu: `Test Report`, `RTM`, `KPI Report`, `Evidence Package`, `Known Issues`. | Hồ sơ QA hoàn chỉnh chuẩn bị đóng băng. |
| **W17** | `IF-078` \| **`G11`** | **Đóng băng hệ thống 100%:** Chạy final regression & acceptance checklist; xác nhận `0` test blocker tồn đọng. | Biên bản Acceptance Checklist `G11`. |
| **W18** | `IF-084` \| **`G12`** | **Bảo vệ đồ án:** Tổng kết kết quả kiểm thử/KPI, giới hạn môi trường lab và đóng góp thành viên. | Slide/tài liệu báo cáo QA bảo vệ. |

> **Lưu ý quản trị rủi ro lịch nghỉ Tết Nguyên đán (`W14–W15`, 31/01–13/02/2027):** Do VM lab `infrawatch-server` chạy theo phiên trên laptop cá nhân của M02, M06 **ưu tiên thực hiện các đợt đo lặp 5–10 lần KPI và kiểm thử hiệu năng/độ ổn định sớm trong giai đoạn `W10–W13`** (trước Tết) nhằm đảm bảo đủ số liệu thực nghiệm và không bị nghẽn tiến độ ở `G8–G9`.

---

## 6. Tiêu chí Nghiệm thu Dự kiến (`[Proposed]`)

> **Ghi chú (`CON-007`):** Các ngưỡng định lượng dưới đây mang nhãn `[Proposed]` (tham chiếu ban đầu). Ngưỡng nghiệm thu chính thức chỉ được khóa sau khi hoàn tất đo lặp thực nghiệm trên lab và được PM/mentor phê duyệt.

| Tiêu chí | Điều kiện ĐẠT dự kiến (`[Proposed]`) |
| :--- | :--- |
| **Tính sẵn sàng của dịch vụ** | 100% container trong `docker compose ps` ở trạng thái `running` hoặc `healthy`. |
| **Độ trễ phát hiện cảnh báo (MTTD)** | Đo riêng theo từng alert từ $T_0$ tới lần đầu thấy `firing`; mục tiêu **<= 60 giây** chỉ nghiệm thu sau khi chứng minh phù hợp với cửa sổ truy vấn, `for` và scrape/evaluation interval của rule đó. |
| **Độ trễ cảnh báo đầu-cuối (E2E)** | Tin nhắn Telegram được nhận trong vòng **<= 75 giây** kể từ khi sự cố bắt đầu ($T_2 - T_0$). |
| **Độ trễ xác nhận phục hồi (MTTR)** | Nhận được tin nhắn `[RESOLVED]` trong vòng **<= 90 giây** sau khi dừng sự cố ($T_3 - T_{\text{stop}}$). |
| **Chất lượng cảnh báo (Alert Quality)** | `Recall = 100%` (không bỏ sót 3 sự cố cốt lõi), `False Positive Rate <= 5%`. |
| **Mức chiếm dụng tài nguyên** | Ngăn xếp InfraWatch tiêu thụ **<= 1.5 GB RAM** và **<= 10% CPU** ở trạng thái nhàn rỗi. |
| **An toàn & Bảo mật (Security)** | Kiểm tra tự động 100% không phát hiện `.env`, token hoặc mật khẩu lộ lọt trong git history. |
| **Tính sẵn sàng của dịch vụ** | `100%` container trong `docker compose ps` ở trạng thái `running` hoặc `healthy`. |
| **Độ trễ phát hiện (`MTTD`)** | **`< 60 giây`** ($T_1 - T_0$) đối với nhóm Availability & Critical tức thời (`for: 30s`); nhóm cửa sổ trượt đo theo cấu hình thực tế (`Config-Aware`). |
| **Độ trễ gửi thông báo (`Alert Delivery`)** | **`< 15 giây`** ($T_2 - T_1$) từ lúc Prometheus `Firing` đến khi Telegram nhận tin. |
| **Độ trễ cảnh báo đầu-cuối (`E2E`)** | **`< 75 giây`** ($T_2 - T_0$) cho nhóm rule `for: 30s`. |
| **Độ trễ xác nhận phục hồi (`MTTR`)** | **`< 90 giây`** ($T_3 - T_{\text{stop}}$) đến khi nhận thông báo `[RESOLVED]`. |
| **Chất lượng cảnh báo (`Alert Quality`)** | `Precision >= 95%`, `Recall = 100%` (không bỏ sót sự cố cốt lõi), `False Positive Rate <= 5%`. |
| **Độ đầy đủ & Chính xác dữ liệu** | `Scrape Success Rate >= 99.5%`, `Data Completeness >= 99.0%`, đối chiếu 3 nguồn sai số `<= 0.1%` (lệch polling `<= 15s`). |
| **Hiệu năng & Tài nguyên hệ thống** | `API Latency (p95) < 300 ms`; toàn stack tiêu thụ **`<= 1.5 GB RAM`** và **`<= 10% CPU`** ở trạng thái bình thường. |
| **An toàn & Bảo mật (`Security`)** | Kiểm tra tự động **`0` vi phạm** (không lộ `.env`, token, mật khẩu trong git history hoặc `evidence/`). |
