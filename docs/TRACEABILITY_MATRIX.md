# Ma trận Truy vết Yêu cầu (Requirements Traceability Matrix — RTM)

Tài liệu này ánh xạ toàn bộ **86 yêu cầu chức năng (10 module)**, **22 yêu cầu phi chức năng** và **18 tiêu chí nghiệm thu** từ `InfraWatch - SRS.docx` (v1.0) sang các chỉ số KPI (`docs/KPI_DEFINITIONS.md`) và kịch bản kiểm thử (`docs/TEST_CASES.md`).

> **Trạng thái tài liệu (`[Synced with SRS v1.0 | Thresholds Proposed]`):** Đã đồng bộ bộ mã yêu cầu mới của SRS v1.0. Các ngưỡng định lượng mang nhãn `[Proposed]` sẽ được khóa chính thức sau khi hoàn tất đo thực nghiệm và được PM/mentor phê duyệt (tuân thủ `CON-007`).

---

## 1. Ma trận Truy vết Yêu cầu Chức năng (86 FR — 10 Modules)

| Nhóm Module SRS v1.0 | Mã Yêu cầu (`FR`) | Tiêu chí Nghiệm thu (`AC`) | Chỉ số KPI Liên quan (`[Proposed]`) | Mã Test Case (`TEST_CASES.md`) | Mã TC trong SRS v1.0 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **A. Environment Management** | `FR-ENV-001` .. `FR-ENV-006` | `AC-002` | `Dashboard Accuracy = 100%` | `TC-ENV-01`, `TC-DATA-01` | `TC-018`, `TC-022` |
| **B. Node Monitoring** | `FR-NODE-001` .. `FR-NODE-011` | `AC-004`, `AC-005`, `AC-017` | `Scrape Success Rate >= 99.5%`<br>`Data Completeness >= 99.0%` | `TC-INFRA-02`, `TC-API-03`, `TC-DATA-01`, `TC-CHAOS-01..03`, `TC-HLT-01` | `TC-001` .. `TC-005`, `TC-019` |
| **C. Cloud Simulation** | `FR-CLOUD-001` .. `FR-CLOUD-008` | `AC-003`, `AC-005` | `Data Completeness >= 99.0%`<br>`Dashboard Accuracy = 100%` | `TC-ENV-01`, `TC-ENV-02`, `TC-CLOUD-01..02` | `TC-006`, `TC-018` |
| **D. Data Center Simulation** | `FR-DC-001` .. `FR-DC-008` | `AC-003`, `AC-005` | `Data Completeness >= 99.0%`<br>`Dashboard Accuracy = 100%` | `TC-ENV-01`, `TC-ENV-02`, `TC-DC-01..02` | `TC-007`, `TC-018` |
| **E. Container Monitoring** | `FR-CON-001` .. `FR-CON-007` | `AC-006` | `Scrape Success Rate >= 99.5%`<br>`Dashboard Accuracy = 100%` | `TC-INFRA-03`, `TC-API-04`, `TC-DATA-02`, `TC-CHAOS-03` | `TC-008` |
| **F. Service Monitoring** | `FR-SVC-001` .. `FR-SVC-006` | `AC-007` | `Scrape Success Rate >= 99.5%`<br>`MTTD < 60s` | `TC-CHAOS-03` *(Blackbox HTTP/TCP probe `probe_success`)* | `TC-009` |
| **G. Overview Dashboard** | `FR-DASH-001` .. `FR-DASH-008` | `AC-001`, `AC-002` | `Dashboard Accuracy = 100%` | `TC-API-02`, `TC-DATA-01..03`, `TC-HLT-03` | `TC-018` |
| **H. Alert Management** | `FR-ALT-001` .. `FR-ALT-014` | `AC-008` .. `AC-012`, `AC-015` | `MTTD < 60s` (`KPI-001`), `Notification Time < 15s` (`KPI-002`), `E2E < 75s` (`KPI-003`), `MTTR < 90s` (`KPI-004`), `Alert Delivery = 100%`, `Precision >= 95%` (`KPI-006`), `Recall = 100%` (`KPI-007`), `FPR <= 5%` (`KPI-008`) | `TC-API-05`, `TC-DATA-03`, `TC-CHAOS-01..05`, `TC-ALT-01`, `TC-ALT-02` | `TC-010` .. `TC-015` |
| **I. Incident Management** | `FR-INC-001` .. `FR-INC-012` | `AC-013` .. `AC-016` | `Recovery Monitoring = 100%` | `TC-INC-01`, `TC-INC-02`, `TC-INC-03`, `TC-INC-04..06` | `TC-016`, `TC-017` |
| **J. Monitoring Health** | `FR-HLT-001` .. `FR-HLT-006` | `AC-017` | `Scrape Success Rate >= 99.5%` | `TC-API-01`, `TC-API-07`, `TC-HLT-01..03` | `TC-019` .. `TC-021` |

