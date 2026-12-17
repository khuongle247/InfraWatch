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
| cloud-instance-01 | Cloud Instance logic | Replay; `region/zone` riêng |
| cloud-instance-02 | Cloud Instance logic | Baseline; `region/zone` riêng |
| dc-node-01 | Data Center Node logic | Replay; `dc/rack` riêng |
| dc-node-02 | Data Center Node logic | Baseline; `dc/rack` riêng |

Replay: Mô phỏng workload dựa trên dữ liệu công khai.

Baseline: Mô phỏng workload cơ sở để phục vụ so sánh và kiểm thử.

Replay phát lại lần lượt các mẫu dữ liệu theo timestamp nguồn. Baseline giữ một
giá trị ổn định, được cấu hình từ median của số mẫu bình thường do người vận hành
chọn. Cả hai chỉ mô phỏng workload; không phải metrics CPU/RAM thật của máy chủ.
Profile Cloud/DC và replay/baseline là hai chiều độc lập: profile mô tả loại
entity/topology; replay hoặc baseline mô tả nguồn workload. Hai service replay
dùng hai file riêng: Cloud kết hợp Google cell A, NAB và OpenStack LogHub; DC
kết hợp Google cell B và BGL LogHub. Việc tách file phục vụ so sánh trong lab,
không có nghĩa dữ liệu nguồn là telemetry thật của Cloud hoặc Data Center.

Entity Cloud/DC và trạng thái của chúng đều là logic mô phỏng trên cùng VMware
host. Google ClusterData cung cấp chuỗi workload tổng hợp, không phải telemetry
riêng của bốn instance/node.

## 3. Cấu trúc mã nguồn

    InfraWatch/
    |-- docker-compose.yml
    |-- docker-compose.simulation.yml
    |-- infrastructure/
    |   |-- simulation/
    |       |-- Dockerfile
    |       |-- simulation.py
    |       |-- build_domain_datasets.py
    |       |-- normalize_dataset.py
    |       |-- README.md
    |-- datasets/
    |   |-- google-cluster/
    |   |-- nab/
    |   |-- loghub/
    |   |-- cloud/
    |   |-- dc/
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

- build_domain_datasets.py:
  Kết hợp sáu input public thành `datasets/cloud/cloud.csv` và
  `datasets/dc/dc.csv`.

- datasets/cloud/ và datasets/dc/:
  Chứa hai file CSV được Compose mount read-only vào service replay tương ứng.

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
| Replay data | Cloud: `/datasets/cloud/cloud.csv`; DC: `/datasets/dc/dc.csv` |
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
| entity_type | Loại entity logic: `cloud_instance` hoặc `dc_node` |
| workload_mode | Vai trò workload: `replay` hoặc `baseline` |

Giá trị dùng chung:

- site: lab-site-01
- cluster: infrawatch-lab
- simulation: true
- provider: vmware-lab
- entity_type: cloud_instance hoặc dc_node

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

    python infrastructure/simulation/build_domain_datasets.py

Cần có đủ sáu input theo `datasets/README.md`. Các service baseline đọc CSV
domain tương ứng và tự tính snapshot median lúc khởi động; không cần khai báo
giá trị baseline thủ công trong `.env`. Nếu thiếu CSV, service không healthy.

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

### Bước 1: Chuẩn bị Dataset

    python infrastructure/simulation/build_domain_datasets.py

Đảm bảo đã đặt sáu input theo `datasets/README.md`. Chỉ cần cấu hình
`SIMULATION_REPLAY_SPEED` trong `.env`; baseline Cloud/DC được tính riêng từ
CSV tương ứng.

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

Đặt sáu input public đúng vị trí trong `datasets/` rồi chạy
`python infrastructure/simulation/build_domain_datasets.py`. Script tạo hai
file replay riêng; hướng dẫn và cách ánh xạ xem tại `datasets/README.md`.

| Service | File trong host | File trong container | Quyền |
|---|---|---|---|
| cloud-instance-01 | `datasets/cloud/cloud.csv` | `/datasets/cloud/cloud.csv` | Read-only |
| cloud-instance-02 | Không dùng dataset | - | Không mount |
| dc-node-01 | `datasets/dc/dc.csv` | `/datasets/dc/dc.csv` | Read-only |
| dc-node-02 | Không dùng dataset | - | Không mount |

