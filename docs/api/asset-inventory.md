# InfraWatch · Danh sách tài nguyên demo trên VM lab
     
**26/12/2026 · 13:43 (UTC+7)** · 3 môi trường, 5 node logic, 13 container, 12 dịch vụ và 21 target.

Nguồn chính là InfraWatch_Xac_nhan_du_lieu_demo.docx của M02. Dùng demo_inventory.md để đối chiếu cấu hình. IP, ID Docker và trạng thái bên dưới thuộc VM lab tại lần kiểm tra, có thể thay đổi sau khi triển khai lại.

**Đối chiếu PostgreSQL ngày 26/12/2026.** Giữ 6 UUID hiện có và dành 27 UUID cho bản ghi mới. Không sửa 17 bản ghi qa-svc-* trong bốn bảng. Các UUID mới chưa được nạp. Tên môi trường dùng chữ thường theo dữ liệu PostgreSQL.

## 1. Môi trường

| Tên | Kiểu | Node | Container | Dịch vụ | UUID PostgreSQL | Xử lý |
| --- | --- | --- | --- | --- | --- | --- |
| local | ON_PREM | 1 | 9 | 8 | 1788ccb4-5e5d-4258-918f-b2dc8dfd23e7 | Thêm |
| cloud | CLOUD | 2 | 2 | 2 | 6fc0b7d4-9a99-4ed1-b764-189f288a3a54 | Giữ |
| dc | ON_PREM | 2 | 2 | 2 | 649a667c-d967-472a-8e3e-1ab6a550a4e4 | Giữ |

## 2. Node

| Môi trường | Node ID | IP | Hostname | OS | UUID PostgreSQL | Xử lý |
| --- | --- | --- | --- | --- | --- | --- |
| local | monitoring-vm-01 | 100.107.180.58 | infrawatch-server | Ubuntu 26.04.1 LTS | 28924f0e-df1b-41fb-909b-22608266f055 | Thêm |
| cloud | cloud-instance-01 | 172.18.0.14 | 28c5f622575d | Debian 13.8 (trixie) | 806c54e9-6805-4f00-a5e2-49e62f04cb4d | Giữ |
| cloud | cloud-instance-02 | 172.18.0.5 | a75a6e69f92a | Debian 13.8 (trixie) | 4cc5d680-bc1e-4c90-8c6f-67fe7c9a8c92 | Giữ |
| dc | dc-node-01 | 172.18.0.10 | 071f140f24ce | Debian 13.8 (trixie) | 7be142b9-226b-4bb7-988c-77318cf96bc1 | Giữ |
| dc | dc-node-02 | 172.18.0.13 | eeb11ad97c4f | Debian 13.8 (trixie) | 7968cbb2-8413-4dad-b1d3-33040a0aa0a1 | Giữ |

Local dùng IP Tailscale. Nhãn Prometheus InfraWatch-server khác chữ hoa với hostname hệ điều hành infrawatch-server. Bốn node còn lại là container mô phỏng trên cùng VM.

## 3. Container

