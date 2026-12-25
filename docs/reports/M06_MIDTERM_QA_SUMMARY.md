# Báo cáo Tổng hợp Kết quả Kiểm thử & Minh chứng Giữa kỳ (M06 — QA & Testing)

> **Trạng thái tài liệu:** `[Midterm Freeze | Main: 2f708e5 | 25/12/2026 | Thresholds Proposed]`
> Tài liệu này là bản chốt giữa kỳ tổng hợp toàn bộ kết quả thiết kế, tự động hóa kiểm thử, thực nghiệm E2E trên môi trường lab và danh mục vấn đề còn mở của vai trò **M06 (QA & Testing Engineer)** tại mốc nhánh `main` **`2f708e5`** (ngày **`25/12/2026`**), phục vụ hồ sơ đánh giá giữa kỳ (hạn nộp `26/12/2026`, báo cáo `30/12/2026`).

---

## 1. Thông tin chung & Phạm vi Kiểm thử Giữa kỳ

| Hạng mục | Thông tin xác nhận |
| :--- | :--- |
| **Dự án / Nhóm** | InfraWatch (N4.7) — HKDN UTH – VNPT NET |
| **Vai trò phụ trách** | M06 — QA & Testing Engineer (Nguyễn Hữu Phương, GitHub: `huuphw`) |
| **Mốc chốt mã nguồn** | Nhánh `main`, commit **`2f708e5`** (ngày `25/12/2026`, sau PR `#64` và PR `#65`) |
| **Tiến độ cổng kiểm soát** | Hoàn thành **`G1` (`W05 / IF-006`)**, **`G2` (`W06 / IF-012`)**, **`G3` (`W07 / IF-018`)**, và mốc đóng băng giữa kỳ **`G4` (`W08 / IF-024`)** |
| **Tài liệu chuẩn tham chiếu** | `InfraWatch - SRS.docx` v1.0 (`86 FR`, `22 NFR`, `15 BR`, `18 AC`) & `docs/api/api_contract_v1.md` (`API-001..API-043`) |
| **Ranh giới thực hiện** | Tài liệu đặc tả QA (`docs/`), kịch bản Chaos an toàn (`scripts/chaos/`), kiểm thử tự động (`tests/`), minh chứng (`evidence/` & gói ảnh chọn lọc `docs/reports/evidence/M06_W08_Midterm/`) |

### Tiến trình đóng góp của M06 đã hợp nhất vào `main` (`21` PRs: `#1` – `#65`)

| Giai đoạn | Pull Requests đã `MERGED` vào `main` | Đầu ra trọng tâm |
| :--- | :--- | :--- |
| **W01–W05 (`G1 / IF-006`)** | `#1`, `#4`, `#6`, `#7`, `#9`, `#10` | Chốt baseline `KPI_DEFINITIONS.md`, `TEST_PLAN.md`, `TRACEABILITY_MATRIX.md`, `TEST_CASES.md`, `ALERT_AND_INHIBITION_SPEC.md`; khởi tạo khung `pytest`; chuẩn hóa an toàn `scripts/chaos/*.sh` (`/var/tmp`, `--timeout`, `trap cleanup`). |
| **W06 (`G2 / IF-012`)** | `#14`, `#15`, `#18`, `#22`, `#23`, `#24` | Đồng bộ `41/41` kịch bản với `api_contract_v1.md` và PR `#16` (`15` alert rules cốt lõi + `INH-01..04`); xây dựng bộ kiểm thử tích hợp API (`environments`, `nodes/containers`, `alerts/incidents/webhook`), gói dữ liệu mẫu `tests/fixtures/` và `SMOKE_TEST_CHECKLIST.md`. |
| **W07 (`G3 / IF-018`)** | `#30`, `#33`, `#34`, `#40`, `#48` | Đồng bộ `16-hex fingerprint`, kiểm thử đa môi trường Cloud/DC (`test_multi_env_simulation.py`), mở rộng whitelist `service-down.sh` lên `7` container, kiểm thử `API-005/006/008/009`, CRUD `/api/v1/services` (`API-012..015`), đồng bộ `36` Alerting Rules + `INH-05..06` (PR `#42`); chạy nghiệm thu live `24 passed / 9 skipped / 0 failed`. |
| **W08 (`G4 / IF-024`, đến `25/12`)** | `#51`, `#53`, `#60`, `#65` *(merge `2f708e5`)* | Kiểm toán bảo mật `0` secrets; bổ sung `API-016/018` (`#51`), báo cáo giữa kỳ (`#53`), `API-019/020` & `API-021..024` + nhãn `cadvisor` (`#60`), `API-025` alert history & `API-026` webhook idempotency `X-Webhook-Token` (`#65`); nâng tổng bộ `pytest` lên **`44` tests** và nghiệm thu live **`37 passed / 7 skipped / 0 failed`** (`31.99s`). |

