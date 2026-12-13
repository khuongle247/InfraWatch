# Checklist Smoke Test Tích hợp 4 Tầng — InfraWatch (N4.7)

Tài liệu này là bảng kiểm tra nhanh (**Smoke Test Checklist**) dành cho M06 (QA) và nhóm phát triển mỗi khi có bản build/config mới từ M02–M05 hoặc trước khi kích hoạt các phiên diễn tập sự cố (Chaos Testing) và đo lặp KPI.

---

## Phần 1: Điều kiện Tiên quyết & Kết nối Lab (`infrawatch-server`)

- [ ] **Kết nối VPN & SSH:** Đã kết nối Tailscale VPN tới VM lab `infrawatch-server` (`100.107.180.58`, SSH port `22`, user `phuong` thuộc nhóm `docker`).
- [ ] **SSH Local Port Forwarding:** Mở đủ các cổng phục vụ kiểm tra cục bộ:
  ```bash
  ssh -L 3000:localhost:3000 -L 3001:localhost:3001 -L 8000:localhost:8000 \
      -L 8080:localhost:8080 -L 9090:localhost:9090 -L 9093:localhost:9093 \
      -L 9100:localhost:9100 phuong@100.107.180.58
  ```
- [ ] **VMware Snapshot (Bắt buộc trước Chaos):** Đã xác nhận với M02 chụp snapshot trạng thái ổn định trước khi tiêm lỗi CPU / RAM / Disk / Service Down.
- [ ] **An toàn phân vùng Disk (`/var/tmp` vs `/tmp`):**
  - Xác nhận kịch bản Disk (`TC-CHAOS-02`) chỉ ghi tệp tạm vào **`/var/tmp`** (phân vùng `/` dung lượng `74 GB`, luôn chừa tối thiểu `1500 MB` / `>= 10%` trống).
  - Tuyệt đối không ghi tải dung lượng lớn vào **`/tmp`** (vì `/tmp` là `tmpfs` `2.7 GB` nằm trên RAM).
- [ ] **Giới hạn an toàn RAM:** Nếu chạy tải RAM (`stress-ng --vm`), kiểm tra `free -m` trước và giữ trần tuyệt đối **`< 4.0G`** (VM có `5.2 GiB RAM`) để tránh OOM Killer đánh sập Prometheus/SSH.

---

## Phần 2: Checklist Kiểm tra 4 Tầng

### Tầng 1: Hạ tầng & Containers (M02)
| STT | Hạng mục kiểm tra | Lệnh / Điểm kiểm tra | Tiêu chí PASS | Trạng thái |
| :--- | :--- | :--- | :--- | :--- |
| 1.1 | Trạng thái các container cốt lõi | `docker compose ps` | 7/7 container cốt lõi (`infrawatch-prometheus`, `infrawatch-alertmanager`, `infrawatch-node-exporter`, `infrawatch-cadvisor`, `infrawatch-blackbox-exporter`, `infrawatch-backend`, `infrawatch-grafana`) ở trạng thái `Up`/`healthy` *(và `infrawatch-frontend` khi M04 bật build)* | [ ] |
| 1.2 | Chính sách tự khởi động lại | `docker inspect -f '{{.Name}} -> {{.HostConfig.RestartPolicy.Name}}' $(docker ps -q)` | 100% container có `RestartPolicy=unless-stopped` (`TC-INFRA-01`) | [ ] |
| 1.3 | Tài nguyên nền Host VM | `free -m`, `df -h / /var/tmp`, `uptime` | RAM khả dụng đủ an toàn, phân vùng `/` còn trống `> 20%`, tải CPU nền ổn định | [ ] |

### Tầng 2: Monitoring & Alerting (M03 — Prometheus & Alertmanager)
| STT | Hạng mục kiểm tra | Lệnh / Điểm kiểm tra | Tiêu chí PASS | Trạng thái |
| :--- | :--- | :--- | :--- | :--- |
| 2.1 | Sức khỏe Prometheus & Alertmanager | `GET http://localhost:9090/-/healthy` & `GET http://localhost:9093/-/healthy` | Cả hai trả về `200 OK` | [ ] |
| 2.2 | Active Scrape Targets & chu kỳ | `GET http://localhost:9090/api/v1/targets` | `10/10` targets active ở trạng thái `health == "up"`, `scrapeInterval == "15s"` | [ ] |
| 2.3 | Nhãn `cAdvisor v0.61.1` | PromQL `container_memory_working_set_bytes{name=~"infrawatch-.*"}` | Trả về đầy đủ series với nhãn `name` hợp lệ (không rỗng) | [ ] |
| 2.4 | Nạp đủ 15 Alert Rules & 4 Inhibition Rules | `GET http://localhost:9090/api/v1/rules` & `:9093/api/v2/status` | Đủ **15 Alert Rules** (13 rule cốt lõi + `ScrapeTargetDown`, `HostMetricsStale`) và **4 Inhibition Rules (`INH-01..04`)** | [ ] |
| 2.5 | Kênh Webhook & Telegram | Kiểm tra config receiver `telegram-notifications` | Alert firing/resolved định tuyến đúng kênh, không lỗi `notify retry` | [ ] |