| Tên | Node logic | IP Docker | Image | Trạng thái lúc kiểm tra | UUID PostgreSQL | Xử lý |
| --- | --- | --- | --- | --- | --- | --- |
| infrawatch-alertmanager | monitoring-vm-01 | 172.18.0.7 | prom/alertmanager:v0.28.1 | Up 23 phút | ae957797-1c01-4285-b9bc-4353817536e7 | Thêm |
| infrawatch-backend | monitoring-vm-01 | 172.18.0.2 | infrawatch-backend | Up 2 giờ (healthy) | 35731c09-8457-438b-983b-70cea7a019a4 | Thêm |
| infrawatch-blackbox-exporter | monitoring-vm-01 | 172.18.0.11 | prom/blackbox-exporter:v0.25.0 | Up 2 giờ | e1c91fcb-a1dc-472c-b02c-2cb3fe7fd08f | Thêm |
| infrawatch-cadvisor | monitoring-vm-01 | 172.18.0.8 | ghcr.io/google/cadvisor:v0.61.1 | Up 2 giờ (healthy) | 82b26965-6a70-4709-ad74-35c3a1e19730 | Thêm |
| infrawatch-frontend | monitoring-vm-01 | 172.18.0.12 | infrawatch-frontend | Up 2 giờ | 1824adbc-2c8f-418a-93b4-0840a16f641b | Thêm |
| infrawatch-grafana | monitoring-vm-01 | 172.18.0.4 | grafana/grafana:10.4.2 | Up 2 giờ | ba2a673f-44a7-4a45-b0c8-1384480a0cd5 | Thêm |
| infrawatch-node-exporter | monitoring-vm-01 | 172.18.0.3 | prom/node-exporter:v1.8.1 | Up 2 giờ | f9225914-0ace-45d6-ab21-5c5f18de6529 | Thêm |
| infrawatch-postgres-1 | monitoring-vm-01 | 172.18.0.6 | postgres:17 | Up 2 giờ (healthy) | 59ef6e1c-d4e0-4e58-bb11-d66fbf1f01fc | Thêm |
| infrawatch-prometheus | monitoring-vm-01 | 172.18.0.9 | prom/prometheus:v2.52.0 | Up 2 giờ | 440e5fa6-2c4e-49bb-b49d-8942bf888e41 | Thêm |
| infrawatch-cloud-instance-01 | cloud-instance-01 | 172.18.0.14 | infrawatch-simulation:0.1.0 | Up 56 phút (healthy) | f790ae79-c9c2-4820-8fd3-6f97655464e6 | Thêm |
| infrawatch-cloud-instance-02 | cloud-instance-02 | 172.18.0.5 | infrawatch-simulation:0.1.0 | Up 2 giờ (healthy) | 9d91a05d-4869-442a-bfaa-f3f83e9e0b32 | Thêm |
| infrawatch-dc-node-01 | dc-node-01 | 172.18.0.10 | infrawatch-simulation:0.1.0 | Up 2 giờ (healthy) | fbb37bd4-8287-47b4-bfcb-8f822647be80 | Thêm |
| infrawatch-dc-node-02 | dc-node-02 | 172.18.0.13 | infrawatch-simulation:0.1.0 | Up 2 giờ (healthy) | d676b01e-0a8b-40e6-a0e4-9471e13e6300 | Thêm |

## 4. ID Docker trên VM

| Container | ID runtime đầy đủ |
| --- | --- |
| infrawatch-alertmanager | 35ed387ebd658098d90c4c4455b48794dca8aef2780b5dae6801d9ab894e9c2d |
| infrawatch-backend | 83aeaa46ec1ae8730eed94a678a902a1d38ec6d41fc36b2d036eda4d07de20fd |
| infrawatch-blackbox-exporter | d8309c2251f48d119591f6daffb1b6ede21f4b7e26ba5be6f761d2d948755595 |
| infrawatch-cadvisor | 3b8d6160d22da5ebe5085b1a79872d8ea3eb04b7be2137fa3d411aee230f8472 |
| infrawatch-frontend | 905923ac307a56b406aaf665d82cb125d28dab33d2770276ef353d2ec68eefbd |
| infrawatch-grafana | d6602948040228bb331980ad3460fad391b2eecb106249b8eeb4a8050a599a6f |
| infrawatch-node-exporter | 60dfbb75c62cf1a4cb9c5e19c7630eef544081bd711d2af70bc8c801f596a9f6 |
| infrawatch-postgres-1 | 6cbb730376e6ad5664dff3dab3c8a7e9e54b0b1dabacfd7476b450f3767a701a |
| infrawatch-prometheus | 86d33c9b499b90c04d9d32b2f0eb4db58bfa913fd3ae2a3c83a5908192d83fa3 |
| infrawatch-cloud-instance-01 | 28c5f622575da111dcaded6432d3dcc2b9cf144f077dbf0fd4f3cb75227badab |
| infrawatch-cloud-instance-02 | a75a6e69f92a6a7190303d7006920adcbde5dbd8a2a165ddae8957ebd5d498ed |
| infrawatch-dc-node-01 | 071f140f24ce9db0896fce76ed3401467e238f5c72baf0e8063f13baba40c6b2 |
| infrawatch-dc-node-02 | eeb11ad97c4fc7e8338f653df0919409fd6420c6c506912a70b7cb6e9a9d428a |