---

## 2. Độ phủ Yêu cầu & Hạ tầng Kiểm thử đã Hoàn thiện (`[Verified]` trên `main` `2f708e5`)

| Thành phần QA | Số lượng / Phạm vi | Tệp đại diện trên `main` (`2f708e5`) | Trạng thái xác minh |
| :--- | :--- | :--- | :--- |
| **Truy vết yêu cầu (`RTM`)** | `86 FR / 22 NFR / 15 BR / 18 AC` ánh xạ khép kín sang **`41/41` mã `TC-*`** | `docs/TRACEABILITY_MATRIX.md`, `docs/TEST_CASES.md` | Khớp `100%` (`41/41` mã duy nhất, sai khác `0`; **`32/32`** hàm `test_*` dẫn chiếu đều tồn tại). |
| **Bộ kiểm thử tự động `pytest`** | **`44` test cases** (`8` module trong `tests/integration/`, marker `smoke`, `rules`, `api`, bao phủ `API-001..026`) | `pytest.ini`, `tests/conftest.py`, `tests/integration/test_*.py`, `tests/fixtures/` | `py_compile` exit `0`; `pytest --collect-only -q` sạch **`44/44`** (`0` lỗi, `0` warning). |
| **Alerting, Recording & Inhibition Rules** | **`36` Alerting Rules** (`15` cốt lõi + `21` mô phỏng) + **`3` Recording Rules** + **`6` Inhibition Rules (`INH-01..06`)** | `docs/ALERT_AND_INHIBITION_SPEC.md`, `infrastructure/prometheus/rules/*.yml`, `infrastructure/alertmanager/alertmanager.yml.example` | Phân tách rõ `host_alerts.yml` (`10` alerts + `3` recording), `container_alerts.yml` (`3`), `blackbox_alerts.yml` (`2`), `simulation_alerts.yml` (`21`). |
| **Kịch bản Chaos & mô phỏng lỗi an toàn** | **`3` script Bash** trong `scripts/chaos/` (`high-cpu.sh`, `disk-usage.sh`, `service-down.sh` + `README.md`) & **`1` script PowerShell** Cloud/DC (`scripts/simulate-cloud-dc-fault.ps1`) | `scripts/chaos/*.sh`, `scripts/simulate-cloud-dc-fault.ps1` | Có `--timeout` và `trap cleanup EXIT INT TERM`; `disk-usage.sh` ghi tại `/var/tmp` (giữ trống `>= 1500 MB`, tránh `/tmp` `tmpfs 2.7 GB`); `service-down.sh` khóa whitelist `7` container. |
| **Kiểm toán bảo mật kho mã nguồn (`TC-SEC-01`)** | Rà soát `git ls-files` và mẫu regex token/private key trên nhánh `main` | `.env.example`, `backend/.env.example`, `frontend/.env.example` | **`0` tệp `.env` thật, `0` token/khóa bí mật bị commit** (chỉ có `3` tệp mẫu chứa placeholder). |

### Phân bổ chi tiết `44` test cases trong `tests/integration/`

| Module kiểm thử | Số test | Phạm vi chính |
| :--- | :---: | :--- |
| `test_smoke_monitoring.py` | `8` | Readiness Prometheus/Alertmanager, active targets `15s`, nhãn `cAdvisor`, `simulation-exporter`, `GET /health`, `15` core rules & `36` alerting rules. |
| `test_api_environments.py` | `4` | Cách ly `ON_PREM` (`local`/`dc`) & `CLOUD`, `PATCH /api/v1/environments/{id}` hoàn tác an toàn, lỗi `404`/`422`. |
| `test_api_nodes_containers.py` | `9` | `/monitoring/overview`, `/nodes` list/filter/grouped/subresources, `PATCH /nodes/{id}`, `/containers` list/detail + `latest_metrics`. |
| `test_api_services.py` | `3` | CRUD `API-012..015` trên bản ghi cô lập `qa-e2e-svc-<hex8>`, kiểm tra trùng lặp `409 CONFLICT` & validation `422`. |
| `test_api_monitoring_nodes.py` *(PR `#51`)* | `3` | Read-only `GET /api/v1/monitoring/nodes/{id}` (`API-016`) & `/range` (`API-018`): `DR-009` (`null` vs `0`), đối chiếu chéo PromQL (`±0.1%`), chuỗi UTC & trần `1.440` điểm, lỗi `404`/`422`. |
| `test_api_monitoring_containers.py` *(PR `#60`)* | `3` | Read-only `GET /api/v1/monitoring/containers/{id}` (`API-019`) & `/range` (`API-020`): `cpu`/`memory`, chuỗi UTC, dedup, `RANGE_TOO_LARGE` (`422`). |
| `test_api_alerts_incidents.py` *(mở rộng PR `#60`, `#65`)* | `11` | `API-021..024` (`/alerts`, `/groups`, `/summary`, `/{fingerprint}`), `API-025` (`/alerts/history` + 12 case `422`), `API-026` (webhook `X-Webhook-Token` idempotency `firing`/`resolved` + `401`/`422`), cùng `4` test `/incidents` (`BR-011`) tự skip an toàn. |
| `test_multi_env_simulation.py` | `3` | Nhãn PR `#42` & relabel động PR `#59` trên Prometheus/cAdvisor cho 4 container Cloud/DC & mapping sang Backend API. |
| **Tổng cộng** | **`44`** | *(Thu thập sạch `44/44`, không sử dụng class `Test*` gây cảnh báo.)* |