Hai service replay chỉ đọc file đầu ra tương ứng. Không sửa file raw khi tạo
dataset. Các file đầu ra được tạo lại từ input và không nên commit; kiểm tra
`.gitignore` trước khi thêm dữ liệu vào Git.

Với `simulation-exporter`, Prometheus gắn
`source="google-cluster-2019-nab-loghub"` cho replay và
`source="normal-baseline"` cho baseline. cAdvisor dùng `source="docker-cadvisor"`
vì metric của nó đo container đang chạy; Blackbox dùng `source="simulation-health"`.
Nhãn `simulation="true"` luôn phân biệt các entity mô phỏng với telemetry live.

## 8. Kết quả đã kiểm thử

Các kết quả dưới đây được kiểm tra trong môi trường phát triển hiện tại.

| Nội dung | Kết quả |
|---|---|
| Test tạo dataset, exporter replay/baseline và HTTP | PASS (18 tests) |
| Hai CSV từ sáu input | PASS, mỗi file 287 mẫu; cả hai nạp thành công vào exporter |
| Docker Compose và Grafana dashboard JSON | PASS; Compose hợp lệ, dashboard có 26 panel/ID duy nhất |
| Prometheus config, rules và simulation alert tests | PASS bằng `promtool` |
| Prometheus replay targets | PASS, 4/4 target UP; hai replay container healthy |
| Triển khai/kiểm thử trên VM | Chưa chạy |

Test Prometheus rule suite có một lỗi `HostMetricsStale` đã tồn tại tại HEAD;
test riêng cho các cảnh báo simulation đã PASS.

## 9. Phạm vi hiện tại

Môi trường hiện tại là nền tảng hạ tầng mô phỏng
phục vụ nhiệm vụ IF-014 của M02.

Đây là bốn container logic trên Docker Compose; không tạo Cloud thật, VM riêng,
Kubernetes hoặc node vật lý. Sáu input public được ghép thành hai dataset replay
riêng; cả hai chỉ là dữ liệu mô phỏng đã chuẩn hóa, không phải telemetry của
Cloud/DC thật. Cần cấu hình baseline hợp lệ trước khi cả bốn service chạy healthy.

Các thông số được ghi là đề xuất M02 cần được thống nhất
với các thành viên liên quan trước khi nghiệm thu chính thức.

## 10. Replay và baseline

### 10.1. Chuẩn bị dữ liệu

Script không tự tải dữ liệu. Workspace hiện có sáu file mẫu từ Google ClusterData
2019, NAB và LogHub; danh sách input và cách chạy bộ tổng hợp nằm trong
`datasets/README.md`. Nếu cần lấy lại Google ClusterData 2019 (v3), dữ liệu chỉ
được cung cấp qua BigQuery và có kích thước khoảng 2.4 TiB nén, vì vậy
**không tải toàn bộ trace về máy**.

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
  SUM(average_usage.cpus) AS cpu_usage,
  SUM(average_usage.memory) AS memory_usage
FROM `google.com:google-cluster-data`.clusterdata_2019_a.instance_usage
WHERE (alloc_collection_id IS NULL OR alloc_collection_id = 0)
  AND (end_time - start_time) >= (5 * 60 * 1e6)
  AND start_time >= 0