### Tầng 3: Processing & Storage (M05 — FastAPI & PostgreSQL)
| STT | Hạng mục kiểm tra | Lệnh / Điểm kiểm tra | Tiêu chí PASS | Trạng thái |
| :--- | :--- | :--- | :--- | :--- |
| 3.1 | Backend Liveness | `GET http://localhost:8000/health` | `200 OK`, JSON có `status == "healthy"` | [ ] |
| 3.2 | DB Migration & 7 Entity (`CON-004`) | Kiểm tra schema PostgreSQL | Đủ 7 nhóm entity (`Environment`, `Node`, `Container`, `Service`, `Incident`, `IncidentAlert`, `IncidentHistory`); không lưu raw time-series | [ ] |
| 3.3 | Smoke nhóm API cốt lõi | `GET /api/v1/environments`, `/api/v1/monitoring/overview`, `/api/v1/nodes`, `/api/v1/containers` | Trả về `200 OK` đúng envelope `{"data": ..., "meta": {"request_id": ...}}` | [ ] |
| 3.4 | Smoke nhóm Alerts, Incidents & Webhook | `GET /api/v1/alerts`, `GET /api/v1/incidents`, `POST /api/v1/webhooks/alertmanager` | Trả mã hợp lệ (`200`/`201`), xử lý đúng `404`/`422`/`409` và `BR-011` (`resolved` không tự đóng Incident) | [ ] |

### Tầng 4: Presentation & Visualization (M04 — React Dashboard & Grafana)
| STT | Hạng mục kiểm tra | Lệnh / Điểm kiểm tra | Tiêu chí PASS | Trạng thái |
| :--- | :--- | :--- | :--- | :--- |
| 4.1 | Grafana Provisioning & Bảo mật | Truy cập `http://localhost:3001` (ẩn danh) | Chuyển hướng `/login`, `GF_USERS_ALLOW_SIGN_UP=false`, datasource Prometheus `working` | [ ] |
| 4.2 | Bộ lọc đa môi trường (`Local / Cloud / DC`) | Truy cập React Dashboard (`http://localhost:3000`) | Hiển thị tách biệt `Local`, `Cloud` (`Simulation`), `DC` (`Simulation`) không trộn lẫn số liệu | [ ] |
| 4.3 | Trạng thái lỗi & Degraded / Strict Mode | Ngắt thử kết nối Prometheus hoặc PostgreSQL | UI hiển thị thông báo lỗi nguồn dữ liệu rõ ràng (`UNKNOWN` / `No Data`), không ép `missing` thành `0%` | [ ] |
| 4.4 | Hiển thị Timeline Incident | Mở màn hình chi tiết Incident | Hiển thị đầy đủ lịch sử `DETECTED -> ACKNOWLEDGED -> INVESTIGATING -> RESOLVED -> CLOSED` | [ ] |

---

## Phần 3: Bộ Lệnh Chạy Nhanh & Tiêu chí Go / No-Go

### 3.1. Lệnh chạy Smoke Test tự động (`pytest`)
```bash
# 1. Smoke Hạ tầng, Targets & 15 Alert Rules (Tầng 2 + Backend /health)
pytest tests/ -m "smoke or rules" -v

# 2. Smoke & Contract nhóm Backend REST API (Tầng 3)
pytest tests/ -m api -v
```

### 3.2. Tiêu chí Go / No-Go & Phân tầng Lỗi khi Fail
- **GO (Đạt điều kiện chạy Chaos / KPI):** 100% các mục ở Tầng 1, Tầng 2 và mục `3.1`–`3.4` (hoặc phạm vi API đã bàn giao) đạt **PASS**; `pytest -m "smoke or rules"` đạt `100% passed`.
- **NO-GO (Dừng kiểm thử nâng cao & báo cáo phân tầng ngay):**
  - Fail ở **Tầng 1** (container restart/crash, thiếu dung lượng, sai `RestartPolicy`) $\rightarrow$ Gán lỗi cho **M02**.
  - Fail ở **Tầng 2** (target `DOWN`, thiếu nhãn `cAdvisor`, sai/thiếu Alert hoặc Inhibition Rules) $\rightarrow$ Gán lỗi cho **M03**.
  - Fail ở **Tầng 3** (`/health` lỗi, thiếu migration/bảng DB, sai contract `/api/v1/*`, sai logic `BR-009..011`) $\rightarrow$ Gán lỗi cho **M05**.
  - Fail ở **Tầng 4** (sai bộ lọc môi trường, mất timeline, ép `null` thành `0%`, màn hình trắng) $\rightarrow$ Gán lỗi cho **M04**.