---

## 3. Tổng hợp Kết quả Thực nghiệm Live trên Lab (`[Verified]`)

### 3.1. Cấu hình máy chủ lab (`infrawatch-server` — VM cô lập qua VPN nội bộ)

| Thông số | Giá trị xác minh |
| :--- | :--- |
| **Hệ điều hành** | Ubuntu Server `26.04.1 LTS` (VMware Workstation Pro, chạy theo phiên hẹn trước) |
| **Tài nguyên phần cứng** | `4 vCPU`, **`5.2 GiB RAM`** (`4.0 GiB Swap`), phân vùng gốc `/` **`74 GB`** |
| **Cảnh báo hạ tầng lab** | `/tmp` là **`tmpfs 2.7 GB`** (nằm trên RAM) — mọi kiểm thử Disk bắt buộc dùng `/var/tmp` |
| **Phiên bản công cụ** | Docker Engine `29.10.0`, Docker Compose Plugin `5.0.x`, `stress-ng 0.20.01`, `jq 1.8.1` |
| **Ngăn xếp dịch vụ** | Prometheus `v2.52.0`, Alertmanager **`v0.28.1`** *(nâng từ `v0.27.0` ở PR `#62` để hỗ trợ header `X-Webhook-Token`)*, Node Exporter `v1.8.1`, cAdvisor `v0.61.1`, Blackbox Exporter `v0.25.0`, Grafana `10.4.2`, PostgreSQL `17`, FastAPI, React + Vite (Nginx) |

### 3.2. Tiến trình hạ tầng & mức tiêu thụ tài nguyên (`TC-INFRA-01`, `TC-PERF-02`)

| Mốc đo | Trạng thái Container & `RestartPolicy` | RAM Stack (MiB / GiB) | CPU Stack | Ghi chú |
| :--- | :--- | :--- | :--- | :--- |
| **27/11/2026** *(Baseline)* | `7/7` Up | `675.86 MiB` (`0.66 GiB`) | `1.71%` | Nền trước khi bổ sung DB, Backend và cụm mô phỏng. |
| **07/12/2026** *(W06)* | `7/7` `RestartPolicy=unless-stopped` | — | — | `smoke_rules_07-12.log`: `6/6 PASSED` (`0.79s`, `13` rules trước PR `#16`). |
| **14/12/2026** *(W07 đầu tuần)* | `6` containers monitoring Up (`:8000` chưa bật) | — | — | `w07_smoke_rules_api_14-12.log`: `5 passed / 15 failed` (`6.29s`; `5/5` monitoring & `15` rules pass; `15` API fail do tunnel `:8000` chưa mở dịch vụ). |
| **17/12/2026** *(Sau PR `#41`)* | `9/9` `RestartPolicy=unless-stopped` (`backend` & `postgres-1` healthy) | — | — | `live_api_smoke_17-12.log`: `16 passed / 10 skipped / 2 failed` (`8.98s`; `2` lỗi assertion `"container_name"` vs `"name"` đã sửa ở PR `#48`). |
| **18/12/2026** *(Chốt W07)* | `13/13` `RestartPolicy=unless-stopped`; **`12/13` Up** (`infrawatch-frontend` `Exited (0)`) | **`1,012.41 MiB` (`~0.99 GiB`)** *(riêng 4 sim: `95.31 MiB`)* | **`1.78%`** *(riêng 4 sim: `0.11%`)* | `w07_infra_18-12.log` (`2026-12-18T04:41:04Z`): `live_w07_final_18-12.log` đạt **`24 passed / 9 skipped / 0 failed`** (`18.06s`). |
| **22/12/2026** *(W08 giữa tuần)* | **`13/13` Up** (đã bật `infrawatch-frontend` + Nginx proxy PR `#55`) | — | — | `live_w08_e2e_22-12.log`: **`28 passed / 8 skipped / 0 failed`** (`17.88s`, mở khóa `/monitoring/overview` & 3 test `API-016/018`); `36/36` rules `0 Firing`. |
| **25/12/2026** *(Chốt Giữa kỳ W08)* | **`13/13` Up** (Alertmanager **`v0.28.1`**, Backend PR `#62`, Frontend PR `#61/#63/#64`) | **`1,014.92 MiB` (`~0.99 GiB`)** *(riêng 4 sim: **`111.54 MiB`**)* | **`2.42%`** *(riêng 4 sim: **`0.12%`**)* | `w08_final_25-12.log` (`2026-12-25T04:54:27Z`): **`live_w08_final_25-12.log`** đạt **`37 passed / 7 skipped / 0 failed`** (`31.99s`). |