AND start_time < (24 * 60 * 60 * 1e6)
GROUP BY 1
ORDER BY 1
LIMIT 100000
```

Truy vấn dùng các trường trong notebook Google: `instance_usage`,
`start_time`, `end_time`, `alloc_collection_id`, `average_usage.cpus` và
`average_usage.memory`. `timestamp` là microseconds tính từ đầu trace;
`cpu_usage` và `memory_usage` là tổng usage theo source units của cell trong
bucket. Không chuyển đổi hay gọi các giá trị này là GCU, core, phần trăm hoặc
bytes. Đây là dữ liệu workload cấp cell, không phải CPU/RAM đo trên từng Cloud
Instance hay DC Node.

Nếu chỉ cần demo nhanh, đổi giới hạn thời gian trong `WHERE` từ 24 giờ về 6 giờ;
thường sẽ có khoảng 72 mẫu. Dữ liệu hiện có 71 mẫu trong 6 giờ vẫn đủ cho demo
ban đầu.

Sau khi query chạy xong, trong bảng kết quả chọn **Save results → CSV**. Tải CSV
nhỏ đó về máy, ví dụ:

```text
C:\Users\<ten-ban>\Downloads\google-cluster-cell-a-cpu.csv
```

#### C. Chuẩn hóa riêng Google-only (tùy chọn)

`normalize_dataset.py` vẫn có thể tạo một trace Google-only theo schema canonical để
kiểm thử riêng. File `normalized.csv` này **không còn được các service Compose
hiện tại dùng**. Thay đường dẫn file và số mẫu baseline; chọn số mẫu đầu chỉ khi
đã xác nhận khoảng đó là bình thường:

```powershell
python infrastructure/simulation/normalize_dataset.py `
  --input "$env:USERPROFILE\Downloads\google-cluster-cell-a-cpu.csv" `
  --output datasets/google-cluster/data-public/normalized.csv `
  --timestamp-column timestamp `
  --value-column cpu_usage `
  --additional-value-column memory_usage `
  --timestamp-unit microseconds `
  --limit 100000 `
  --baseline-normal-samples 12
