# InfraWatch - Môi trường mô phỏng Cloud và Data Center

## 1. Giới thiệu

- Tuần thực hiện: W07
- Mã nhiệm vụ: IF-014
- Người thực hiện: Trần Xuân Phát (M02 - Infrastructure & DevOps)

Mục đích là xây dựng môi trường gồm 2 Cloud Instance logic
và 2 Data Center Node logic để phục vụ giám sát, cảnh báo
và kiểm thử sự cố trong hệ thống InfraWatch.

Các service được mô phỏng bằng Docker Compose, không yêu cầu
triển khai Cloud thật, Kubernetes hoặc 4 máy ảo riêng biệt.

## 2. Các service mô phỏng

| Service | Môi trường | Vai trò dự kiến |
|---|---|---|
| cloud-instance-01 | Cloud | Replay dữ liệu Google Cluster |
| cloud-instance-02 | Cloud | Baseline |
| dc-node-01 | Data Center | Replay dữ liệu Google Cluster |
| dc-node-02 | Data Center | Baseline |

Replay: Mô phỏng workload dựa trên dữ liệu công khai.

Baseline: Mô phỏng workload cơ sở để phục vụ so sánh và kiểm thử.

Hiện tại, cả 4 service đang sử dụng chương trình Python
thử nghiệm do M02 chuẩn bị để kiểm tra hạ tầng.

M03 sẽ tiếp tục phát triển chức năng Replay và Baseline thực tế.

## 3. Cấu trúc mã nguồn

    InfraWatch/
    |-- docker-compose.yml
    |-- docker-compose.simulation.yml
    |-- infrastructure/
    |   |-- simulation/
    |       |-- Dockerfile
    |       |-- simulation.py
    |       |-- README.md
    |-- datasets/
    |   |-- google-cluster/
    |       |-- data/
    |-- scripts/
        |-- start-simulation.sh
        |-- stop-simulation.sh
        |-- status-simulation.sh

Trong đó:

- docker-compose.yml:
  Cấu hình hệ thống InfraWatch chính.

- docker-compose.simulation.yml:
  Cấu hình bổ sung 4 service mô phỏng.

- Dockerfile:
  Hướng dẫn build Docker Image mô phỏng.

- simulation.py:
  Chương trình thử nghiệm endpoint và Healthcheck.

- datasets/google-cluster/data/:
  Thư mục lưu dữ liệu thực tế do M03 bổ sung sau này.

- start-simulation.sh:
  Khởi động service mô phỏng.

- stop-simulation.sh:
  Dừng service mô phỏng.

- status-simulation.sh:
  Kiểm tra trạng thái service mô phỏng.

## 4. Cấu hình kỹ thuật

### 4.1. Cấu hình chung

| Thông số | Giá trị |
|---|---|
| Docker Image | infrawatch-simulation:0.1.0 |
| Base Image | python:3.12-slim |
| Port nội bộ | 8001 |
| Network | monitoring-network |
| Health endpoint | /health |
| Metrics endpoint | /metrics |
| Host port | Không công khai |
| Người dùng container | Non-root |

Các service giao tiếp thông qua Docker Network và Docker DNS.

Ví dụ địa chỉ truy cập trong cùng network:

    http://cloud-instance-01:8001/metrics
    http://cloud-instance-02:8001/metrics
    http://dc-node-01:8001/metrics
    http://dc-node-02:8001/metrics

### 4.2. Nhãn định danh

Các nhãn cơ bản được sử dụng:

| Label | Ý nghĩa |
|---|---|
| environment | Phân biệt cloud và dc |
| node_id | Mã định danh duy nhất của node |
| service_name | Tên service mô phỏng |
| site | Khu vực triển khai logic |
| cluster | Cụm hệ thống mô phỏng |
| simulation | Xác định đây là môi trường mô phỏng |
| provider | Môi trường triển khai dự kiến |

Giá trị dùng chung:

- site: lab-site-01
- cluster: infrawatch-lab
- simulation: true
- provider: vmware-lab

Docker Labels chưa tự động trở thành Prometheus Labels.
M03 cần thực hiện ánh xạ khi tích hợp Monitoring.

### 4.3. Nhãn vị trí mô phỏng - Đề xuất M02

| Service | Region | Zone | DC | Rack |
|---|---|---|---|---|
| cloud-instance-01 | lab-region-01 | lab-zone-01 | - | - |
| cloud-instance-02 | lab-region-01 | lab-zone-02 | - | - |
| dc-node-01 | - | - | lab-dc-01 | lab-rack-01 |
| dc-node-02 | - | - | lab-dc-01 | lab-rack-02 |

Các giá trị trên chỉ đại diện cho vị trí logic giả lập,
không phải vị trí Cloud hoặc Data Center thực tế.

Cần phối hợp M03, M05 và M06 để thống nhất tên nhãn.

Bảng ánh xạ dự kiến:

| Nhãn hiện tại | Tên trường tương ứng cần thống nhất |
|---|---|
| region | region |
| zone | availability_zone |
| dc | dc_id |
| rack | rack_id |
| node_id | node_id |

Đây là phương án ánh xạ đề xuất, chưa phải quy ước chính thức.