*Chi tiết footprint đủ **`13/13` containers** ngày **`25/12/2026`** (`w08_final_25-12.log`):* `prometheus` (`256 MiB` / `0.05%`), `grafana` (`214.5 MiB` / `0.09%`), `cadvisor` (`177.7 MiB` / `1.63%`), `postgres-1` (`97.54 MiB` / `0.00%`), `backend` (`70.41 MiB` / `0.15%`), `cloud-instance-02` (`34.14 MiB` / `0.08%`), `blackbox-exporter` (`33.09 MiB` / `0.30%`), `dc-node-02` (`29.52 MiB` / `0.01%`), `node-exporter` (`26.67 MiB` / `0.00%`), `dc-node-01` (`25.15 MiB` / `0.02%`), `alertmanager` (`22.95 MiB` / `0.08%`), `cloud-instance-01` (`22.73 MiB` / `0.01%`), `frontend` (`4.523 MiB` / `0.00%`). *(Tổng: **`1,014.92 MiB` RAM**, **`2.42%` CPU** — vẫn còn dư địa `~521 MiB` dưới ngưỡng đề xuất `1.5 GB`.)*

### 3.3. Kết quả kiểm thử tự động `pytest` live chốt ngày `25/12/2026` (`live_w08_final_25-12.log`)

*(Chạy đủ **`44` tests** qua SSH tunnel sau khi cập nhật `main` `2f708e5` và cấu hình `WEBHOOK_TOKEN`: đạt **`37 passed, 7 skipped, 0 failed` trong `31.99s`**, tiến bộ rõ rệt qua các mốc `18/12: 24/9/0` → `22/12: 28/8/0` → **`25/12: 37/7/0`**.)*

| Module | `PASSED` | `SKIPPED` | `FAILED` | Ghi chú kết quả |
| :--- | :---: | :---: | :---: | :--- |
| `test_smoke_monitoring.py` | `8` | `0` | `0` | Đạt `100%`: targets `15s`, `cAdvisor`, `simulation-exporter`, `/health`, `15` core + `36` alerting rules. |
| `test_api_environments.py` | `4` | `0` | `0` | Cách ly `ON_PREM`/`CLOUD` và `PATCH` hoàn tác sạch. |
| `test_api_nodes_containers.py` | `8` | `1` | `0` | Pass `/monitoring/overview`, `/nodes`, `/containers`; chỉ còn skip `PATCH /nodes/{id}` (`API-043`). |
| `test_api_services.py` | `3` | `0` | `0` | Đạt `100%` luồng CRUD `API-012..015` trên bản ghi cô lập. |
| `test_api_monitoring_nodes.py` | `3` | `0` | `0` | Pass trọn `API-016` & `API-018` (đối chiếu chéo PromQL `±0.1%`, `DR-009`, chuỗi UTC). |
| `test_api_monitoring_containers.py` | `3` | `0` | `0` | Pass trọn `API-019` & `API-020` (instant & range container metrics, `RANGE_TOO_LARGE`). |
| `test_api_alerts_incidents.py` | `7` | `4` | `0` | Pass trọn **`API-021..026`** (gồm `API-025` alert history, `API-026` webhook ingestion idempotency vào bảng `alert_history` và negative validation `401`/`422`); skip `4` test `/incidents`. |
| `test_multi_env_simulation.py` | `1` | `2` | `0` | Pass cô lập & truyền nhãn PR `#42`/`#59` qua Prometheus/`cAdvisor v0.61.1`; skip `2` test mapping chờ seed DB. |
| **Tổng cộng (`44` items)** | **`37`** | **`7`** | **`0`** | **`0` lỗi hồi quy; `7` skip đúng do điểm chặn liên module.** |

