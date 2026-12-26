# Tài nguyên demo InfraWatch ngày 26/12/2026

> Bảng này ghi nhận Docker cục bộ lúc 13 giờ 06. Khi nạp dữ liệu, dùng
> [danh sách VM do M02 xác nhận lúc 13 giờ 43](asset-inventory.md) và
> [script seed demo](../../database/seeds/seed-demo.sql).

Đã đối chiếu **1 VM và 4 node mô phỏng** với [Compose](../../docker-compose.yml),
[Compose mô phỏng](../../docker-compose.simulation.yml) và [Prometheus](../../infrastructure/prometheus/prometheus.yml).
Docker cục bộ có 13 container. Cấu hình giám sát có 12 dịch vụ và 21 target.
**Chưa có kết quả xác nhận từ VM của M02.**

[Dữ liệu JSON](demo_inventory.json) lưu ID container đầy đủ, cổng và nhãn theo từng target.
[Phạm vi nạp dữ liệu](demo_data_scope.md) mô tả 7 bảng PostgreSQL tương ứng.

## 1. Môi trường và node

Các node cùng dùng `site=lab-site-01` và `cluster=infrawatch-lab`.
Local có kiểu `ON_PREM` và provider `local-virtualization`. Cloud có kiểu `CLOUD`,
DC có kiểu `ON_PREM`. Cả hai môi trường mô phỏng dùng provider `vmware-lab`.

| Môi trường | Node ID | IP đã ghi nhận | Vị trí theo cấu hình | IP và hostname trên lab |
| --- | --- | --- | --- | --- |
| Local | `monitoring-vm-01` | `100.107.180.58` (Tailscale) | Chưa gắn region, DC hay rack | Chờ xác nhận |
| Cloud | `cloud-instance-01` | `172.20.0.2` | `lab-region-01` / `lab-zone-01` | Chờ xác nhận |
| Cloud | `cloud-instance-02` | `172.20.0.4` | `lab-region-01` / `lab-zone-02` | Chờ xác nhận |
| DC | `dc-node-01` | `172.20.0.3` | `lab-dc-01` / `lab-rack-01` | Chờ xác nhận |
| DC | `dc-node-02` | `172.20.0.5` | `lab-dc-01` / `lab-rack-02` | Chờ xác nhận |

- **VM lab.** [Kế hoạch kiểm thử, mục 2.1](../TEST_PLAN.md) ghi nhận VM
  `InfraWatch-Ubuntu2604`, Ubuntu Server 26.04.1 LTS và IP Tailscale ở trên.
  Prometheus đặt nhãn `hostname=InfraWatch-server` bằng quy tắc relabel.
  Cần M02 xác nhận hostname hệ điều hành và IP quản lý dùng cho `nodes.ip_address`.
- **Node mô phỏng.** Bốn IP do nhóm ghi nhận trước đó chỉ dùng để đối chiếu.
  Tên DNS trên mạng Compose trùng với node ID. Bốn container cục bộ dùng
  Debian GNU/Linux 13 (trixie) theo `/usr/lib/os-release` và đều đang dừng, không có IP hiện hành.
  Trên mạng Docker cục bộ `infrawatch_monitoring-network`, `172.20.0.2` đang thuộc
  `infrawatch-postgres-1`. Mạng của VM lab có thể cấp phát khác.

## 2. Container trên Docker cục bộ

Kết quả `docker compose ps --all` và `docker inspect` lúc 13 giờ 06 (UTC+7).
Hostname Docker của cả 13 container trùng với 12 ký tự đầu của ID tại thời điểm kiểm tra.
Số trong ngoặc sau `exited` là mã thoát. Node chủ quản là node logic dùng trong danh mục.

| Container | ID rút gọn / hostname | Image | Trạng thái cục bộ | Node chủ quản |
| --- | --- | --- | --- | --- |
| `infrawatch-alertmanager` | `e47a3fc0dce2` | `prom/alertmanager:v0.27.0` | exited (1) | `monitoring-vm-01` |
| `infrawatch-backend` | `ea2ae819a75a` | `infrawatch-backend` | exited (0) | `monitoring-vm-01` |
| `infrawatch-blackbox-exporter` | `cccdf9c5349f` | `prom/blackbox-exporter:v0.25.0` | exited (0) | `monitoring-vm-01` |
| `infrawatch-cadvisor` | `3bcfd8ba1541` | `ghcr.io/google/cadvisor:v0.61.1` | exited (0) | `monitoring-vm-01` |
| `infrawatch-frontend` | `a524daa79e91` | `infrawatch-frontend` | exited (0) | `monitoring-vm-01` |
| `infrawatch-grafana` | `6cb6d83e1501` | `grafana/grafana:10.4.2` | exited (0) | `monitoring-vm-01` |
| `infrawatch-node-exporter` | `2ea0372c0b68` | `prom/node-exporter:v1.8.1` | exited (2) | `monitoring-vm-01` |
| `infrawatch-postgres-1` | `5b48831a2b50` | `postgres:17` | running (healthy) | `monitoring-vm-01` |
| `infrawatch-prometheus` | `676faf264eb3` | `prom/prometheus:v2.52.0` | exited (0) | `monitoring-vm-01` |
| `infrawatch-cloud-instance-01` | `c3bdad9b38f7` | `infrawatch-simulation:0.1.0` | exited (0) | `cloud-instance-01` |
| `infrawatch-cloud-instance-02` | `15d10d76ce16` | `infrawatch-simulation:0.1.0` | exited (0) | `cloud-instance-02` |
| `infrawatch-dc-node-01` | `2836f3114558` | `infrawatch-simulation:0.1.0` | exited (0) | `dc-node-01` |
| `infrawatch-dc-node-02` | `afe09e85ec10` | `infrawatch-simulation:0.1.0` | exited (0) | `dc-node-02` |

