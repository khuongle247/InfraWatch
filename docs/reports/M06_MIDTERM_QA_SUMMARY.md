# Báo cáo Tổng hợp Kết quả Kiểm thử & Minh chứng Giữa kỳ (M06 — QA & Testing)

> **Trạng thái tài liệu:** `[Midterm Snapshot | Main: 03fb1e4 | Thresholds Proposed]`
> Tài liệu này tổng hợp toàn bộ kết quả thiết kế, tự động hóa kiểm thử, thực nghiệm trên môi trường lab và danh mục vấn đề tích hợp của vai trò **M06 (QA & Testing Engineer)** tính đến mốc nhánh `main` **`03fb1e4`** (ngày `22/12/2026`), phục vụ hồ sơ báo cáo giữa kỳ (hạn nộp `26/12/2026`, báo cáo `30/12/2026`).

---

## 1. Thông tin chung & Phạm vi Kiểm thử Giữa kỳ

| Hạng mục | Thông tin xác nhận |
| :--- | :--- |
| **Dự án / Nhóm** | InfraWatch (N4.7) — HKDN UTH – VNPT NET |
| **Vai trò phụ trách** | M06 — QA & Testing Engineer (Nguyễn Hữu Phương, GitHub: `huuphw`) |
| **Mốc chốt mã nguồn** | Nhánh `main`, commit **`03fb1e4`** (ngày `22/12/2026`, sau PR `#51`) |
| **Tiến độ cổng kiểm soát** | Hoàn thành **`G1` (`W05 / IF-006`)**, **`G2` (`W06 / IF-012`)**, **`G3` (`W07 / IF-018`)**; đang thực thi **`G4` (`W08 / IF-024`)** |
| **Tài liệu chuẩn tham chiếu** | `InfraWatch - SRS.docx` v1.0 (`86 FR`, `22 NFR`, `15 BR`, `18 AC`) & `docs/api/api_contract_v1.md` (`API-001..API-043`) |
| **Ranh giới thực hiện** | Tài liệu đặc tả QA (`docs/`), kịch bản Chaos an toàn (`scripts/chaos/`), kiểm thử tự động (`tests/`), minh chứng (`evidence/`) |

### Tiến trình đóng góp của M06 đã hợp nhất vào `main` (`18` PRs: `#1` – `#51`)

| Giai đoạn | Pull Requests đã `MERGED` vào `main` | Đầu ra trọng tâm |
| :--- | :--- | :--- |
| **W01–W05 (`G1 / IF-006`)** | `#1`, `#4`, `#6`, `#7`, `#9`, `#10` | Chốt baseline `KPI_DEFINITIONS.md`, `TEST_PLAN.md`, `TRACEABILITY_MATRIX.md`, `TEST_CASES.md`, `ALERT_AND_INHIBITION_SPEC.md`; khởi tạo khung `pytest`; chuẩn hóa an toàn `scripts/chaos/*.sh` (`/var/tmp`, `--timeout`, `trap cleanup`). |
| **W06 (`G2 / IF-012`)** | `#14`, `#15`, `#18`, `#22`, `#23`, `#24` | Đồng bộ `41/41` kịch bản với `api_contract_v1.md` và PR `#16` (`15` alert rules cốt lõi + `INH-01..04`); xây dựng bộ kiểm thử tích hợp API (`environments`, `nodes/containers`, `alerts/incidents/webhook`), gói dữ liệu mẫu `tests/fixtures/` và `SMOKE_TEST_CHECKLIST.md`. |
| **W07 (`G3 / IF-018`)** | `#30`, `#33`, `#34`, `#40`, `#48` | Đồng bộ `16-hex fingerprint`, kiểm thử đa môi trường Cloud/DC (`test_multi_env_simulation.py`), mở rộng whitelist `service-down.sh` lên `7` container, kiểm thử `API-005/006/008/009`, CRUD `/api/v1/services` (`API-012..015`), đồng bộ `36` Alerting Rules + `INH-05..06` (PR `#42`); chạy nghiệm thu live `24 passed / 9 skipped / 0 failed`. |
| **W08 (`G4 / IF-024`, đến `22/12`)** | `#51` *(merge `03fb1e4`)* | Kiểm toán bảo mật `main`, bổ sung `tests/integration/test_api_monitoring_nodes.py` (`3` test read-only cho `API-016` và `API-018` từ PR `#49`), đồng bộ `docs/TRACEABILITY_MATRIX.md` (nâng tổng bộ `pytest` lên **`36`** tests collected). |