### 3.4. Xác minh tích hợp đầu-cuối ngày `25/12/2026` (`w08_final_25-12.log` & ảnh UI/Prometheus)

| Hạng mục kiểm chứng | Kết quả thực tế ngày `25/12/2026` | Trạng thái |
| :--- | :--- | :---: |
| **Alertmanager `v0.28.1` & `X-Webhook-Token`** | Log khởi động xác nhận `version=0.28.1`, nạp `/tmp/alertmanager.yml` sạch, `gossip settled`; `PROMETHEUS_URL=http://prometheus:9090`, `ALERTMANAGER_URL=http://alertmanager:9093`, `WEBHOOK_TOKEN=SET (len=64)`. | ✅ Đạt |
| **Kết nối nội bộ `Backend -> Prom / AM`** | `Prom: HTTP 200`, `AM: HTTP 200`. | ✅ Đạt |
| **`GET /api/v1/monitoring/overview` (qua Nginx `:3000`)** | `data_sources`: `postgresql` **`UP` (`99ms`)**, `prometheus` **`UP` (`71ms`)**, `alertmanager` **`UP` (`66ms`)**, **`warnings: []`**. | ✅ Đạt |
| **`GET /api/v1/alerts` & `/alerts/history` (qua Nginx `:3000`)** | `/alerts` → **`HTTP 200` (`11.3 ms`)**; `/alerts/history` → **`HTTP 200` (`8.0 ms`)**. | ✅ Đạt |
| **React Dashboard `#/services` (DevTools Network)** | **`27/27` Fetch/XHR `200 OK`** (`80–389 ms`, `0` lỗi CORS/404/5xx; `8/8` dịch vụ seed hiển thị `UNKNOWN` đúng `DR-009`). | ✅ Đạt |
| **Prometheus Alerts UI (`:9090/alerts`)** | **`Inactive 36 / Pending 0 / Firing 0`** (`2026-12-25_05_prometheus_36alerts_0firing.png`). | ✅ Đạt |

*(Kiểm chứng bổ sung `live_w08_webhook_25-12.log`: khi không truyền biến môi trường `WEBHOOK_TOKEN`, cả 2 test webhook tự `SKIP` an toàn do `401` guard — không gây fail giả.)*

### 3.5. Thử nghiệm dừng / phục hồi đơn lẻ Cloud & DC (`w07_cloud_dc_fault_18-12.log`)

| Kịch bản | Container mục tiêu | Alert kích hoạt (`env`) | `T0` (UTC) | `T1` / `activeAt` (UTC) | `MTTD` | `T_stop` (UTC) | `T3` (UTC) | `KPI-004` (`T3 - T_stop`) |
| :--- | :--- | :--- | :--- | :--- | :---: | :--- | :--- | :---: |
| **`TC-CLOUD-02`** | `infrawatch-cloud-instance-01` | `CloudSimulationServiceDown` (`cloud`) | `04:52:08Z` | `04:52:53Z`<br>*(`activeAt: 04:52:22.397905241Z`)* | **`45s`** | `04:52:53Z` | `04:53:08Z` | **`15s`** |
| **`TC-DC-02`** | `infrawatch-dc-node-01` | `DCSimulationServiceDown` (`dc`) | `04:53:18Z` | `04:54:08Z`<br>*(`activeAt: 04:53:37.397905241Z`)* | **`50s`** | `04:54:08Z` | `04:54:24Z` | **`16s`** |

- **Tính cô lập & phục hồi:** Danh sách `ALL_FIRING` trong cả hai lượt chỉ ghi nhận duy nhất cảnh báo mô phỏng mục tiêu (cùng cảnh báo nền sẵn có `ServiceEndpointDown:infrawatch-frontend` do container này tắt từ trước ngày `22/12`). **Không** bắn nhầm `ContainerDown`, **không** ảnh hưởng các node còn lại (`cloud-instance-02`, `dc-node-02`), và cả 2 container quay lại trạng thái `(healthy)` sau phục hồi.

---

## 4. Trạng thái Chỉ số KPI & Giải trình Toán học (`Config-Aware` & `CON-007`)