Image Alertmanager cục bộ là `v0.27.0`, còn Compose hiện khai báo `v0.28.1`.
Nhãn Docker của 4 container mô phỏng cục bộ khớp node ID, môi trường, provider và vị trí.
Chúng thiếu nhãn `entity_type` mà Compose hiện khai báo. Cần đối chiếu lại trên lab.

## 3. Dịch vụ và cổng

Endpoint lấy từ cấu hình Blackbox. Cổng host lấy từ cấu hình Docker cục bộ,
kể cả khi container đang dừng. Dấu — chỉ cổng không được công bố ra host.

| Service | Giao thức | Endpoint / `instance` của probe | Cổng nội bộ | Cổng host |
| --- | --- | --- | ---: | ---: |
| `infrawatch-backend` | HTTP | `http://backend:8000/health` | 8000 | 8000 |
| `infrawatch-frontend` | HTTP | `http://frontend:80/` | 80 | 3000 |
| `infrawatch-prometheus` | HTTP | `http://prometheus:9090/-/healthy` | 9090 | 9090 |
| `infrawatch-grafana` | HTTP | `http://grafana:3000/api/health` | 3000 | 3001 |
| `cloud-instance-01` | HTTP | `http://cloud-instance-01:8001/health` | 8001 | — |
| `cloud-instance-02` | HTTP | `http://cloud-instance-02:8001/health` | 8001 | — |
| `dc-node-01` | HTTP | `http://dc-node-01:8001/health` | 8001 | — |
| `dc-node-02` | HTTP | `http://dc-node-02:8001/health` | 8001 | — |
| `infrawatch-node-exporter` | TCP | `node-exporter:9100` | 9100 | 9100 |
| `infrawatch-cadvisor` | TCP | `cadvisor:8080` | 8080 | 8080 |
| `infrawatch-alertmanager` | TCP | `alertmanager:9093` | 9093 | 9093 |
| `infrawatch-blackbox-exporter` | TCP | `blackbox-exporter:9115` | 9115 | 9115 |

PostgreSQL dùng cổng nội bộ `5432`, ánh xạ cục bộ `127.0.0.1:5434` và chưa có probe Blackbox.

## 4. Prometheus

Prometheus cục bộ đã dừng. Bảng dưới ghi các target theo cấu hình tại commit
`8718e09`. Trạng thái scrape, thời điểm lấy mẫu và nhãn thực tế trên VM chờ M02.

| Job | Số target | `instance` và nhãn đặc thù |
| --- | ---: | --- |
| `prometheus` | 1 | `localhost:9090` |
| `node-exporter-local` | 1 | `node-exporter:9100`, `hostname=InfraWatch-server`, `provider=local-virtualization` |
| `cadvisor` | 1 | `cadvisor:8080`. Nhãn metric container được gán lại từ nhãn Docker. |
| `simulation-exporter` | 4 | `<node_id>:8001` cho Cloud và DC. `simulation=true`, `entity_type`, `service_name`, `provider`, `source`, `workload_mode` và nhãn vị trí. |
| `alertmanager` | 1 | `alertmanager:9093` |
| `blackbox-exporter` | 1 | `blackbox-exporter:9115` |
| `blackbox-http` | 8 | Các URL HTTP ở mục 3, `service_name` theo tên dịch vụ. |
| `blackbox-tcp` | 4 | Các địa chỉ TCP ở mục 3, `service_name` theo tên dịch vụ. |
| `node-exporter-cloud`, `node-exporter-dc` | 0 | Hai job đang để trống danh sách target. |

Mỗi target đều có `environment`, `site`, `cluster` và `node_id`.
Trong JSON, ghép `job` và `instance` với `labels` để lấy bộ nhãn target.
Với Blackbox, Prometheus gọi `blackbox-exporter:9115/probe` và gán đích cần kiểm tra cho `instance`.