---

## 2. Độ phủ Yêu cầu & Hạ tầng Kiểm thử đã Hoàn thiện (`[Verified]` trên `main`)

| Thành phần QA | Số lượng / Phạm vi | Tệp đại diện trên `main` (`03fb1e4`) | Trạng thái xác minh |
| :--- | :--- | :--- | :--- |
| **Truy vết yêu cầu (`RTM`)** | `86 FR / 22 NFR / 15 BR / 18 AC` ánh xạ khép kín sang **`41/41` mã `TC-*`** | `docs/TRACEABILITY_MATRIX.md`, `docs/TEST_CASES.md` | Khớp `100%` (`41/41` mã duy nhất, sai khác `0`; `23/23` hàm `test_*` dẫn chiếu đều tồn tại). |
| **Bộ kiểm thử tự động `pytest`** | **`36` test cases** (`7` module trong `tests/integration/`, marker `smoke`, `rules`, `api`) | `pytest.ini`, `tests/conftest.py`, `tests/integration/test_*.py`, `tests/fixtures/` | `py_compile` exit `0` (`12` tệp); `pytest --collect-only -v` sạch `36/36` (`0` lỗi, `0` warning). |
| **Alerting, Recording & Inhibition Rules** | **`36` Alerting Rules** (`15` cốt lõi + `21` mô phỏng) + **`3` Recording Rules** + **`6` Inhibition Rules (`INH-01..06`)** | `docs/ALERT_AND_INHIBITION_SPEC.md`, `infrastructure/prometheus/rules/*.yml`, `infrastructure/alertmanager/alertmanager.yml.example` | Phân tách rõ `host_alerts.yml` (`10` alerts + `3` recording), `container_alerts.yml` (`3`), `blackbox_alerts.yml` (`2`), `simulation_alerts.yml` (`21`). |
| **Kịch bản Chaos & mô phỏng lỗi an toàn** | **`3` script Bash** trong `scripts/chaos/` (`high-cpu.sh`, `disk-usage.sh`, `service-down.sh` + `README.md`) & **`1` script PowerShell** Cloud/DC (`scripts/simulate-cloud-dc-fault.ps1`) | `scripts/chaos/*.sh`, `scripts/simulate-cloud-dc-fault.ps1` | Có `--timeout` và `trap cleanup EXIT INT TERM`; `disk-usage.sh` ghi tại `/var/tmp` (giữ trống `>= 1500 MB`, tránh `/tmp` `tmpfs 2.7 GB`); `service-down.sh` khóa whitelist `7` container. |
| **Kiểm toán bảo mật kho mã nguồn (`TC-SEC-01`)** | Rà soát `git ls-files` và mẫu regex token/private key trên nhánh `main` (`ed4768b` / `03fb1e4`) | `.env.example`, `backend/.env.example`, `frontend/.env.example` | **`0` tệp `.env` thật, `0` token/khóa bí mật bị commit** (chỉ có `3` tệp mẫu chứa placeholder). |

### Phân bổ chi tiết `36` test cases trong `tests/integration/`