| Chỉ số KPI | Ngưỡng đề xuất (`[Proposed]` — `CON-007`) | Kết quả đo hiện tại (`[Verified - Single Run]`) | Cỡ mẫu / Nguồn | Trạng thái |
| :--- | :--- | :--- | :--- | :--- |
| **`KPI-001` MTTD (`T1 - T0`)** — nhóm tức thời (`for: 30s`) | `< 60 giây` | `45s` (Cloud), `50s` (DC) | `n = 1`/môi trường (`w07_cloud_dc_fault_18-12.log`) | Đạt tạm thời (cần đo lặp `5–10` lần) |
| **`KPI-002` Alert Delivery (`T2 - T1`)** | `< 15 giây` | *Chưa đo* | Chờ đo thực tế kênh Telegram (`T2`) | Mở |
| **`KPI-003` E2E Latency (`T2 - T0`)** | `< 75 giây` | *Chưa đo* | Chờ đo thực tế kênh Telegram (`T2`) | Mở |
| **`KPI-004` Recovery Detection Time (`T3 - T_stop`)** | `< 90 giây` | **`15s`** (Cloud), **`16s`** (DC) *(xác nhận Prometheus `RESOLVED`, chưa tính Telegram)* | `n = 1`/môi trường (`w07_cloud_dc_fault_18-12.log`) | Đạt tạm thời *(chưa gồm `T3` Telegram)* |
| **`KPI-005` Incident Duration (`T3 - T0`)** | *Theo dõi vận hành* | *Tách biệt khỏi `KPI-004`* (phụ thuộc thời lượng sự cố & thao tác đóng ticket thủ công `BR-011`) | Chờ mở `/incidents` (`W11`) | Mở |
| **Resource Footprint (RAM)** | `<= 1.5 GB` (`1,536 MiB`) | **`1,014.92 MiB` (`~0.99 GiB`, `13/13` container Up)** | `n = 1` (`w08_final_25-12.log`) | Đạt tạm thời (dư địa `~521 MiB`) |
| **Resource Footprint (CPU)** | `<= 10%` | **`2.42%` (`13/13` container Up)** | `n = 1` (`w08_final_25-12.log`) | Đạt tạm thời |
| **Alert Quality (`Precision` / `Recall` / `FPR`)** | `>= 95%` / `100%` / `<= 5%` | *Chưa đo* | Kế hoạch `W10` (`TC-CHAOS-01..05`) | Mở |
| **API Latency (`p95`)** | `< 300 ms` | *Chưa đo tải* *(tham chiếu đơn lẻ `25/12`: `/alerts` `11.3ms`, `/alerts/history` `8.0ms`, UI Fetch `80–389ms`)* | Kế hoạch `W13–W14` (`TC-PERF-01`) | Mở |
| **Scrape Success Rate (Soak `2h–4h`)** | `>= 99.5%` | *Chưa đo* | Phiên `>= 480` mẫu (`TC-PERF-03`) | Mở |

### Giải trình nguyên tắc đo độ trễ theo cấu hình (`Config-Aware`) & `CON-007`

Theo `docs/KPI_DEFINITIONS.md` và `docs/ALERT_AND_INHIBITION_SPEC.md`, độ trễ phát hiện lý thuyết tuân theo công thức:

$$T_{\text{total}} \approx T_{\text{window\_cross}} + \text{scrape\_interval}\ (15\text{s}) + \text{evaluation\_interval}\ (15\text{s}) + \text{for}$$

- **`19/21` rule mô phỏng tức thời/workload (`for: 30s`):** Cho độ trễ kỳ vọng **`<= 60s`** (phù hợp thực nghiệm `45s` và `50s`).
- **`2/21` rule CPU container mô phỏng (`CloudSimulationContainerHighCpu`, `DCSimulationContainerHighCpu`):** Dùng cửa sổ trượt `rate[2m] + for: 30s`, độ trễ tối đa **`<= 180s`**, khớp thời lượng mặc định **`210s`** của `scripts/simulate-cloud-dc-fault.ps1`.
- **Nhóm Host CPU / Network phân tầng:** `HostHighCpuUsageCritical` (`rate[2m] + 30s`), `HostHighCpuUsageWarning` (`rate[3m] + 60s`), `HostHighNetworkUsage` (`rate[5m] + 120s`) lọc nhiễu `Short CPU Spike` (`TC-CHAOS-04`).
- **Tách bạch `KPI-004` vs `KPI-005`:** `KPI-004` (`Recovery Detection Time = T3 - T_stop`) chỉ đo độ trễ hệ thống phát hiện và xác nhận phục hồi kỹ thuật; `KPI-005` (`Incident Duration = T3 - T0`) là tổng thời gian từ lúc bắt đầu sự cố tới lúc kết thúc — không được gộp chung.
- **Cam kết `CON-007`:** Toàn bộ ngưỡng mục tiêu giữ nguyên nhãn **`[Proposed]`**. QA chỉ đề xuất khóa chính thức sau khi hoàn thành đo lặp **`5–10` lần** mỗi kịch bản (ưu tiên chạy sớm trong `W10–W13` trước kỳ nghỉ Tết `W14–W15`) và được PM/Mentor VNPT NET phê duyệt.

