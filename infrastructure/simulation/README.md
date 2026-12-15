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
| cloud-instance-01 | Cloud | Replay dữ liệu Google Cluster đã chuẩn hóa |
| cloud-instance-02 | Cloud | Baseline cố định từ đoạn dữ liệu bình thường |
| dc-node-01 | Data Center | Replay dữ liệu Google Cluster đã chuẩn hóa |
| dc-node-02 | Data Center | Baseline cố định từ đoạn dữ liệu bình thường |

Replay: Mô phỏng workload dựa trên dữ liệu công khai.

Baseline: Mô phỏng workload cơ sở để phục vụ so sánh và kiểm thử.

Replay phát lại lần lượt các mẫu dữ liệu theo timestamp nguồn. Baseline giữ một
giá trị ổn định, được cấu hình từ median của số mẫu bình thường do người vận hành
chọn. Cả hai chỉ mô phỏng workload; không phải metrics CPU/RAM thật của máy chủ.

## 3. Cấu trúc mã nguồn

    InfraWatch/
    |-- docker-compose.yml
    |-- docker-compose.simulation.yml
    |-- infrastructure/
    |   |-- simulation/
    |       |-- Dockerfile
    |       |-- simulation.py
    |       |-- normalize_dataset.py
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
  Exporter HTTP dùng chung, cung cấp replay, baseline, `/health` và `/metrics`.

- normalize_dataset.py:
  Chuyển CSV nguồn đã chọn thành schema replay chuẩn `timestamp,value`.

- datasets/google-cluster/data-public/:
  Chứa `normalized.csv` cục bộ; dữ liệu không được commit lên Git.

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
| Replay data | `/datasets/google-cluster/data-public/normalized.csv` |
| Tốc độ replay mặc định | 1x thời gian nguồn |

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

Prometheus gắn các labels khai báo trong từng target trực tiếp lên metrics.
Với cAdvisor, cấu hình metric relabeling ánh xạ tên container thành `node_id`,
`service_name`, `environment`, `source` và `simulation`; Docker labels không tự
trở thành Prometheus labels.

### 4.3. Nhãn vị trí mô phỏng - Đề xuất M02

| Service | Region | Zone | DC | Rack |
|---|---|---|---|---|
| cloud-instance-01 | lab-region-01 | lab-zone-01 | - | - |
| cloud-instance-02 | lab-region-01 | lab-zone-02 | - | - |
| dc-node-01 | - | - | lab-dc-01 | lab-rack-01 |
| dc-node-02 | - | - | lab-dc-01 | lab-rack-02 |

Các giá trị trên chỉ đại diện cho vị trí logic giả lập,
không phải vị trí Cloud hoặc Data Center thực tế.

Các giá trị vị trí là nhãn logic hiện được cấu hình cho bốn service mô phỏng.

Bảng ánh xạ dự kiến:

| Nhãn hiện tại | Tên trường tương ứng cần thống nhất |
|---|---|
| region | region |
| zone | availability_zone |
| dc | dc_id |
| rack | rack_id |
| node_id | node_id |

Tên trường này là quy ước cho môi trường mô phỏng; không biểu thị hạ tầng thật.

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

### Bước 1: Chuẩn bị dữ liệu và biến môi trường

    mkdir -p datasets/google-cluster/data-public

Tạo `normalized.csv` theo mục 10 và cấu hình `SIMULATION_BASELINE_VALUE` cùng
`SIMULATION_REPLAY_SPEED` trong `.env`. Nếu thiếu dữ liệu replay hoặc baseline
value, service liên quan sẽ không healthy.

### Bước 2: Build Docker Image

    docker compose -p infrawatch-w07-local -f docker-compose.simulation.yml build cloud-instance-01

Cả 4 service sử dụng chung Docker Image ở giai đoạn hiện tại.

### Bước 3: Khởi động toàn bộ service

    bash scripts/start-simulation.sh local

### Bước 4: Kiểm tra trạng thái

    bash scripts/status-simulation.sh local

Kết quả mong đợi: 4 container ở trạng thái healthy khi dữ liệu và biến baseline
đã được cấu hình hợp lệ.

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

    mkdir -p datasets/google-cluster/data-public

Chuẩn bị `normalized.csv` và đặt `SIMULATION_BASELINE_VALUE` cùng
`SIMULATION_REPLAY_SPEED` trong `.env` trên VM trước khi start.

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

    datasets/google-cluster/data-public/

Đường dẫn truy cập trong container:

    /datasets/google-cluster/data-public/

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