```

`12` mẫu tương ứng một giờ nếu mỗi bucket cách nhau 5 phút; chỉ giữ giá trị này
nếu một giờ đầu thật sự là đoạn bình thường. Nếu không, đổi khoảng thời gian query
để phần đầu là đoạn bình thường đã chọn, rồi đặt số mẫu phù hợp.

Script kiểm tra timestamp tăng dần và các giá trị hữu hạn/không âm, sau đó tạo
`datasets/google-cluster/data-public/normalized.csv` với các cột
`timestamp,cpu_usage,memory_usage`. Median in ra chỉ là tham khảo; các service
baseline Cloud/DC tính snapshot trực tiếp từ CSV domain, không đọc median thủ
công từ `.env`. `SIMULATION_REPLAY_SPEED=1` chạy theo tốc độ nguồn; tăng giá trị
này để replay nhanh hơn.

Trace mới cần cột `timestamp,cpu_usage`; `memory_usage` có thể để trống nếu
nguồn không cung cấp. Các CSV Cloud/DC do builder tạo luôn dùng schema mới.

#### D. Tạo hai dataset replay Cloud/DC hiện dùng

Đặt sáu input theo `datasets/README.md`, sau đó chạy ở PowerShell từ thư mục gốc:

```powershell
python infrastructure/simulation/build_domain_datasets.py
```

Kết quả là `datasets/cloud/cloud.csv` và `datasets/dc/dc.csv`, mỗi file có
287 mẫu trên trục replay Google 24 giờ. Cloud giữ CPU/RAM từ cell A và thêm
NAB disk/network cùng các thống kê OpenStack LogHub. DC giữ CPU/RAM từ cell B
và thêm thống kê severity/anomaly của BGL LogHub. NAB và LogHub được co giãn
tuyến tính lên trục 24 giờ; đây chỉ là căn chỉnh tổng hợp để demo, không đồng bộ
thời gian thực hay khẳng định các nguồn đo cùng một hệ thống.

Không có một trong sáu file đầu vào, file CSV tương ứng sẽ không được tạo/cập
nhật và service replay liên quan sẽ không healthy. Script báo rõ file hoặc cột
bị thiếu; không tạo dữ liệu thay thế.

**Lưu ý chi phí:** Google ghi nhận ClusterData 2019 rất lớn. Ngay cả query trả ít
dòng vẫn có thể scan nhiều dữ liệu; luôn kiểm tra bytes estimate và đặt giới hạn
chi phí trước khi chạy.

### 10.2. Chạy

Trong `.env`, đặt:

- `SIMULATION_REPLAY_SPEED=1` để chạy đúng tốc độ thời gian nguồn; giá trị lớn
  hơn 1 chạy nhanh hơn.

Exporter dùng cùng image và cổng nội bộ 8001 cho cả bốn container; mỗi container
có DNS/service riêng trong Docker Compose. Các baseline node mount read-only CSV
của domain tương ứng và tính median từng metric từ mẫu tham chiếu bình thường.
Không publish cổng 8001 ra host.
Prometheus scrape từng service riêng, còn Blackbox kiểm tra từng `/health`.

### 10.3. Metrics

- `infrawatch_simulation_up`: exporter đã nạp cấu hình và sẵn sàng.
- `infrawatch_simulation_workload_cpu_usage` và `infrawatch_simulation_workload_memory_usage`: workload CPU/RAM tổng hợp cấp cell, giữ source units, không phải metric tài nguyên của container.
- `infrawatch_simulation_nab_disk_write_bytes_peak` và `infrawatch_simulation_nab_network_in_bytes_peak`: giá trị cao nhất trong mỗi khoảng mẫu NAB được ánh xạ; không phải disk/network đo trên Cloud instance.
- `infrawatch_simulation_loghub_event_count`, `infrawatch_simulation_loghub_warning_count`, `infrawatch_simulation_loghub_error_count`: số log OpenStack (Cloud) hoặc BGL (DC) được ánh xạ vào khoảng replay.
- `infrawatch_simulation_loghub_fatal_count` và `infrawatch_simulation_loghub_anomaly_count`: severity và nhãn bất thường của BGL LogHub (DC).
- `infrawatch_simulation_loghub_http_request_count`, `infrawatch_simulation_loghub_http_4xx_count`, `infrawatch_simulation_loghub_http_5xx_count` và `infrawatch_simulation_loghub_http_latency_seconds`: số request/status và latency đọc từ OpenStack LogHub; không phải Blackbox probe live.
- `infrawatch_simulation_entity_available`: khả dụng logic của Cloud Instance hoặc DC Node (`1` healthy, `0` unavailable trong scenario).
- `infrawatch_simulation_scenario_info`: scenario đang bật, dạng one-hot; không phải telemetry của hạ tầng thật.
- `infrawatch_simulation_disk_pressure_bytes`: kích thước file test ghi trong filesystem writable của container; chỉ phục vụ diễn tập disk-pressure có giới hạn, không thay cho disk usage của host.
- `infrawatch_simulation_source_timestamp_seconds`: timestamp nguồn của mẫu replay.
- `infrawatch_simulation_replay_sample_index`: vị trí mẫu hiện tại, bắt đầu từ 0.
- `infrawatch_simulation_replay_eof`: bằng 1 khi replay đã tới mẫu cuối và giữ mẫu đó.
- `infrawatch_simulation_uptime_seconds`: thời gian exporter hoạt động.
- `infrawatch_simulation_workload_fault_active`: cho biết overlay workload có đang bật hay không; overlay tự hết hạn và không ghi sửa CSV.

NAB disk/network và LogHub counts/latency là dữ liệu benchmark/log lịch sử được
đưa lên cùng trục replay 24 giờ; chúng không phải metric đo thực tế của Cloud/DC.
Uptime, tình trạng endpoint và tài nguyên container đang chạy được theo dõi riêng
bởi Prometheus, Node Exporter, cAdvisor và Blackbox.

### 10.3.1. Workload alerts và ngưỡng tham chiếu

Workload alerts dùng `for: 30s`, severity `warning` và chỉ chọn target
`simulation="true"`. Các ngưỡng dưới đây bằng giá trị lớn nhất trong reference
bình thường nên mẫu bằng đúng ngưỡng không firing; fault overlay phải vượt
ngưỡng. CPU/RAM tham chiếu toàn bộ 287 mẫu Google của từng domain. Với DC,
thống kê BGL loại các bucket có `log_anomaly_count > 0` khỏi reference bình
thường, còn lại 249 bucket.

| Alert | Phạm vi và điều kiện |
|---|---|
| `SimulationWorkloadCpuHigh` | Cloud `cpu_usage > 3967.06189156`; DC `cpu_usage > 4585.47689152` (source units). |
| `SimulationWorkloadMemoryHigh` | Cloud `memory_usage > 2812.87496662`; DC `memory_usage > 3462.8265295` (source units, không phải bytes). |
| `SimulationWorkloadLogErrorsHigh` | Cloud log errors `> 0`; DC log errors `> 39` trên mỗi bucket. |
| `CloudWorkloadDiskWriteHigh` | NAB disk-write peak `> 547457000`; không phải disk-full alert. |
| `CloudWorkloadNetworkInHigh` | NAB network-in peak `> 245126000`; không phải live throughput. |
| `CloudWorkloadHttpErrorsHigh` | HTTP 4xx count `> 1` hoặc 5xx count `> 0`, chỉ khi request count `> 0`. |
| `CloudWorkloadHttpLatencyHigh` | LogHub HTTP latency `> 0.5021981` giây. |
| `DCWorkloadFatalEventsHigh` | BGL fatal count `> 15` trên mỗi bucket bình thường. |
| `DCWorkloadAnomaliesHigh` | BGL anomaly label count `> 0`; bucket có anomaly là positive event. |

Ngưỡng được lấy từ các CSV replay hiện có để không firing trên reference.
CSV có bucket 300 giây; `for: 30s` biểu thị thời gian Prometheus cần giữ điều
kiện trên metric mô phỏng, không chứng minh sự cố nguồn kéo dài đúng 30 giây.
`log_warning_count` chưa có alert riêng. Alert cAdvisor vẫn tách biệt để theo
dõi tài nguyên container thực tế.

### 10.3.2. Fault overlay có giới hạn

Script `.\scripts\simulate-cloud-dc-fault.ps1` chỉ áp dụng workload overlay lên
baseline node 02; CPU/memory còn có mode container riêng qua cAdvisor. HTTP/NAB
chỉ hỗ trợ Cloud, fatal/anomaly chỉ hỗ trợ DC. Endpoint `/control/fault` từ
chối request không phải loopback, chỉ cho phép một fault đang hoạt động, giới
hạn thời gian tối đa 300 giây và tự khôi phục khi hết hạn.

Node Exporter cung cấp CPU/RAM/disk/network/uptime của VMware lab host; cAdvisor
đo CPU/RAM/network/uptime của từng Docker container. Các metrics cAdvisor có
topology labels Cloud (`region/zone`) hoặc DC (`dc/rack`) lấy từ Compose labels.
Blackbox kiểm tra `/health` từng service. Container filesystem tổng không được
cAdvisor cung cấp ổn định trong cấu hình Docker Desktop hiện tại, nên disk test
dùng file scratch 64 MiB có giới hạn và metric riêng; disk host vẫn theo dõi bằng
Node Exporter.

Target labels của Prometheus phân biệt `environment`, `entity_type`, `site`,
`cluster`, `node_id`, `service_name`, `simulation`, `source`, `workload_mode`
và region/zone hoặc dc/rack tương ứng. cAdvisor gắn nhãn container từ tên
container; `source="docker-cadvisor"` biểu thị metric tài nguyên container,
không phải nguồn workload. Với `simulation-exporter`, `source` là
`google-cluster-2019-nab-loghub` cho replay và `normal-baseline` cho baseline.

Alert mô phỏng được gắn `simulation="true"` và không bị trộn với rule live.
Alertmanager chuyển các alert này tới Telegram; cần cấu hình bot token và chat ID
trong `.env`, thêm bot vào chat, rồi áp dụng cấu hình bằng Docker Compose.
Khi container mô phỏng thực sự dừng, các alert riêng `CloudSimulationServiceDown`
hoặc `DCSimulationServiceDown` dựa trên Blackbox probe sẽ được gửi.

### 10.4. Profile và kịch bản khả dụng Cloud/DC

Mỗi service khai báo `SIMULATION_PROFILE` (`cloud_instance` hoặc `dc_node`).
`SIMULATION_SCENARIO` dùng cho lỗi riêng từng instance/node; lỗi theo zone/rack
được chọn bằng selector dùng chung bên dưới. Các scenario exporter có thể xuất:

| Profile | Scenario | Giá trị availability |
|---|---|---:|
| `cloud_instance` | `healthy` / `zone-unavailable` / `instance-unavailable` | 1 / 0 / 0 |
| `dc_node` | `healthy` / `rack-unavailable` / `node-unavailable` | 1 / 0 / 0 |

`zone-unavailable` và `rack-unavailable` là scenario kết quả của selector
failure-domain, không phải giá trị đặt trực tiếp trong `SIMULATION_SCENARIO`.

Để mô phỏng Cloud Instance 01 không khả dụng, đặt trong `.env`:

```dotenv
CLOUD_INSTANCE_01_SCENARIO=instance-unavailable
```

Sau đó chỉ tạo lại service đó:

```bash
docker compose -p infrawatch -f docker-compose.yml -f docker-compose.simulation.yml up -d --force-recreate cloud-instance-01
```

Để diễn tập DC Node 01 riêng lẻ, đặt `DC_NODE_01_SCENARIO=node-unavailable` rồi tạo lại
`dc-node-01` bằng cùng lệnh và thay tên service. Khôi phục mỗi kịch bản bằng cách
đặt giá trị tương ứng về `healthy` rồi tạo lại đúng service.

Để diễn tập lỗi theo failure domain, cấu hình một selector chung trong `.env`:

```dotenv
CLOUD_UNAVAILABLE_ZONE=lab-zone-01
DC_UNAVAILABLE_RACK=lab-rack-01
```

Sau đó tạo lại bốn service mô phỏng. Chỉ instance thuộc zone đã chọn hoặc node
thuộc rack đã chọn chuyển sang unavailable. Để tắt, để selector rỗng và tạo lại
các service. Scenario lỗi riêng từng instance/node được ưu tiên nếu cấu hình
đồng thời với selector domain.

Sau một chu kỳ cảnh báo 30 giây, Prometheus tạo `CloudInstanceUnavailable` /
`DCNodeUnavailable` cho lỗi từng entity, hoặc `CloudZoneUnavailable` /
`DCRackUnavailable` cho lỗi theo zone/rack. Kịch bản chỉ đổi
`infrawatch_simulation_entity_available`; `/health`, `/metrics` và scrape target
vẫn UP. Nếu exporter thực sự dừng, `up`/Blackbox mới báo tình trạng scrape/service.

Kiểm tra bằng PromQL:

```promql
infrawatch_simulation_entity_available{simulation="true"}
infrawatch_simulation_scenario_info{simulation="true"}
ALERTS{alertname=~"CloudInstanceUnavailable|DCNodeUnavailable|CloudZoneUnavailable|DCRackUnavailable"}
```

Các giá trị `provider=vmware-lab`, region/zone và dc/rack ở đây là labels logic
phục vụ demo, không đại diện cho provider Cloud thật hay rack vật lý.

### Diễn tập tài nguyên trong container

Trên Windows PowerShell, chạy `.\scripts\simulate-cloud-dc-fault.ps1`,
chọn môi trường/node, rồi chọn:

- `cpu`: tải CPU bên trong container, được giới hạn bởi quota 0.5 core.
- `disk`: ghi tối đa 64 MiB vào file test trong container rồi xóa khi kết thúc.
- `container-down`: dừng container, kiểm tra endpoint qua Blackbox, rồi tự khởi động lại.
- `logical`: đổi trạng thái zone/rack mô phỏng; exporter vẫn trả lời.

CPU/RAM alerts lấy từ cAdvisor; disk test alert lấy từ metric file scratch; endpoint
alert lấy từ Blackbox. Mỗi alert được gắn `simulation=true` và route tới Telegram.

### 10.5. Kết quả kiểm tra triển khai

Đã xác nhận `python -m unittest tests.integration.test_simulation_exporter -v`
(11 tests), Prometheus config/rules bằng `promtool`, rule tests, `docker compose
-f docker-compose.yml -f docker-compose.simulation.yml config --quiet`, và cấu
trúc JSON của Grafana dashboard. Runtime smoke test ngày 2026-12-15 xác nhận cả
bốn container healthy, `/health` trả 200, `/metrics` có workload và availability,
Prometheus scrape `4/4` targets và có đủ workload/scenario/availability series,
Blackbox probe `4/4` thành công; hai alert Cloud/DC được nạp và Grafana
`/api/health` trả `ok`.

Frontend Vitest/build chưa chạy vì môi trường hiện không có Node.js hoặc
`frontend/node_modules`. Cần chạy lại bước này sau khi Node.js được cài đặt để
xác nhận frontend Vitest/build.