| Module kiểm thử | Số test | Phạm vi chính |
| :--- | :---: | :--- |
| `test_smoke_monitoring.py` | `8` | Readiness Prometheus/Alertmanager, active targets `15s`, nhãn `cAdvisor`, `simulation-exporter`, `GET /health`, `15` core rules & `36` alerting rules. |
| `test_api_environments.py` | `4` | Cách ly `ON_PREM` (`local`/`dc`) & `CLOUD`, `PATCH /api/v1/environments/{id}` hoàn tác an toàn, lỗi `404`/`422`. |
| `test_api_nodes_containers.py` | `9` | `/monitoring/overview`, `/nodes` list/filter/grouped/subresources, `PATCH /nodes/{id}`, `/containers` list/detail + `latest_metrics`. |
| `test_api_services.py` | `3` | CRUD `API-012..015` trên bản ghi cô lập `qa-e2e-svc-<hex8>`, kiểm tra trùng lặp `409 CONFLICT` & validation `422`. |
| `test_api_monitoring_nodes.py` *(mới — PR `#51`)* | `3` | Read-only `GET /api/v1/monitoring/nodes/{id}` (`API-016`) & `/range` (`API-018`): `DR-009` (`null` vs `0`), đối chiếu chéo PromQL (`±0.1%`), chuỗi UTC & trần `1.440` điểm, lỗi `404`/`422`. |
| `test_api_alerts_incidents.py` | `6` | `/alerts`, webhook deduplication, vòng đời Incident & `BR-011`, `401` token guard & negative validation. |
| `test_multi_env_simulation.py` | `3` | Nhãn PR `#42` trên Prometheus/cAdvisor cho 4 container Cloud/DC & mapping sang Backend API. |
| **Tổng cộng** | **`36`** | *(Tất cả đều thu thập sạch, không sử dụng class `Test*` gây cảnh báo.)* |

---

## 3. Tổng hợp Kết quả Thực nghiệm Live trên Lab (`[Verified]`)

### 3.1. Cấu hình máy chủ lab (`infrawatch-server` — VM cô lập qua VPN nội bộ)

| Thông số | Giá trị xác minh |
| :--- | :--- |
| **Hệ điều hành** | Ubuntu Server `26.04.1 LTS` (VMware Workstation Pro, chạy theo phiên hẹn trước) |
| **Tài nguyên phần cứng** | `4 vCPU`, **`5.2 GiB RAM`** (`4.0 GiB Swap`), phân vùng gốc `/` **`74 GB`** |
| **Cảnh báo hạ tầng lab** | `/tmp` là **`tmpfs 2.7 GB`** (nằm trên RAM) — mọi kiểm thử Disk bắt buộc dùng `/var/tmp` |
| **Phiên bản công cụ** | Docker Engine `29.10.0`, Docker Compose Plugin `5.0.x`, `stress-ng 0.20.01`, `jq 1.8.1` |
| **Ngăn xếp dịch vụ** | Prometheus `v2.52.0`, Alertmanager `v0.27.0`, Node Exporter `v1.8.1`, cAdvisor `v0.61.1`, Blackbox Exporter `v0.25.0`, Grafana `10.4.2`, PostgreSQL `17`, FastAPI, React + Vite |

### 3.2. Tiến trình hạ tầng & mức tiêu thụ tài nguyên (`TC-INFRA-01`, `TC-PERF-02`)