Raw dataset chưa được đưa vào repo. Chuẩn hóa dữ liệu theo mục 10; Prometheus đã
gắn các labels `source` và `scenario` cho từng target replay/baseline.

## 8. Kết quả đã kiểm thử

Các kết quả dưới đây được kiểm tra trong môi trường phát triển hiện tại.

| Nội dung | Kết quả |
|---|---|
| Unit/integration tests cho replay, baseline, HTTP và normalize | PASS |
| Docker image build | PASS |
| Docker runtime smoke test cho replay và baseline | PASS |
| Docker Compose gộp và cấu hình Prometheus | PASS |
| Prometheus simulation alert isolation rules | PASS |
| Alertmanager config và receiver cách ly simulation | PASS |
| Chạy 4 service với Google Cluster dataset thật | Chưa chạy - dataset chưa có |
| Triển khai/kiểm thử trên VM | Chưa chạy |

Test Prometheus rule suite có một lỗi `HostMetricsStale` đã tồn tại tại HEAD;
test riêng cho các cảnh báo simulation đã PASS.

## 9. Phạm vi hiện tại

Môi trường hiện tại là nền tảng hạ tầng mô phỏng
phục vụ nhiệm vụ IF-014 của M02.

Đây là bốn container logic trên Docker Compose; không tạo Cloud thật, VM riêng,
Kubernetes hoặc node vật lý. Code replay/baseline và tích hợp monitoring đã có,
nhưng cần dataset thật đã chọn và baseline hợp lệ trước khi 4 service chạy healthy.

Các thông số được ghi là đề xuất M02 cần được thống nhất
với các thành viên liên quan trước khi nghiệm thu chính thức.

## 10. Replay và baseline

### 10.1. Chuẩn bị dữ liệu

Repo không kèm raw dataset và không tự tải dữ liệu. Nên dùng Google ClusterData
2019 (v3): dữ liệu này chỉ được cung cấp qua BigQuery và có kích thước khoảng
2.4 TiB nén, vì vậy **không tải toàn bộ trace về máy**.

#### A. Mở quyền truy cập BigQuery