### 4.4. Giới hạn tài nguyên - Đề xuất M02

| Thông số | Mỗi service | Tổng 4 service |
|---|---|---|
| CPU | 0.5 vCPU | 2 vCPU |
| RAM | 256 MiB | 1024 MiB |

Đây là giới hạn sử dụng tài nguyên, không phải tài nguyên
được cấp phát riêng hoặc sử dụng cố định.

M02 đề xuất các giá trị này cho môi trường vận hành thông thường.
Cần phối hợp M06 trước khi thực hiện kiểm thử tải cao.

### 4.5. Healthcheck - Đề xuất M02

| Thông số | Giá trị |
|---|---|
| Endpoint | /health |
| Interval | 30 giây |
| Timeout | 10 giây |
| Retries | 3 lần |
| Start period | 30 giây |

Restart Policy hiện tại: unless-stopped.

Restart Policy unless-stopped đã được M06 xác nhận.

Phiên bản Image, Base Image và người dùng non-root
là các lựa chọn kỹ thuật do M02 chuẩn bị.

## 5. Hướng dẫn sử dụng trên laptop

Yêu cầu:

- Git.
- Docker Desktop hoặc Docker Engine.
- Docker Compose.
- Git Bash hoặc môi trường Bash tương thích.

Thực hiện các lệnh tại thư mục gốc của repository.

### Bước 1: Chuẩn bị thư mục Dataset

    mkdir -p datasets/google-cluster/data

### Bước 2: Build Docker Image

    docker compose -p infrawatch-w07-local -f docker-compose.simulation.yml build cloud-instance-01

Cả 4 service sử dụng chung Docker Image ở giai đoạn hiện tại.

### Bước 3: Khởi động toàn bộ service

    bash scripts/start-simulation.sh local

### Bước 4: Kiểm tra trạng thái

    bash scripts/status-simulation.sh local

Kết quả mong đợi: 4 container ở trạng thái healthy.

### Bước 5: Dừng toàn bộ service

    bash scripts/stop-simulation.sh local

### Bước 6: Bật/tắt độc lập một service

Ví dụ dừng DC Node 01:

    bash scripts/stop-simulation.sh local dc-node-01

Khởi động lại DC Node 01:

    bash scripts/start-simulation.sh local dc-node-01

Kiểm tra riêng DC Node 01:

    bash scripts/status-simulation.sh local dc-node-01

Có thể thay dc-node-01 bằng tên của một trong 4 service.

Các script ghi nhận thời gian UTC, tên thao tác và mã thoát
để hỗ trợ kiểm thử và đối chiếu sự cố.

## 6. Hướng dẫn triển khai trên VM Ubuntu Server

Phương án triển khai sử dụng Docker Compose Overlay.

File docker-compose.simulation.yml được kết hợp với
docker-compose.yml của hệ thống chính.

Cần thống nhất với nhóm trước khi thực hiện trên VM chung.

### Bước 1: Chuẩn bị thư mục Dataset

    mkdir -p datasets/google-cluster/data

### Bước 2: Kiểm tra cấu hình Compose

    sudo docker compose -p infrawatch -f docker-compose.yml -f docker-compose.simulation.yml config --quiet

Sử dụng file .env phù hợp với môi trường VM hiện có.

### Bước 3: Build Docker Image mô phỏng

    sudo docker compose -p infrawatch -f docker-compose.yml -f docker-compose.simulation.yml build cloud-instance-01

### Bước 4: Khởi động 4 service mô phỏng

    bash scripts/start-simulation.sh vm

### Bước 5: Kiểm tra trạng thái

    bash scripts/status-simulation.sh vm

### Bước 6: Dừng 4 service mô phỏng khi cần

    bash scripts/stop-simulation.sh vm

Lưu ý:

- Không sử dụng docker compose down đối với stack chung.
- Không khởi động lại toàn bộ hệ thống nếu không cần thiết.
- Không chạy đồng thời chế độ local và vm trên cùng Docker Engine
  vì các container sử dụng tên cố định.
- Các script được thiết kế để chỉ thao tác trên 4 service mô phỏng.
- Cần build Image trước khi sử dụng script start.

Phương án triển khai trên VM chưa được kiểm thử thực tế.

## 7. Hướng dẫn sử dụng Dataset

Dataset dự kiến: Google Cluster Workload Traces.

Thư mục lưu dữ liệu trên máy chủ:

    datasets/google-cluster/data/

Đường dẫn truy cập trong container:

    /datasets/google-cluster/data/

| Service | Quyền truy cập Dataset |
|---|---|
| cloud-instance-01 | Read-only |
| cloud-instance-02 | Không mount |
| dc-node-01 | Read-only |
| dc-node-02 | Không mount |

Hai service Replay chỉ được phép đọc dữ liệu,
không được chỉnh sửa dữ liệu nguồn.

Thư mục data/ được bỏ qua bởi Git Ignore hiện có.

Không commit Dataset thô dung lượng lớn lên GitHub.

Cấu trúc thư mục và đường dẫn mount là đề xuất của M02.
M03 phụ trách lựa chọn dữ liệu và triển khai Replay Exporter.