| Mốc đo | Trạng thái Container & `RestartPolicy` | RAM Stack (MiB / GiB) | CPU Stack | Ghi chú |
| :--- | :--- | :--- | :--- | :--- |
| **27/11/2026** *(Baseline)* | `7/7` Up | `675.86 MiB` (`0.66 GiB`) | `1.71%` | Nền trước khi bổ sung DB, Backend và cụm mô phỏng. |
| **07/12/2026** *(W06)* | `7/7` `RestartPolicy=unless-stopped` | — | — | `smoke_rules_07-12.log`: `6/6 PASSED` (`0.79s`, `13` rules trước PR `#16`). |
| **14/12/2026** *(W07 đầu tuần)* | `6` containers monitoring Up (`:8000` chưa bật) | — | — | `w07_smoke_rules_api_14-12.log`: `5 passed / 15 failed` (`6.29s`; `5/5` monitoring & `15` rules pass; `15` API fail do tunnel `:8000` chưa mở dịch vụ). |
| **17/12/2026** *(Sau PR `#41`)* | `9/9` `RestartPolicy=unless-stopped` (`backend` & `postgres-1` healthy) | — | — | `live_api_smoke_17-12.log`: `16 passed / 10 skipped / 2 failed` (`8.98s`; `2` lỗi assertion `"container_name"` vs `"name"` đã sửa ở PR `#48`). |
| **18/12/2026** *(Chốt W07)* | **`13/13` `RestartPolicy=unless-stopped`**; **`12/13` Up** (`infrawatch-frontend` `Exited (0)`) | **`1,012.41 MiB` (`~0.99 GiB`)** *(riêng 4 container Cloud/DC: **`95.31 MiB`**)* | **`1.78%`** *(riêng 4 container Cloud/DC: **`0.11%`**)* | `w07_infra_18-12.log` (`2026-12-18T04:41:04Z`): VM dùng `1.2 GiB / 5.2 GiB`, còn trống **`4.0 GiB`**, `Swap = 0B`. |

*Chi tiết RAM/CPU nổi bật ngày `18/12/2026` (`12` container đang chạy):* `grafana` (`216 MiB` / `0.03%`), `prometheus` (`215.2 MiB` / `0.06%`), `cadvisor` (`170.3 MiB` / `1.13%`), `backend` (`123.4 MiB` / `0.15%`), `postgres-1` (`80.44 MiB` / `0.01%`), `alertmanager` (`53.82 MiB` / `0.09%`), `blackbox-exporter` (`32.55 MiB` / `0.20%`), `dc-node-02` (`28.34 MiB` / `0.01%`), `cloud-instance-01` (`25.48 MiB` / `0.08%`), `node-exporter` (`25.39 MiB` / `0.00%`), `cloud-instance-02` (`20.93 MiB` / `0.01%`), `dc-node-01` (`20.56 MiB` / `0.01%`).

### 3.3. Kết quả kiểm thử tự động `pytest` ngày `18/12/2026` (`live_w07_final_18-12.log`)

*(Chạy trước khi bổ sung `3` test mới ở PR `#51`; kết quả **`24 passed, 9 skipped, 0 failed` trong `18.06s`**.)*

| Module | `PASSED` | `SKIPPED` | `FAILED` | Ghi chú kết quả |
| :--- | :---: | :---: | :---: | :--- |
| `test_smoke_monitoring.py` | `8` | `0` | `0` | Đạt `100%`: targets `15s`, `cAdvisor`, `simulation-exporter`, `/health`, `15` core + `36` alerting rules. |
| `test_api_environments.py` | `4` | `0` | `0` | Cách ly `ON_PREM`/`CLOUD` và `PATCH` hoàn tác sạch. |
| `test_api_nodes_containers.py` | `7` | `2` | `0` | Đã pass cả `2` test sửa tên trường `"name"` từ `17/12`; skip `/monitoring/overview` & `PATCH /nodes/{id}`. |
| `test_api_services.py` | `3` | `0` | `0` | Đạt `100%` luồng CRUD `API-012..015` trên bản ghi cô lập. |
| `test_api_alerts_incidents.py` | `1` | `5` | `0` | Pass webhook negative validation; skip `5` test chờ `/alerts` & `/incidents`. |
| `test_multi_env_simulation.py` | `1` | `2` | `0` | Pass cô lập & truyền nhãn PR `#42` (`region/zone/dc/rack`) qua Prometheus/`cAdvisor v0.61.1`; skip `2` test mapping chờ seed DB. |
| **Tổng cộng (`33` items)** | **`24`** | **`9`** | **`0`** | **`0` lỗi hồi quy; `9` skip đúng do điểm chặn liên module.** |

### 3.4. Thử nghiệm dừng / phục hồi đơn lẻ Cloud & DC (`w07_cloud_dc_fault_18-12.log`)