---

## 2. Ma trận Truy vết Yêu cầu Phi chức năng & Quy tắc Dữ liệu (`NFR-001..022`, `DR-010`)

| Nhóm NFR / Data Rule | Mã Yêu cầu | Chỉ số KPI & Ngưỡng `[Proposed]` | Mã Test Case (`TEST_CASES.md`) | Ghi chú Đối soát |
| :--- | :--- | :--- | :--- | :--- |
| **Performance** | `NFR-001` .. `NFR-003` | `API Latency (p95) < 300 ms`<br>`Resource Footprint <= 1.5 GB RAM, <= 10% CPU` | `TC-PERF-01`, `TC-PERF-02` | Baseline 27/11: `675.86 MiB` RAM, `1.71%` CPU (idle) |
| **Reliability & Observability** | `NFR-004` .. `NFR-006`, `NFR-021` | `Scrape Success Rate >= 99.5%` (`KPI-009`) | `TC-API-07`, `TC-CHAOS-03`, `TC-HLT-01..03`, `TC-PERF-03` | Phân biệt giá trị `0` với `missing/stale` (`DR-009`) |
| **Security** | `NFR-007` .. `NFR-010` | `Security = 0 vi phạm` | `TC-SEC-01`, `TC-SEC-02`, `TC-API-06` | Không lộ `.env`/token; khóa Grafana `ALLOW_SIGN_UP=false` |
| **Data Integrity & Time** | `NFR-018`, `NFR-019`, `NFR-022`, `DR-010` | `Dashboard Accuracy = 100%` | `TC-DATA-01..03`, `TC-ENV-01`, `TC-INC-02`, `TC-CHAOS-01..03` | Nhất quán metadata DB & PromQL labels; chuẩn UTC (`BR-012`) |
| **Maintainability, Scalability, Portability & Usability** | `NFR-011` .. `NFR-017`, `NFR-020` | `Deployment Reproducibility = 100%` | `TC-INFRA-01..04`, `TC-ENV-01`, `TC-HLT-03` | Khớp `AC-018` & ràng buộc tách rời cấu hình (`NFR-011`) |

---

## 3. Ánh xạ 41/41 Test Cases sang Mã Kiểm thử Tự động & Dữ liệu Mẫu (`tests/`)

Bảng dưới đây truy vết đầy đủ **41/41 Test Cases** trong `docs/TEST_CASES.md` tới tệp kiểm thử tự động, script Chaos, checklist và gói dữ liệu mẫu `tests/fixtures/` (`environments.py`, `alerts_incidents.py`):