Chỉ bổ sung nhãn source và scenario khi Replay thực tế
được triển khai và các giá trị tương ứng đã được thống nhất.

## 8. Kết quả đã kiểm thử

Các kết quả dưới đây được thực hiện trên laptop
bằng Docker Desktop.

| Nội dung | Kết quả |
|---|---|
| Build Docker Image | PASS |
| Khởi động 4 service | PASS |
| Healthcheck 4 service | PASS |
| Docker Network và DNS | PASS |
| Truy cập endpoint /health | PASS |
| Truy cập endpoint /metrics | PASS |
| Giới hạn CPU và RAM | PASS |
| Nhãn định danh | PASS |
| Bật/tắt độc lập | PASS |
| Bật/tắt đồng thời | PASS |
| Compose Overlay sau khi bổ sung Dataset | PASS |
| Timestamp UTC | PASS |
| Đọc dữ liệu từ Bind Mount | PASS |
| Chặn ghi vào Dataset read-only | PASS |
| Git Ignore thư mục dữ liệu | PASS |

Kết quả trên xác nhận hạ tầng mô phỏng cơ bản hoạt động.

Chưa xác nhận Prometheus scrape metrics thực tế,
chưa kiểm thử tải và chưa nghiệm thu hệ thống trên VM.

## 9. Phạm vi trách nhiệm và phương án phối hợp

### M02 - Infrastructure & DevOps

Phụ trách:

- Xây dựng Docker Image và Docker Compose Overlay.
- Cấu hình Network, Labels, Healthcheck và giới hạn tài nguyên.
- Chuẩn bị Bind Mount Dataset.
- Viết script vận hành.
- Kiểm thử hạ tầng trên laptop.
- Bàn giao mã nguồn qua GitHub.
- Triển khai trên VM sau khi thống nhất với nhóm.

Phối hợp với:

- M03: Tích hợp các service vào hệ thống giám sát.
- M05: Thống nhất metadata và định danh node.
- M06: Thống nhất tài nguyên, kiểm tra Restart Policy và phối hợp kiểm thử.
- Leader: Thống nhất phương án tích hợp và triển khai chung.

### M03 - Monitoring

- Phát triển Replay Exporter và Baseline.
- Lựa chọn Dataset Google Cluster.
- Tích hợp Prometheus, cAdvisor và Blackbox Exporter.
- Phối hợp M02 để thống nhất endpoint, network và labels.
- Phối hợp M05 để thống nhất metrics và metadata.
- Phối hợp M06 để kiểm thử giám sát và cảnh báo.

### M05 - Backend

- Phối hợp M02 để thống nhất metadata Cloud và Data Center.
- Phối hợp M02 và M03 để thống nhất ánh xạ labels.
- Phối hợp M03 để tích hợp dữ liệu giám sát vào Backend
  và liên kết với metadata trong Database.

### M06 - QA và Testing

- Phối hợp M02 để xác nhận giới hạn CPU/RAM.
- Phối hợp M02 kiểm tra Restart Policy đã được xác nhận.
- Phối hợp M02 để chuẩn bị Snapshot VM và yêu cầu an toàn.
- Phối hợp M02 và M03 để xây dựng kịch bản Chaos Testing.
- Phối hợp M02 và M03 để đối chiếu thời gian phát sinh
  sự cố, phát hiện sự cố và cảnh báo.

Nội dung phối hợp trên là phương án đề xuất của M02,
không thay thế kế hoạch phân công chính thức của nhóm.

## 10. Tiến độ và công việc còn lại

### Đã thực hiện

- [x] Dựng 2 Cloud Instance logic.
- [x] Dựng 2 Data Center Node logic.
- [x] Cấu hình Docker Network và Healthcheck.
- [x] Cấu hình Labels và giới hạn tài nguyên.
- [x] Viết script bật/tắt và kiểm tra trạng thái.
- [x] Kiểm thử độc lập và đồng thời 4 service.
- [x] Chuẩn bị Dataset Bind Mount read-only.
- [x] Chuẩn bị tài liệu hướng dẫn.

### Chưa hoàn thành

- [x] Kiểm tra lại Compose Overlay sau khi bổ sung Dataset.
- [x] Kiểm thử tổng thể lần cuối trên laptop.
- [ ] Commit và push mã nguồn lên GitHub.
- [ ] Bàn giao cho M03.
- [ ] Tích hợp Replay Exporter và Baseline.
- [ ] Thống nhất Labels và metadata với M03, M05, M06.
- [ ] Tích hợp hệ thống Monitoring.
- [ ] Triển khai trên VM chung.
- [ ] Phối hợp kiểm thử và nghiệm thu.

## 11. Phạm vi hiện tại

Môi trường hiện tại là nền tảng hạ tầng mô phỏng
phục vụ nhiệm vụ IF-014 của M02.

Chưa phải hệ thống Cloud Simulation và Data Center
Multi-node hoàn chỉnh đã tích hợp toàn bộ chức năng.

Các thông số được ghi là đề xuất M02 cần được thống nhất
với các thành viên liên quan trước khi nghiệm thu chính thức.