| Kịch bản | Container mục tiêu | Alert kích hoạt (`env`) | `T0` (UTC) | `T1` / `activeAt` (UTC) | `MTTD` | `T_stop` (UTC) | `T3` (UTC) | `MTTR` |
| :--- | :--- | :--- | :--- | :--- | :---: | :--- | :--- | :---: |
| **`TC-CLOUD-02`** | `infrawatch-cloud-instance-01` | `CloudSimulationServiceDown` (`cloud`) | `04:52:08Z` | `04:52:53Z`<br>*(`activeAt: 04:52:22.397905241Z`)* | **`45s`** | `04:52:53Z` | `04:53:08Z` | **`15s`** |
| **`TC-DC-02`** | `infrawatch-dc-node-01` | `DCSimulationServiceDown` (`dc`) | `04:53:18Z` | `04:54:08Z`<br>*(`activeAt: 04:53:37.397905241Z`)* | **`50s`** | `04:54:08Z` | `04:54:24Z` | **`16s`** |

- **Tính cô lập & phục hồi:** Danh sách `ALL_FIRING` trong cả hai lượt chỉ ghi nhận duy nhất cảnh báo mô phỏng mục tiêu (cùng cảnh báo nền sẵn có `ServiceEndpointDown:infrawatch-frontend` do container này đã tắt từ trước). **Không** bắn nhầm `ContainerDown`, **không** ảnh hưởng các node còn lại (`cloud-instance-02`, `dc-node-02`), và kiểm tra sau phục hồi cho thấy cả 2 container đều quay lại trạng thái `(healthy)`.

---

## 4. Trạng thái Chỉ số KPI & Giải trình Toán học (`Config-Aware` & `CON-007`)

| Chỉ số KPI | Ngưỡng đề xuất (`[Proposed]` — `CON-007`) | Kết quả đo hiện tại (`[Verified - Single Run]`) | Cỡ mẫu / Nguồn | Trạng thái |
| :--- | :--- | :--- | :--- | :--- |
| **MTTD (`T1 - T0`)** — nhóm tức thời (`for: 30s`) | `< 60 giây` | `45s` (Cloud), `50s` (DC) | `n = 1`/môi trường (`w07_cloud_dc_fault_18-12.log`) | Đạt tạm thời (cần đo lặp `5–10` lần) |
| **MTTR (`T3 - T_stop`)** — xác nhận `Resolved` | `< 90 giây` | `15s` (Cloud), `16s` (DC) | `n = 1`/môi trường (`w07_cloud_dc_fault_18-12.log`) | Đạt tạm thời *(chưa gồm `T2/T3` qua Telegram)* |
| **Resource Footprint (RAM)** | `<= 1.5 GB` (`1,536 MiB`) | `1,012.41 MiB` (`~0.99 GiB`, `12` container Up) | `n = 1` (`w07_infra_18-12.log`) | Đạt tạm thời (dư địa `~0.51 GiB`) |
| **Resource Footprint (CPU)** | `<= 10%` | `1.78%` (`12` container Up) | `n = 1` (`w07_infra_18-12.log`) | Đạt tạm thời |
| **Alert Delivery (`T2 - T1`) & E2E (`T2 - T0`)** | `< 15s` / `< 75s` | *Chưa đo* | Chờ cấu hình Telegram/Webhook test | Mở |
| **Alert Quality (`Precision` / `Recall` / `FPR`)** | `>= 95%` / `100%` / `<= 5%` | *Chưa đo* | Kế hoạch `W10` (`TC-CHAOS-01..05`) | Mở |
| **API Latency (`p95`)** | `< 300 ms` | *Chưa đo* | Kế hoạch `W13–W14` (`TC-PERF-01`) | Mở |
| **Scrape Success Rate (Soak `2h–4h`)** | `>= 99.5%` | *Chưa đo* | Phiên `>= 480` mẫu (`TC-PERF-03`) | Mở |

### Giải trình nguyên tắc đo độ trễ theo cấu hình (`Config-Aware`) & `CON-007`