| Nhóm Kiểm thử | Mã Test Case | Tệp Kiểm thử / Script / Checklist Thực thi | Dữ liệu Mẫu (`tests/fixtures/`) & Ghi chú Triển khai |
| :--- | :--- | :--- | :--- |
| **Hạ tầng & Bảo mật (6 TC)** | `TC-INFRA-01` | `docs/SMOKE_TEST_CHECKLIST.md` (`docker inspect`), `tests/integration/test_smoke_monitoring.py` | `tests/fixtures/environments.py` (`CORE_CONTAINERS` gồm `infrawatch-postgres-1`, `ALL_COMPOSE_CONTAINERS`) |
| | `TC-INFRA-02` | `tests/integration/test_smoke_monitoring.py` (`test_prometheus_active_targets_up_and_15s_interval`) | `tests/fixtures/environments.py` (`build_local_environment`) |
| | `TC-INFRA-03` | `tests/integration/test_smoke_monitoring.py` (`test_cadvisor_container_name_labels_present`) | `tests/fixtures/environments.py` (`CORE_CONTAINERS`, `POSTGRES_CONTAINER`) |
| | `TC-INFRA-04` | `docs/SMOKE_TEST_CHECKLIST.md` (Tầng 4.1 Grafana provisioning) | Kiểm chứng thủ công + screenshot `evidence/` |
| | `TC-SEC-01` | `docs/SMOKE_TEST_CHECKLIST.md` (`git ls-files`, `.gitignore`, `.git/info/exclude`) | Rà soát `0` secrets / `.env` / `.agents/` |
| | `TC-SEC-02` | `docs/SMOKE_TEST_CHECKLIST.md` (Tầng 4.1 `GF_USERS_ALLOW_SIGN_UP=false`) | Kiểm chứng truy cập ẩn danh `:3001/signup` |
| **Backend REST API (7 TC)** | `TC-API-01` | `tests/integration/test_smoke_monitoring.py` (`test_backend_health_endpoint`, `test_api_42_health_check_and_dependencies`) | `GET /health`, `GET /api/v1/health` (`API-042`, `PR #71`, `FR-HLT-001..006`) |
| | `TC-API-02` | `tests/integration/test_api_nodes_containers.py` (`test_api_02_monitoring_overview_structure`), `tests/integration/test_api_monitoring_nodes.py` (`test_api_16_monitoring_node_instant_metrics_contract`, `test_api_18_monitoring_node_range_metrics_utc_and_order`) | `tests/fixtures/environments.py` (`build_all_environments`), `API-016..018` (`PR #49`, `PR #52`) |
| | `TC-API-03` | `tests/integration/test_api_nodes_containers.py` (`test_api_05_nodes_filter_options_and_validation`, `test_api_06_nodes_grouped_dc_rack_and_provider_region`, `test_api_08_09_node_subresources_containers_and_services`) | `tests/fixtures/environments.py` (`API-004`, `API-005`, `API-006`, `API-008`, `API-009`, `API-043`) |
| | `TC-API-04` | `tests/integration/test_api_nodes_containers.py` (`test_api_04_containers_list_and_filters`, `test_api_container_detail_latest_metrics_and_not_found`), `tests/integration/test_api_monitoring_containers.py` (`test_api_19_monitoring_container_instant_metrics_contract`, `test_api_20_monitoring_container_range_metrics_utc_and_order`), `tests/integration/test_api_services.py` (`test_api_12_services_list_filters_and_validation`, `test_api_13_service_detail_and_not_found`, `test_api_14_15_service_create_conflict_patch_and_validation`) | `tests/fixtures/environments.py` (`CORE_CONTAINERS`, `ContainerItem.name`, `latest_metrics`, `API-012..015`, `API-019..020` `PR #52`) |
| | `TC-API-05` | `tests/integration/test_api_alerts_incidents.py` (`test_list_alerts_endpoint`, `test_api_22_alert_groups_contract`, `test_api_23_alert_summary_contract`, `test_api_25_alert_history_list_filters_and_validation`, `test_api_26_webhook_ingests_alert_history_idempotently`, `test_api_29_incident_summary_contract_filters_and_validation`, `test_webhook_negative_validation`, `401` token guard) | `tests/fixtures/alerts_incidents.py` (`build_alertmanager_webhook_payload`), `API-021..023` (`PR #56`), `API-025..026` (`PR #62`), `API-029` (`PR #72`) |
| | `TC-API-06` | `tests/integration/test_api_environments.py`, `tests/integration/test_api_nodes_containers.py`, `tests/integration/test_api_services.py` (`404`/`409`/`422`), `tests/integration/test_api_monitoring_nodes.py` (`test_api_16_18_monitoring_nodes_negative_validation`), `tests/integration/test_api_monitoring_containers.py` (`test_api_19_20_monitoring_containers_negative_validation`), `tests/integration/test_api_alerts_incidents.py` (`test_api_24_alert_detail_and_alerts_negative_validation`, `test_api_25_alert_history_list_filters_and_validation`, `test_api_29_incident_summary_contract_filters_and_validation`, `test_incidents_negative_validation`, `test_webhook_negative_validation`) | Negative test `400`/`404`/`409`/`422` (`VALIDATION_ERROR`, `RANGE_TOO_LARGE`) |
| | `TC-API-07` | `docs/SMOKE_TEST_CHECKLIST.md` + `tests/integration/` (Resilience Degraded/Strict Mode) | Dừng tạm `infrawatch-prometheus`, kiểm tra `503 PROMETHEUS_UNAVAILABLE` |
| **Đối chiếu 3 Nguồn (3 TC)** | `TC-DATA-01` | `tests/integration/test_api_monitoring_nodes.py` (`test_api_16_monitoring_node_instant_metrics_contract`) + `docs/SMOKE_TEST_CHECKLIST.md` *(hoàn tất UI W12 `IF-048`)* | `tests/fixtures/environments.py` (PromQL $\leftrightarrow$ API $\leftrightarrow$ UI `<= 0.1%`, `API-016`) |
| | `TC-DATA-02` | `tests/integration/test_api_monitoring_nodes.py` (`test_api_18_monitoring_node_range_metrics_utc_and_order`), `tests/integration/test_api_monitoring_containers.py` (`test_api_19_monitoring_container_instant_metrics_contract`, `test_api_20_monitoring_container_range_metrics_utc_and_order`) + `docs/SMOKE_TEST_CHECKLIST.md` *(hoàn tất UI W12 `IF-048`)* | `tests/fixtures/environments.py` (`CORE_CONTAINERS`, `API-018..020` chuỗi UTC) |
| | `TC-DATA-03` | `tests/integration/test_api_monitoring_nodes.py` (`test_api_16_monitoring_node_instant_metrics_contract`), `tests/integration/test_api_alerts_incidents.py` (`test_api_23_alert_summary_contract`) + `docs/SMOKE_TEST_CHECKLIST.md` *(hoàn tất Alert/UI W12 `IF-048`)* | `tests/fixtures/alerts_incidents.py` (`ALERT_RULES_15`, `API-023`) |
| **Chaos & Boundary (5 TC)** | `TC-CHAOS-01` | `scripts/chaos/high-cpu.sh` (`DURATION=240`, `CORES=$(nproc)`) | `[KPI_TIMESTAMP]` UTC (`T0`, `T_stop`), lặp 5–10 lần |
| | `TC-CHAOS-02` | `scripts/chaos/disk-usage.sh` (`/var/tmp`, `MIN_FREE_MB=1500`) | Cấm `/tmp` (`tmpfs`), tự xóa qua `trap cleanup` |
| | `TC-CHAOS-03` | `scripts/chaos/service-down.sh` (`ALLOWED_CONTAINERS`) | `tests/fixtures/environments.py` (`CORE_CONTAINERS`) |
| | `TC-CHAOS-04` | `scripts/chaos/high-cpu.sh 20` (Short CPU Spike `< for`) | Đo `True Negative` / `FPR <= 5%` |
| | `TC-CHAOS-05` | `scripts/chaos/service-down.sh` (Flapping 3 chu kỳ) | Kiểm tra `group_wait=10s`, `group_interval=30s`, `repeat_interval=1h` |
| **Hiệu năng & Ổn định (3 TC)** | `TC-PERF-01` | `tests/performance/` *(W13–W14)* | 50 concurrent requests (`p95 < 300ms` `[Proposed]`) |
| | `TC-PERF-02` | `tests/performance/` *(W13–W14)* + `docker stats` | Footprint `<= 1.5 GB RAM`, `<= 10% CPU` `[Proposed]` |
| | `TC-PERF-03` | `tests/performance/` *(W13–W14, phiên `2h–4h`)* | `avg_over_time(up[2h]) >= 99.5%` `[Proposed]` |
| **Đa môi trường Cloud/DC (6 TC)** | `TC-ENV-01` | `tests/integration/test_api_environments.py`, `tests/integration/test_multi_env_simulation.py`, `tests/integration/test_smoke_monitoring.py` (`test_simulation_exporter_targets_when_enabled`) | `tests/fixtures/environments.py` (`build_all_environments`, `SIMULATION_SERVICES` nhãn PR `#42`) |
| | `TC-ENV-02` | `tests/system/` *(W07 `IF-018`)*, `tests/integration/test_multi_env_simulation.py` | `tests/fixtures/environments.py` + `tests/fixtures/alerts_incidents.py` (`NodeDown`, `simulation_alerts.yml`) |
| | `TC-CLOUD-01` | `tests/integration/test_api_environments.py`, `tests/integration/test_multi_env_simulation.py` | `tests/fixtures/environments.py` (`cloud-instance-01..02`, `region`/`zone`, port `8001`) |
| | `TC-CLOUD-02` | `tests/system/` *(W07 `IF-018`)* + `scripts/chaos/service-down.sh` | `tests/fixtures/environments.py` (`cloud-instance-01`, `cloud-instance-02`, `INH-05`) |
| | `TC-DC-01` | `tests/integration/test_api_environments.py`, `tests/integration/test_multi_env_simulation.py`, `tests/integration/test_api_nodes_containers.py` (`test_api_06_nodes_grouped_dc_rack_and_provider_region`) | `tests/fixtures/environments.py` (`dc-node-01..02`, `lab-dc-01`, `lab-rack-01/02`, port `8001`) |
| | `TC-DC-02` | `tests/system/` *(W07 `IF-018`)* + `scripts/chaos/service-down.sh` | `tests/fixtures/environments.py` (`dc-node-01`, `dc-node-02`, `INH-06`) |
| **Vòng đời Incident (6 TC)** | `TC-INC-01` | `tests/integration/test_api_alerts_incidents.py` (`test_alertmanager_webhook_creates_and_deduplicates_incident`, `test_api_26_webhook_ingests_alert_history_idempotently`) | `tests/fixtures/alerts_incidents.py` (`build_incident_create_payload`) |
| | `TC-INC-02` | `tests/integration/test_api_alerts_incidents.py` (`test_incident_lifecycle_and_history_timeline`) | `tests/fixtures/alerts_incidents.py` (`build_incident_lifecycle_transitions`), `API-031` (`PATCH`), `API-032` (`/timeline`), `REOPENED` (`PR #72`) |
| | `TC-INC-03` | `tests/integration/test_api_alerts_incidents.py` (`test_alert_resolved_webhook_does_not_auto_close_incident`, `test_api_26_webhook_ingests_alert_history_idempotently`) | `tests/fixtures/alerts_incidents.py` (`br011_resolved_webhook`) |
| | `TC-INC-04` | `tests/integration/test_api_alerts_incidents.py` (`test_incidents_negative_validation`, `test_api_26_webhook_ingests_alert_history_idempotently`) | `tests/fixtures/alerts_incidents.py` (`build_alertmanager_webhook_payload`, `duplicate_alert_link`) |
| | `TC-INC-05` | `tests/integration/test_api_alerts_incidents.py` (`test_incidents_negative_validation`, `test_api_29_incident_summary_contract_filters_and_validation`) + kiểm toán DB 7 entity | `tests/fixtures/alerts_incidents.py` (`build_incident_lifecycle_transitions`) |
| | `TC-INC-06` | `tests/integration/test_api_alerts_incidents.py` (`test_incidents_negative_validation`) | `tests/fixtures/alerts_incidents.py` (`br011_resolved_webhook`) |
| **Cảnh báo & Health (5 TC)** | `TC-ALT-01` | `tests/integration/test_smoke_monitoring.py` (`test_prometheus_15_alert_rules_loaded`, `test_prometheus_36_alert_rules_loaded`), `tests/integration/test_api_alerts_incidents.py` (`test_api_22_alert_groups_contract`) + `docs/SMOKE_TEST_CHECKLIST.md` | `tests/fixtures/alerts_incidents.py` (`INHIBITION_RULES_4` + `INH-05..06` trong `ALERT_AND_INHIBITION_SPEC.md`) |
| | `TC-ALT-02` | `tests/system/` *(W10 `IF-036`)* | Kiểm thử lỗi Telegram outbound (`BR-008`) |
| | `TC-HLT-01` | `tests/integration/test_api_monitoring_nodes.py` (`test_api_16_monitoring_node_instant_metrics_contract`), `tests/integration/test_api_monitoring_containers.py` (`test_api_19_monitoring_container_instant_metrics_contract`) + `tests/system/` *(W12 `IF-048`)* + `docs/SMOKE_TEST_CHECKLIST.md` | `tests/fixtures/alerts_incidents.py` (`HostMetricsStale`, `DR-009`: `null` vs `0`) |
| | `TC-HLT-02` | `tests/system/` *(W12 `IF-048`)* + `docs/SMOKE_TEST_CHECKLIST.md` | Dừng container PostgreSQL kiểm tra `503 DATABASE_UNAVAILABLE` |
| | `TC-HLT-03` | `tests/system/` *(W12 `IF-048`)* + `docs/SMOKE_TEST_CHECKLIST.md` | Kiểm tra UI `Loading / Error / Empty state` |