---

## 5. Danh mục `Known Issues / Remaining Gaps` (tại `main` `2f708e5` cho `W09–W16`)

*(Các điểm chặn từ báo cáo `22/12` gồm `/monitoring/overview`, `API-019..026`, `infrawatch-frontend` Nginx proxy, `Alertmanager v0.28.1` + `X-Webhook-Token` đều **đã được giải quyết và xác minh live ngày `25/12`**.)*

### 5.1. Đúng `7` test còn `SKIP` (do điểm chặn liên module)

| Nhóm bị chặn | Số test | Test case cụ thể | Nguyên nhân gốc trên `main` (`2f708e5`) |
| :--- | :---: | :--- | :--- |
| **`/api/v1/incidents`** | **`4`** | `test_alertmanager_webhook_creates_and_deduplicates_incident`, `test_incident_lifecycle_and_history_timeline`, `test_alert_resolved_webhook_does_not_auto_close_incident`, `test_incidents_negative_validation` | `backend/app/api/v1/router.py` chưa mount router `/incidents` (dù `API-026` đã ghi `alert_history` và cập nhật `impact_stopped_at` theo `BR-011`). |
| **`PATCH /api/v1/nodes/{id}`** | **`1`** | `test_api_43_patch_node_metadata_and_negative_cases` | `backend/app/api/v1/endpoints/nodes.py` mới có `6` route `GET`, chưa mở `PATCH` (`API-043`). |
| **Seed 4 node Cloud/DC trong PostgreSQL** | **`2`** | `test_simulation_prometheus_to_backend_label_metadata_mapping`, `test_simulation_environment_filtering_and_node_isolation` | Các script seed hiện có chưa seed đúng `4` `node_id` mô phỏng (`cloud-instance-01..02`, `dc-node-01..02`). |
| **Tổng `SKIP`** | **`7`** | — | **`0` lỗi hồi quy; tự động chuyển `PASS` khi M05/M02 mở khóa.** |

### 5.2. Các khoảng trống còn mở giai đoạn `W09–W16`

1. **`8/8` dịch vụ seed trên UI `#/services` hiển thị `UNKNOWN` (`DR-009`):** Kết quả đúng theo thiết kế trung thực dữ liệu (`DR-009`, không thay bằng dữ liệu giả), do các bản ghi dịch vụ seed trong DB chưa được ánh xạ tới probe Blackbox/telemetry thực tế. Cần M03/M05 đồng bộ mapping endpoint probe trước các bài kiểm thử đối chiếu 3 nguồn (`W12 / IF-048`).
2. **Chưa đo lặp `5–10` lần và chưa có log `T2`/`T3` qua kênh Telegram:** Cần thực hiện đo lặp `5–10` lần kèm ảnh/timestamp Telegram thực tế để chốt `KPI-002` (`Alert Delivery`), `KPI-003` (`E2E`), `Precision/Recall/FPR` và xét bỏ nhãn `[Proposed]` (`CON-007`).
3. **Rủi ro tài nguyên ở chế độ `memory-container` (M03):** `scripts/simulate-cloud-dc-fault.ps1` cấp phát `205 MiB` trong container có `mem_limit: 256m` (cộng nền `~23–34 MiB` rất sát trần cgroup OOM). Bắt buộc tiếp tục ép tải tuần tự tối đa `1` container/lượt khi diễn tập.

---

## 6. Minh chứng Giữa kỳ (5 Ảnh Chọn lọc) & Kế hoạch Giai đoạn 2 (`W09–W18`)

### 6.1. Bộ `5` ảnh minh chứng đại diện sạch IP (`docs/reports/evidence/M06_W08_Midterm/`)

1. **`13/13` containers `Up` & resource footprint (`1,014.92 MiB` RAM / `2.42%` CPU — `25/12/2026`):**

   ![13/13 Containers & Footprint 25/12](evidence/M06_W08_Midterm/01_13containers_footprint_25-12.png)

2. **Alertmanager `v0.28.1` (`X-Webhook-Token`), `/monitoring/overview` (`UP/UP/UP`, `warnings: []`), `/alerts` & `/alerts/history` `200 OK` (`25/12/2026`):**

   ![Alertmanager v0.28.1 & Overview 200 OK 25/12](evidence/M06_W08_Midterm/02_alertmanager_overview_200ok_25-12.png)