Theo `docs/KPI_DEFINITIONS.md` và `docs/ALERT_AND_INHIBITION_SPEC.md`, độ trễ phát hiện lý thuyết tuân theo công thức:

$$T_{\text{total}} \approx T_{\text{window\_cross}} + \text{scrape\_interval}\ (15\text{s}) + \text{evaluation\_interval}\ (15\text{s}) + \text{for}$$

- **`19/21` rule mô phỏng tức thời/workload (`for: 30s`):** Cho độ trễ kỳ vọng **`<= 60s`** (phù hợp kết quả thực nghiệm `45s` và `50s`).
- **`2/21` rule CPU container mô phỏng (`CloudSimulationContainerHighCpu`, `DCSimulationContainerHighCpu`):** Sử dụng cửa sổ trượt `rate[2m] + for: 30s`, độ trễ tối đa **`<= 180s`**, khớp thời lượng mặc định **`210s`** của `scripts/simulate-cloud-dc-fault.ps1`.
- **Nhóm Host CPU / Network phân tầng:** `HostHighCpuUsageCritical` (`rate[2m] + 30s`), `HostHighCpuUsageWarning` (`rate[3m] + 60s`), `HostHighNetworkUsage` (`rate[5m] + 120s`) được tính theo cửa sổ trượt để lọc nhiễu `Short CPU Spike` (`TC-CHAOS-04`).
- **Cam kết `CON-007`:** Toàn bộ ngưỡng mục tiêu ở bảng trên giữ nguyên nhãn **`[Proposed]`**. QA chỉ đề xuất khóa ngưỡng chính thức sau khi hoàn thành đo lặp **`5–10` lần** mỗi kịch bản (dự kiến triển khai sớm trong `W10–W13` để dự phòng kỳ nghỉ Tết `W14–W15`) và được PM/Mentor VNPT NET phê duyệt.

---

## 5. Danh mục Lỗi tích hợp, Rủi ro & Hạng mục Đang mở (`Known Issues` tại `main` `03fb1e4`)

### 5.1. Phân loại `9` test đang `SKIP` & `3` test mới chưa chạy live

| Nhóm bị chặn | Số test | Test case cụ thể | Nguyên nhân gốc trên `main` (`03fb1e4`) |
| :--- | :---: | :--- | :--- |
| **`/api/v1/monitoring/overview`** | `1` | `test_api_02_monitoring_overview_structure` | Chưa có route `GET /api/v1/monitoring/overview` trong `backend/app/api/v1/router.py`. |
| **`PATCH /api/v1/nodes/{id}`** | `1` | `test_api_43_patch_node_metadata_and_negative_cases` | `backend/app/api/v1/endpoints/nodes.py` mới có `6` route `GET`, chưa mở `PATCH` (`API-043`). |
| **`/api/v1/alerts` & `/api/v1/incidents`** | `5` | `test_list_alerts_endpoint`, `test_alertmanager_webhook_creates_and_deduplicates_incident`, `test_incident_lifecycle_and_history_timeline`, `test_alert_resolved_webhook_does_not_auto_close_incident`, `test_incidents_negative_validation` | Chưa mount router `/alerts` và `/incidents` trong `backend/app/api/v1/router.py`. |
| **Seed 4 node Cloud/DC trong PostgreSQL** | `2` | `test_simulation_prometheus_to_backend_label_metadata_mapping`, `test_simulation_environment_filtering_and_node_isolation` | `scripts/seed-docker.sql` mới seed `qa-svc-node-*`; chưa seed `cloud-instance-01..02` và `dc-node-01..02`. |
| **Test mới từ PR `#51` *(chờ chạy live)*** | `3` | `test_api_16_monitoring_node_instant_metrics_contract`, `test_api_18_monitoring_node_range_metrics_utc_and_order`, `test_api_16_18_monitoring_nodes_negative_validation` | Vừa hợp nhất ngày `21/12` (`03fb1e4`); chờ phiên bật VM lab kế tiếp để chạy nghiệm thu live. |