## 5. Dịch vụ

| Tên | Môi trường | Node | Container tương ứng | Probe | Endpoint | Cổng nội bộ | Cổng host | probe_success | UUID PostgreSQL | Xử lý |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| infrawatch-backend | local | monitoring-vm-01 | infrawatch-backend | HTTP | http://backend:8000/health | 8000 | 8000 | 1 | 39bc1207-9f9f-4844-b201-d41d225b8bf9 | Thêm |
| infrawatch-frontend | local | monitoring-vm-01 | infrawatch-frontend | HTTP | http://frontend:80/ | 80 | 3000 | 1 | fcd5809d-91be-488d-b526-52c05b3b2e83 | Thêm |
| infrawatch-prometheus | local | monitoring-vm-01 | infrawatch-prometheus | HTTP | http://prometheus:9090/-/healthy | 9090 | 9090 | 1 | ac9e4266-470b-4ff1-8f26-16527b360a0e | Thêm |
| infrawatch-grafana | local | monitoring-vm-01 | infrawatch-grafana | HTTP | http://grafana:3000/api/health | 3000 | 3001 | 1 | 6e6a83fc-2c63-48ae-947a-da7a36d841ac | Thêm |
| cloud-instance-01 | cloud | cloud-instance-01 | infrawatch-cloud-instance-01 | HTTP | http://cloud-instance-01:8001/health | 8001 | — | 1 | 2ff5fec7-64c4-424a-bcd1-054d6c72dc45 | Thêm |
| cloud-instance-02 | cloud | cloud-instance-02 | infrawatch-cloud-instance-02 | HTTP | http://cloud-instance-02:8001/health | 8001 | — | 1 | 0d0b4281-ae49-4672-9a99-fb27666b54d4 | Thêm |
| dc-node-01 | dc | dc-node-01 | infrawatch-dc-node-01 | HTTP | http://dc-node-01:8001/health | 8001 | — | 1 | ea89566c-699b-4b39-860f-9c32937f7c57 | Thêm |
| dc-node-02 | dc | dc-node-02 | infrawatch-dc-node-02 | HTTP | http://dc-node-02:8001/health | 8001 | — | 1 | ea1de405-c178-4bcb-b4f6-74ea51b19f73 | Thêm |
| infrawatch-node-exporter | local | monitoring-vm-01 | infrawatch-node-exporter | TCP | node-exporter:9100 | 9100 | 9100 | 1 | 70e57af7-bbf3-4928-883c-9905a7ebeb20 | Thêm |
| infrawatch-cadvisor | local | monitoring-vm-01 | infrawatch-cadvisor | TCP | cadvisor:8080 | 8080 | 8080 | 1 | 53771c1a-8ef7-4334-8d39-35e3ee3ab6c3 | Thêm |
| infrawatch-alertmanager | local | monitoring-vm-01 | infrawatch-alertmanager | TCP | alertmanager:9093 | 9093 | 9093 | 1 | 938dbf6b-56c0-428c-97e1-dd8b337f9396 | Thêm |
| infrawatch-blackbox-exporter | local | monitoring-vm-01 | infrawatch-blackbox-exporter | TCP | blackbox-exporter:9115 | 9115 | 9115 | 1 | 4c48566f-5287-497b-81c5-60eaa4ecc978 | Thêm |

PostgreSQL được kiểm tra riêng bằng SELECT 1, bind 127.0.0.1:5432. Không có probe Blackbox cho PostgreSQL.

## 6. Prometheus