3. **Kết quả `pytest` live đủ `44` tests — `37 passed, 7 skipped, 0 failed` (`31.99s` — `25/12/2026`):**

   ![Pytest Live 44 Tests - 37 Passed, 7 Skipped 25/12](evidence/M06_W08_Midterm/03_pytest_live_44tests_37passed_25-12.png)

4. **React Services Dashboard (`localhost:3000/#/services`) — `27/27` Fetch/XHR `200 OK` (`80–389 ms`), `8/8` dịch vụ `UNKNOWN` theo `DR-009` (`25/12/2026`):**

   ![React Services Dashboard 27/27 Requests 200 OK 25/12](evidence/M06_W08_Midterm/04_frontend_services_200ok_25-12.png)

5. **Thử nghiệm dừng / phục hồi đơn lẻ Cloud & DC (`TC-CLOUD-02`: `MTTD 45s / KPI-004 15s`; `TC-DC-02`: `MTTD 50s / KPI-004 16s` — `18/12/2026`):**

   ![Cloud & DC Fault Recovery MTTD/MTTR 18/12](evidence/M06_W08_Midterm/05_cloud_dc_fault_mttd_mttr_18-12.png)

### 6.2. Kho minh chứng đầy đủ cục bộ (`evidence/` — Git-ignored)

- **`evidence/test-results/` (`10` tệp log):** `smoke_rules_07-12.log`, `w07_smoke_rules_api_14-12.log`, `live_api_smoke_17-12.log`, `live_w07_final_18-12.log`, `w07_infra_18-12.log`, `w07_cloud_dc_fault_18-12.log`, `live_w08_e2e_22-12.log`, `live_w08_webhook_25-12.log`, `w08_final_25-12.log`, `live_w08_final_25-12.log`.
- **`evidence/screenshots/` (`21` ảnh PNG/JPG):** lưu toàn bộ ảnh từ Baseline (`26–27/11`), W06 (`07/12`), W07 (`14–18/12`), W08 (`22/12` & `25/12` gồm `2026-12-25_01..05`). *(Chỉ đưa `5` ảnh đại diện sạch IP ở Mục 6.1 lên Git trong `docs/reports/evidence/M06_W08_Midterm/`.)*

### 6.3. Kế hoạch Kiểm thử Giai đoạn 2 (`W09–W18`)

| Giai đoạn | Mã Task / Cổng | Trọng tâm thực thi của M06 |
| :--- | :--- | :--- |
| **W09** *(cuối tháng 12)* | `IF-030` (`G5`) | Rehearsal Midterm Demo theo khung 3 bước với M03 & `SMOKE_TEST_CHECKLIST.md`; mở khóa `7` test `SKIP` còn lại khi M05/M02 hoàn tất `/incidents`, `PATCH /nodes/{id}` và seed 4 node Cloud/DC. |
| **W10–W13** *(trước nghỉ Tết)* | `IF-036`, `IF-042` (`G6`), `IF-048`, `IF-054` (`G7`) | Kiểm thử biên (`Short Spike 20s`, `Alert Flapping`), `6` cặp ức chế `INH-01..06`, vòng đời Incident (`BR-011`) & ánh xạ probe thực tế cho `#/services` / đối chiếu 3 nguồn (`<= 0.1%`, polling `<= 15s`); **ưu tiên đo lặp KPI `5–10` lần** (gồm Telegram `T2`/`T3`) và chạy sớm `TC-PERF-01..03` trước kỳ nghỉ Tết `31/01–13/02/2027`. |
| **W14–W15** *(dự phòng nghỉ Tết)* | `IF-060` (`G8`), `IF-066` (`G9`) | Thực hiện phiên đo ổn định **`2h–4h`** (`>= 480` mẫu scrape chu kỳ `15s`, thay cho soak `24h–48h` do VM lab chạy theo phiên); hoàn tất regression, kiểm thử `backup/restore` và đóng toàn bộ defect bằng minh chứng. |
| **W16–W18** *(đóng gói & bảo vệ)* | `IF-072` (`G10`), `IF-078` (`G11`), `IF-084` (`G12`) | Đóng gói bộ hồ sơ QA v1.0 (`Test Report`, `RTM` điền kết quả thực tế, `KPI Report` đã duyệt bỏ nhãn `[Proposed]`, `evidence/` đủ 4 thành phần, `Known Limitations` mô phỏng Cloud/DC trên 1 VM), chốt `0` blocker và bảo vệ cuối kỳ. |