### 5.2. Các điểm chặn E2E & rủi ro kỹ thuật cần phối hợp liên module (`W08–W09`)

1. **Container `infrawatch-frontend` & lệch biến môi trường API (M04 + M02):**
   - Container `infrawatch-frontend` đang `Exited (0)` trên VM lab (khiến Prometheus duy trì cảnh báo nền `ServiceEndpointDown:infrawatch-frontend`).
   - Lệch cấu hình giữa code và Docker: `frontend/src/services/apiClient.js:1` đọc biến build-time **`VITE_API_BASE_URL`** (mẫu `frontend/.env.example:2` là `http://localhost:8000/api/v1`), trong khi `docker-compose.yml:196` truyền biến runtime **`VITE_API_URL=http://localhost:${BACKEND_PORT:-8000}`** (sai tên, thiếu `/api/v1`, không có tác dụng sau khi Vite build) và `infrastructure/docker/Dockerfile.dashboard` chưa có `ARG`/`ENV VITE_API_BASE_URL` hay `nginx.conf` proxy. Cần chọn một trong hai hướng: truyền `build.args` `VITE_API_BASE_URL` hoặc đặt `VITE_API_BASE_URL=/api/v1` kèm `nginx` proxy `/api/v1/` sang `http://backend:8000`.
2. **Định tuyến Alertmanager Webhook & xác minh kênh Telegram (M03 + M05):**
   - `infrastructure/alertmanager/alertmanager.yml.example` mới cấu hình receiver `telegram-notifications` (`telegram_configs`), **chưa có `webhook_configs`** trỏ tới `POST /api/v1/webhooks/alertmanager` (dù phía Backend đã mount endpoint này kèm kiểm tra `ALERTMANAGER_WEBHOOK_TOKEN`).
   - Chưa có minh chứng ảnh chụp Telegram thực tế để đo `T2` (`Alert Delivery < 15s` `[Proposed]`).
3. **Rủi ro tài nguyên ở chế độ `memory-container` (M03):**
   - `scripts/simulate-cloud-dc-fault.ps1` (dòng `119`, `377`) cấp phát **`205 MiB`** bên trong container đang giới hạn `mem_limit: 256m` (cộng nền `~21–28 MiB` sẽ rất sát trần `256 MiB`, dễ gây biến động/OOM nếu chạy lâu hoặc cộng thêm overhead). Cần theo dõi chặt khi diễn tập trên VM và giữ nguyên quy tắc chỉ ép tải tuần tự từng container.

---

## 6. Danh mục Kho Minh chứng (`evidence/`) & Kế hoạch Giai đoạn 2 (`W09–W18`)

> **Lưu ý lưu trữ:** Thư mục `evidence/` nằm trong `.gitignore` (chỉ giữ `.gitkeep` trên Git) để tránh phình repository và bảo vệ dữ liệu môi trường lab. Toàn bộ log và ảnh dưới đây được lưu cục bộ đầy đủ, sẵn sàng trình chiếu khi báo cáo giữa kỳ (`30/12/2026`) và đóng gói nghiệm thu cuối kỳ (`W16`).

### 6.1. Tệp log kiểm thử (`evidence/test-results/` — `6` tệp)

| Tệp log | Dung lượng | Nội dung chính |
| :--- | :---: | :--- |
| `smoke_rules_07-12.log` | `2,080` bytes | Smoke & rules W06 (`6/6 PASSED` trong `0.79s`, `13` rules trước PR `#16`). |
| `w07_smoke_rules_api_14-12.log` | `161,916` bytes | Kết quả đầu W07 (`5 passed / 15 failed` — xác nhận `15` rules pass, `:8000` chưa chạy). |
| `live_api_smoke_17-12.log` | `18,418` bytes | Thực nghiệm live sau PR `#41` (`16 passed / 10 skipped / 2 failed` trong `8.98s`). |
| `live_w07_final_18-12.log` | `8,136` bytes | Thực nghiệm live chốt W07 (`24 passed / 9 skipped / 0 failed` trong `18.06s`). |
| `w07_infra_18-12.log` | `3,102` bytes | `docker ps`, `RestartPolicy` (`13/13`), `free -h`, `docker stats` (`1,012.41 MiB` / `1.78%`). |
| `w07_cloud_dc_fault_18-12.log` | `1,820` bytes | Mốc thời gian UTC `T0/T1/T_stop/T3` và `MTTD/MTTR` cho `TC-CLOUD-02` & `TC-DC-02`. |