1. Đọc [hướng dẫn ClusterData 2019 chính thức](https://github.com/google/cluster-data/blob/master/ClusterData2019.md)
   và [notebook phân tích mẫu của Google](https://github.com/google/cluster-data/blob/master/clusterdata_analysis_colab.ipynb).
2. Đăng nhập Google Cloud Console, chọn hoặc tạo một project của bạn, bật billing
   và bật BigQuery API. Dữ liệu nguồn là public; project của bạn dùng để chạy query
   và chịu chi phí BigQuery nếu có.
3. Mở BigQuery SQL workspace. Trước khi chạy, xem bytes estimate của query và đặt
   maximum bytes billed phù hợp. Nếu estimate vượt giới hạn bạn chấp nhận, không
   chạy query. `LIMIT` giới hạn số dòng trả về, **không nhất thiết** giảm lượng
   dữ liệu BigQuery phải scan.

Google yêu cầu người dùng tuân thủ giấy phép [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/);
ghi nguồn Google ClusterData 2019 nếu chia sẻ kết quả.

#### B. Truy vấn một subset dùng lâu dài và demo

Khuyến nghị lấy 24 giờ workload CPU của cell `a`, tổng hợp theo bucket 5 phút.
Tối đa khoảng 288 mẫu, đủ để dùng lại trong dự án và dựng demo; file kết quả vẫn
nhỏ. Có thể đổi `clusterdata_2019_a` sang một cell khác từ `a` đến `h`.

```sql
SELECT
  CAST(FLOOR(start_time / (5 * 60 * 1e6)) * (5 * 60 * 1e6) AS INT64) AS timestamp,
  SUM(average_usage.cpus) AS value
FROM `google.com:google-cluster-data`.clusterdata_2019_a.instance_usage
WHERE (alloc_collection_id IS NULL OR alloc_collection_id = 0)
  AND (end_time - start_time) >= (5 * 60 * 1e6)
  AND start_time >= 0
AND start_time < (24 * 60 * 60 * 1e6)
GROUP BY 1
ORDER BY 1
LIMIT 100000
```

Truy vấn dùng các trường và bảng trong notebook Google: `instance_usage`,
`start_time`, `end_time`, `alloc_collection_id` và `average_usage.cpus`.
`timestamp` ở kết quả này là microseconds tính từ đầu trace; `value` là tổng CPU
usage của cell trong bucket, không phải CPU của một máy thật.

Nếu chỉ cần demo nhanh, đổi giới hạn thời gian trong `WHERE` từ 24 giờ về 6 giờ;
thường sẽ có khoảng 72 mẫu. Dữ liệu hiện có 71 mẫu trong 6 giờ vẫn đủ cho demo
ban đầu.

Sau khi query chạy xong, trong bảng kết quả chọn **Save results → CSV**. Tải CSV
nhỏ đó về máy, ví dụ:

```text
C:\Users\<ten-ban>\Downloads\google-cluster-cell-a-cpu.csv
```

#### C. Chuẩn hóa vào dự án

Từ PowerShell tại thư mục gốc repo, chạy lệnh sau. Thay đường dẫn file và số mẫu
baseline; chọn số mẫu đầu chỉ khi đã xác nhận khoảng đó là bình thường:

```powershell
python infrastructure/simulation/normalize_dataset.py `
  --input "$env:USERPROFILE\Downloads\google-cluster-cell-a-cpu.csv" `
  --output datasets/google-cluster/data-public/normalized.csv `
  --timestamp-column timestamp `
  --value-column value `
  --timestamp-unit microseconds `
  --limit 100000 `
  --baseline-normal-samples 12
```

`12` mẫu tương ứng một giờ nếu mỗi bucket cách nhau 5 phút; chỉ giữ giá trị này
nếu một giờ đầu thật sự là đoạn bình thường. Nếu không, đổi khoảng thời gian query
để phần đầu là đoạn bình thường đã chọn, rồi đặt số mẫu phù hợp.

Script kiểm tra timestamp tăng dần và giá trị hữu hạn/không âm, sau đó tạo
`datasets/google-cluster/data-public/normalized.csv` với đúng hai cột `timestamp,value`.
Nó in median của các mẫu baseline đã chọn; chép giá trị đó vào
`SIMULATION_BASELINE_VALUE` trong `.env`. `SIMULATION_REPLAY_SPEED=1` chạy theo
tốc độ nguồn; tăng giá trị này để replay nhanh hơn.

Không có `normalized.csv` hoặc baseline value hợp lệ thì service tương ứng vẫn
khởi động để xem log, nhưng `/health` trả HTTP 503 và không xuất metrics workload.
Đây là trạng thái lỗi có chủ đích, không tự thay bằng dữ liệu giả. File CSV nằm
dưới `datasets/google-cluster/data-public/` và không được commit.

**Lưu ý chi phí:** Google ghi nhận ClusterData 2019 rất lớn. Ngay cả query trả ít
dòng vẫn có thể scan nhiều dữ liệu; luôn kiểm tra bytes estimate và đặt giới hạn
chi phí trước khi chạy.

### 10.2. Chạy

Trong `.env`, đặt:

- `SIMULATION_REPLAY_SPEED=1` để chạy đúng tốc độ thời gian nguồn; giá trị lớn
  hơn 1 chạy nhanh hơn.
- `SIMULATION_BASELINE_VALUE=<median>` theo kết quả chuẩn hóa.

Exporter dùng cùng image và cổng nội bộ 8001 cho cả bốn container; mỗi container
có DNS/service riêng trong Docker Compose. Không publish cổng 8001 ra host.
Prometheus scrape từng service riêng, còn Blackbox kiểm tra từng `/health`.

### 10.3. Metrics

- `infrawatch_simulation_up`: exporter đã nạp cấu hình và sẵn sàng.
- `infrawatch_simulation_workload_value`: giá trị workload hiện tại.
- `infrawatch_simulation_source_timestamp_seconds`: timestamp nguồn của mẫu replay.
- `infrawatch_simulation_replay_sample_index`: vị trí mẫu hiện tại, bắt đầu từ 0.
- `infrawatch_simulation_replay_eof`: bằng 1 khi replay đã tới mẫu cuối và giữ mẫu đó.
- `infrawatch_simulation_uptime_seconds`: thời gian exporter hoạt động.

Target labels của Prometheus phân biệt `environment`, `site`, `cluster`, `node_id`,
`service_name`, `simulation`, `source`, `scenario` và zone/rack tương ứng. cAdvisor
gắn nhãn container từ tên container để dashboard tài nguyên phân biệt bốn node.
Giá trị `source` là `google-cluster-data` cho replay và `normal-baseline` cho
baseline tính từ đoạn mẫu bình thường đã chọn.

Alert simulation được gắn `simulation="true"`, loại khỏi các rule cảnh báo live và
được Alertmanager chuyển tới receiver rỗng; do đó không gửi Telegram.