| Job | Instance | Node ID | Health | Scrape UTC |
| --- | --- | --- | --- | --- |
| prometheus | localhost:9090 | monitoring-vm-01 | UP | 06:42:45.921 |
| node-exporter-local | node-exporter:9100 | monitoring-vm-01 | UP | 06:42:52.561 |
| cadvisor | cadvisor:8080 | monitoring-vm-01 | UP | 06:42:42.454 |
| alertmanager | alertmanager:9093 | monitoring-vm-01 | UP | 06:42:50.847 |
| blackbox-exporter | blackbox-exporter:9115 | monitoring-vm-01 | UP | 06:42:52.393 |
| simulation-exporter | cloud-instance-01:8001 | cloud-instance-01 | UP | 06:42:46.718 |
| simulation-exporter | cloud-instance-02:8001 | cloud-instance-02 | UP | 06:42:47.568 |
| simulation-exporter | dc-node-01:8001 | dc-node-01 | UP | 06:42:49.524 |
| simulation-exporter | dc-node-02:8001 | dc-node-02 | UP | 06:42:46.842 |
| blackbox-http | http://backend:8000/health | monitoring-vm-01 | UP | 06:42:50.961 |
| blackbox-http | http://cloud-instance-01:8001/health | cloud-instance-01 | UP | 06:42:51.900 |
| blackbox-http | http://cloud-instance-02:8001/health | cloud-instance-02 | UP | 06:42:43.811 |
| blackbox-http | http://dc-node-01:8001/health | dc-node-01 | UP | 06:42:46.520 |
| blackbox-http | http://dc-node-02:8001/health | dc-node-02 | UP | 06:42:43.538 |
| blackbox-http | http://frontend:80/ | monitoring-vm-01 | UP | 06:42:39.256 |
| blackbox-http | http://grafana:3000/api/health | monitoring-vm-01 | UP | 06:42:44.642 |
| blackbox-http | http://prometheus:9090/-/healthy | monitoring-vm-01 | UP | 06:42:51.450 |
| blackbox-tcp | alertmanager:9093 | monitoring-vm-01 | UP | 06:42:39.323 |
| blackbox-tcp | blackbox-exporter:9115 | monitoring-vm-01 | UP | 06:42:51.479 |
| blackbox-tcp | cadvisor:8080 | monitoring-vm-01 | UP | 06:42:48.421 |
| blackbox-tcp | node-exporter:9100 | monitoring-vm-01 | UP | 06:42:43.200 |

Nhãn chung gồm site=lab-site-01, cluster=infrawatch-lab và environment theo tên môi trường viết thường. Local dùng provider=local-virtualization trên node-exporter-local. Cloud và DC dùng simulation-exporter, provider=vmware-lab, simulation=true. Cloud có region=lab-region-01, DC có dc=lab-dc-01. Chỉ exporter mô phỏng có workload_mode.

## 7. Nhãn mô phỏng

| Node ID | Vị trí | Source exporter | Workload mode | Source HTTP |
| --- | --- | --- | --- | --- |
| cloud-instance-01 | zone=lab-zone-01 | google-cluster-2019-nab-loghub | replay | simulation-health |
| cloud-instance-02 | zone=lab-zone-02 | normal-baseline | baseline | normal-baseline |
| dc-node-01 | rack=lab-rack-01 | google-cluster-2019-nab-loghub | replay | simulation-health |
| dc-node-02 | rack=lab-rack-02 | normal-baseline | baseline | normal-baseline |

## 8. Kiểm tra khi nạp

- Đối chiếu lại trên đúng database đích. Bốn node Cloud và DC đã trỏ đúng môi trường trong kết quả truy vấn. Dùng environments.id cho nodes.environment_id và services.environment_id. Dùng nodes.id cho containers.node_id.
- Kiểm tra ràng buộc duy nhất, ID Docker và endpoint trước khi thêm. Nếu bản ghi đã tồn tại với UUID khác, xác minh trước khi ghi.
- Chạy hai lần và so sánh UUID. Riêng nhóm demo cần có 3 môi trường, 5 node, 13 container và 12 dịch vụ. Đối chiếu riêng dữ liệu QA để bảo đảm không thay đổi.