### 6.2. Nhóm ảnh chụp minh chứng (`evidence/screenshots/` — `11` ảnh PNG)

| Nhóm thời điểm | Tên tệp minh chứng |
| :--- | :--- |
| **Baseline lab (`26–27/11/2026`)** | `2026-11-26_01_vm_specs_verified.png`, `2026-11-27_01_initial_exited.png`, `2026-11-27_02_containers_footprint.png`, `2026-11-27_03_targets_api_host.png` |
| **W06 (`07/12/2026`)** | `2026-12-07_01_restart_policy_7containers.png` |
| **W07 (`14–17/12/2026`)** | `tc_infra_01_containers_14-12.png`, `2026-12-17_01_restart_policy_9containers.png`, `2026-12-17_02_pytest_live_28tests_summary.png` |
| **Chốt W07 (`18/12/2026`)** | `2026-12-18_01_w07_infra_13containers_stats.png`, `2026-12-18_02_pytest_live_33tests_24passed.png`, `2026-12-18_03_cloud_dc_fault_recovery_mttd_mttr.png` |

### 6.3. Kế hoạch Kiểm thử Giai đoạn 2 (`W09–W18`)

| Giai đoạn | Mã Task / Cổng | Trọng tâm thực thi của M06 |
| :--- | :--- | :--- |
| **W08–W09** *(cuối tháng 12)* | `IF-024` (`G4`), `IF-030` (`G5`) | Chạy live `3` test mới PR `#51`; mở khóa các test đang skip khi M02–M05 bổ sung route còn lại, `webhook_configs`, seed 4 node Cloud/DC và sửa env `infrawatch-frontend`; hoàn thiện Smoke Test E2E xuyên suốt (`Alertmanager -> Webhook -> FastAPI -> PostgreSQL -> React`), kiểm chứng `BR-011` và rehearsal Midterm Demo. |
| **W10–W13** *(trước nghỉ Tết)* | `IF-036`, `IF-042` (`G6`), `IF-048`, `IF-054` (`G7`) | Thực thi kiểm thử biên (`Short Spike 20s`, `Alert Flapping`), `6` cặp ức chế `INH-01..06`, vòng đời Incident & `DR-009` / đối chiếu 3 nguồn (`<= 0.1%`, polling `<= 15s`); **ưu tiên đo lặp KPI `5–10` lần** và chạy sớm kiểm thử tải/độ ổn định (`TC-PERF-01..03`) trước kỳ nghỉ Tết `31/01–13/02/2027`. |
| **W14–W15** *(dự phòng nghỉ Tết)* | `IF-060` (`G8`), `IF-066` (`G9`) | Thực hiện phiên đo ổn định **`2h–4h`** (`>= 480` mẫu scrape chu kỳ `15s`, thay cho soak `24h–48h` do VM lab chạy theo phiên); hoàn tất regression, kiểm thử `backup/restore` và đóng toàn bộ defect bằng minh chứng. |
| **W16–W18** *(đóng gói & bảo vệ)* | `IF-072` (`G10`), `IF-078` (`G11`), `IF-084` (`G12`) | Đóng gói bộ hồ sơ QA v1.0 (`Test Report`, `RTM` điền kết quả thực tế, `KPI Report` đã duyệt bỏ nhãn `[Proposed]`, `evidence/` đủ 4 thành phần, `Known Limitations` mô phỏng Cloud/DC trên 1 VM), chốt `0` blocker và chuẩn bị slide bảo vệ cuối kỳ. |
