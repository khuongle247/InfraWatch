# InfraWatch Backend Service

Dịch vụ Backend xây dựng trên nền tảng **FastAPI (Python 3.11+)**, đóng vai trò là cầu nối xử lý nghiệp vụ, tích hợp với Prometheus API, Alertmanager và cung cấp REST API cho Web Dashboard.

## 1. Cấu trúc thư mục

```text
backend/
├── app/
│   ├── main.py              # Điểm khởi chạy ứng dụng FastAPI (Entry point)
│   ├── core/                # Cấu hình hệ thống (Settings) và Logging
│   │   ├── config.py
│   │   └── logging.py
│   ├── api/                 # Định tuyến API
│   │   └── v1/
│   │       ├── router.py    # Router tổng hợp của v1 API
│   │       └── endpoints/   # Các controller theo từng resource (metrics, hosts, alerts)
│   ├── services/            # Tầng xử lý nghiệp vụ (Business Logic)
│   ├── integrations/        # Tầng giao tiếp hệ thống bên ngoài (Prometheus, Grafana)
│   │   ├── prometheus/      # Client truy vấn PromQL
│   │   └── grafana/         # Tích hợp Grafana iframe/embed API
│   ├── schemas/             # Pydantic models (Data validation & serialization)
│   └── utils/               # Helper functions
├── tests/                   # Unit test và API test (pytest)
├── requirements.txt         # Quản lý thư viện Python
├── Dockerfile               # Đóng gói container backend
└── .env.example             # Biến môi trường mẫu cho backend
```

## 2. Hướng dẫn chạy cục bộ (Local Development)

```bash
# Tạo và kích hoạt môi trường ảo Python
python -m venv venv
# Windows:
.\venv\Scripts\activate
# Linux/macOS:
source venv/bin/activate

# Cài đặt thư viện
pip install -r requirements.txt

# Hoàn tất migration theo mục 3 trước lần chạy API đầu tiên
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`
- Health check: `http://localhost:8000/health`

## 3. PostgreSQL và migrations

Sao chép `.env.example` thành `.env` trong thư mục `backend` và đặt `DATABASE_URL`
trỏ tới PostgreSQL. Với Docker Compose, cấp URL qua môi trường hoặc file `.env`
ở thư mục gốc. Host trong URL phải truy cập được từ container backend.
Alembic CLI yêu cầu `ALEMBIC_DATABASE_URL` trong môi trường tiến trình.
`history` và `heads` xem lịch sử mà không cần URL. Dùng
`python -m alembic current -v` để xác nhận đích trước khi chạy migration.
Với Compose development, truyền biến đã đặt trên host bằng
`docker compose run --rm -e ALEMBIC_DATABASE_URL backend python -m alembic current -v`.
CLI chặn database legacy `InfraWatch` để tránh thao tác nhầm.

Với database đã có bảng, đối chiếu schema và thử nâng cấp trên bản sao trước.
Baseline `0001_inventory` tạo mới 14 bảng nghiệp vụ cùng các constraint.
Chỉ dùng `stamp 0001_inventory` khi catalog và dữ liệu đã tương thích với
baseline, bao gồm các constraint mới; nếu khác, cần migration hòa giải riêng.
`items` là bảng legacy ngoài phạm vi baseline. Downgrade về `base` xóa các bảng
nghiệp vụ và dữ liệu trong đó.

Pytest dùng `TEST_DATABASE_URL` nếu được cung cấp. Suite chạy Alembic
upgrade/check/downgrade trong một schema tạm, yêu cầu user test có quyền tạo schema.

### PostgreSQL riêng cho clean migration

Từ thư mục gốc, nhập mật khẩu test cho phiên PowerShell. Dùng lại mật khẩu đã
khởi tạo nếu tái sử dụng volume. Có thể đặt `CLEAN_POSTGRES_DB` và
`CLEAN_POSTGRES_USER` bằng tên gồm chữ, số và dấu gạch dưới.

```powershell
$cleanPassword = Read-Host "Mat khau PostgreSQL test" -AsSecureString
$env:CLEAN_POSTGRES_PASSWORD = [Net.NetworkCredential]::new('', $cleanPassword).Password
$env:CLEAN_POSTGRES_PASSWORD_URI = [Uri]::EscapeDataString($env:CLEAN_POSTGRES_PASSWORD)
docker compose -f docker-compose.clean-migration.yml config --quiet
docker compose -f docker-compose.clean-migration.yml config --services
docker compose -f docker-compose.clean-migration.yml ps -a
```

Khi `postgres` và `backend` đã chạy, kiểm tra Alembic trong Compose qua `postgres:5432`.

```powershell
docker compose -f docker-compose.clean-migration.yml exec -T backend python -m alembic current -v
```

Từ Windows, kiểm tra cùng PostgreSQL container qua `127.0.0.1:5433`.

```powershell
$cleanDb = if ($env:CLEAN_POSTGRES_DB) { $env:CLEAN_POSTGRES_DB } else { 'infra_watch_clean' }
$cleanUser = if ($env:CLEAN_POSTGRES_USER) { $env:CLEAN_POSTGRES_USER } else { 'infrawatch_clean' }
$previousAlembicUrl = $env:ALEMBIC_DATABASE_URL
try {
    $env:ALEMBIC_DATABASE_URL = "postgresql+asyncpg://${cleanUser}:$($env:CLEAN_POSTGRES_PASSWORD_URI)@127.0.0.1:5433/$cleanDb"
    & .\backend\venv\Scripts\python.exe -B -m alembic -c backend/alembic.ini current -v
} finally {
    $env:ALEMBIC_DATABASE_URL = $previousAlembicUrl
}
```

## 4. Alertmanager

### Truy vấn cảnh báo

Khi chạy backend trực tiếp và kết nối tới máy ảo, thay `<IP_VM>` bằng IP của
máy chạy Alertmanager trong `backend/.env`. Thời gian chờ tính bằng giây.

```env
ALERTMANAGER_URL=http://<IP_VM>:9093
ALERTMANAGER_TIMEOUT=5
```

Nếu đã chuyển tiếp cổng 9093 về máy local, dùng `http://localhost:9093`.
Docker Compose đọc `.env` ở thư mục gốc và mặc định dùng `http://alertmanager:9093`.

```python
from app.integrations.alertmanager.client import AlertmanagerClient


async def read_alerts():
    client = AlertmanagerClient()
    alerts = await client.get_alerts()
    groups = await client.get_alert_groups()
    return alerts, groups
```

Client báo lỗi `502 UPSTREAM_ERROR` khi Alertmanager trả mã HTTP ngoài 2xx
hoặc dữ liệu không hợp lệ, `503 ALERTMANAGER_UNAVAILABLE` khi mất kết nối
và `504 UPSTREAM_TIMEOUT` khi hết thời gian chờ. API tổng quan và dịch vụ
vẫn trả dữ liệu từ các nguồn khác kèm cảnh báo khi Alertmanager gặp lỗi.

### Chuyển dữ liệu sang schema API-021 đến API-024

Các hàm trong `app.services.alert_mapping` nhận dữ liệu từ client và một
`AsyncSession`. Có thể gọi từ service như sau.

```python
from app.integrations.alertmanager.client import AlertmanagerClient
from app.services.alert_mapping import map_alerts, summarize_alerts


async def read_summary(db):
    alerts = await AlertmanagerClient().get_alerts()
    items = await map_alerts(db, alerts)
    return summarize_alerts(items)
```

| Hàm | Kiểu phản hồi theo API Contract |
| --- | --- |
| `map_alerts` | `PaginatedResponse[AlertItem]` sau khi lọc, sắp xếp và phân trang |
| `map_alert_groups` | `SingleResponse[list[AlertGroupItem]]` giữ nhãn nhóm, tên receiver và các alert thành viên |
| `summarize_alerts` | `SingleResponse[AlertSummaryResponse]` gồm `total`, `by_severity` và `by_environment` |
| `map_alert_detail` | `SingleResponse[AlertDetail]` gồm cả `silenced_by`, `receivers`, `generator_url` và `ends_at` |

Các hàm trả phần dữ liệu để lớp API đóng gói cùng `meta`. Danh sách mặc định
bao gồm alert bị ức chế. Thống kê chỉ đếm `FIRING` và đếm thêm `INHIBITED`
khi bật `include_inhibited`. Nếu cả `inhibitedBy` và `silencedBy` đều có phần tử,
`INHIBITED` được ưu tiên. Alert `unprocessed` chưa có trạng thái để hiển thị.

Nhãn `node_id` được đối chiếu với `Node.node_id`. Trường `node_id` trong
phản hồi chứa UUID `Node.id`, còn nhãn gốc nằm trong `labels`. Dịch vụ được
tra theo UUID, tên trong cùng môi trường hoặc liên kết duy nhất của node
khi thiếu cả hai nhãn dịch vụ. Chỉ lấy liên kết mới nhất tới incident còn
mở cùng môi trường và fingerprint. UUID chưa xác định được giữ là `null`.

### Tra cứu lịch sử cảnh báo

API-025 (`GET /api/v1/alerts/history`) đọc bảng `alert_history` trong PostgreSQL.
Mỗi đợt là một phần tử trong `data`. Trường `meta.pagination` chứa `page`,
`page_size`, `total_items` và `total_pages` sau khi áp dụng bộ lọc.

- Lọc theo `environment_id`, `node_id` (UUID), `severity`, `status` hoặc `fingerprint`.
  Dùng dấu phẩy để chọn nhiều giá trị trên cùng trường. Các trường khác nhau
  phải đồng thời thỏa điều kiện.
- `from` và `to` giới hạn `starts_at` trong khoảng `[from, to)`. Có thể chỉ truyền
  một mốc. Dùng ISO 8601 có múi giờ, ví dụ `2026-12-23T02:00:00Z`.
- `q` tìm chuỗi con trong `alertname` hoặc `summary`, không phân biệt hoa thường.
- `sort` mặc định là `-starts_at`. Có thể kết hợp `starts_at`, `ends_at` và
  `severity`. Với `-severity`, thứ tự là `CRITICAL`, `WARNING`, `INFO`.
  Khi sắp xếp theo `ends_at`, giá trị `NULL` nằm cuối.
- `page` bắt đầu từ 1. `page_size` mặc định 20, tối đa 100.

```http
GET /api/v1/alerts/history?severity=WARNING&q=HighNodeCPU
GET /api/v1/alerts/history?status=RESOLVED&sort=-ends_at&page=1&page_size=10
```

### Webhook Alertmanager

API-026 (`POST /api/v1/webhooks/alertmanager`) chỉ xác thực bằng shared secret
trong header `X-Webhook-Token`. JWT người dùng không được dùng cho webhook.
Đặt `ALERTMANAGER_WEBHOOK_TOKEN` trong `.env` ở thư mục gốc khi chạy Compose
hoặc trong `backend/.env` khi chạy backend trực tiếp. Dùng cùng giá trị ở hai phía.

Compose ghi token vào file riêng trong container Alertmanager khi khởi động.
Receiver trong `infrastructure/alertmanager/alertmanager.yml.example` đọc file này
để gửi header. Khi đổi token, tạo lại cả hai container bằng
`docker compose up -d --force-recreate backend alertmanager`.

```yaml
webhook_configs:
  - url: http://backend:8000/api/v1/webhooks/alertmanager
    send_resolved: true
    http_config:
      http_headers:
        X-Webhook-Token:
          files: [/tmp/infrawatch_webhook_token]
```

Thiếu cấu hình, thiếu header hoặc token sai sẽ trả HTTP 401, kể cả khi
`AUTH_ENABLED=false`. Nếu một cảnh báo không hợp lệ, API trả HTTP 422 và
không ghi cả lô. Khi giao dịch thành công, API trả HTTP 200 với
`{"status":"accepted","processed":1}` cho một cảnh báo. `processed` tính cả
cảnh báo gửi lại đã xử lý thành công mà không tạo bản ghi trùng.

### Lịch sử của một đợt cảnh báo

PostgreSQL xác định mỗi đợt bằng cặp `(fingerprint, starts_at)`. Migration
`0001_inventory` đã tạo ràng buộc `uq_alert_history_occurrence`. Service dùng
`INSERT ... ON CONFLICT` để các webhook đồng thời cùng ghi vào một bản ghi.

- Khi nhận `firing`, backend tạo bản ghi `FIRING` với `ends_at = NULL`. Gửi lại
  cùng đợt không thay đổi bản ghi.
- Khi nhận `resolved`, backend chuyển bản ghi `FIRING` sang `RESOLVED` và lưu
  `endsAt`. UUID, thời điểm bắt đầu và nội dung cảnh báo ban đầu được giữ nguyên.
- Nếu `resolved` đến trước, backend tạo ngay bản ghi đã phục hồi. Các lần gửi
  lại cùng đợt không mở lại cảnh báo hoặc thay đổi mốc phục hồi đầu tiên.
- Cùng fingerprint với thời điểm bắt đầu khác sẽ tạo đợt mới.

Khi thiếu nhãn `node_id`, backend tìm `Node.node_id` theo `instance` đầy đủ,
sau đó thử bỏ cổng nếu giá trị có dạng `node-id:port`. Backend luôn lưu
`instance`, `labels` và `annotations` gốc. Liên kết chưa xác định được để `NULL`.

## 5. Truy vấn Prometheus độc lập

Trong `backend/.env`, đặt `PROMETHEUS_URL=http://localhost:9090` khi chạy trên máy
và `PROMETHEUS_TIMEOUT_SECONDS=5` để giới hạn thời gian chờ HTTP. Trong Docker Compose,
backend dùng địa chỉ nội bộ `http://prometheus:9090` theo mặc định.

Chạy ví dụ sau từ thư mục `backend` trong môi trường Python đã cấu hình ở mục 2 và 3.
Client dùng cấu hình chung của backend, không mở kết nối PostgreSQL.

```python
import asyncio
from datetime import UTC, datetime, timedelta

from app.integrations.prometheus.client import PrometheusClient


async def main():
    client = PrometheusClient()
    for sample in await client.query("up"):
        print(sample.labels, sample.collected_at, sample.value)

    end = datetime.now(UTC)
    for series in await client.query_range("up", end - timedelta(minutes=5), end, "15s"):
        print(series.labels, [(s.collected_at, s.value) for s in series.samples])


asyncio.run(main())
```

- `query(expression, at=None)` mặc định truy vấn tại thời điểm hiện tại. Với biểu thức
  như `up[121s]`, client chỉ xét mẫu cuối của từng chuỗi để giữ thời điểm thu thập gốc.
- `query_range(expression, start, end, step)` giữ các mẫu theo từng bộ nhãn.
  Các mốc thời gian nhận Unix giây hoặc `datetime` có múi giờ. `step` nhận số giây
  hoặc chuỗi thời lượng Prometheus.
- Mỗi mẫu có `value` kiểu `float`, `timestamp` tính bằng giây Unix và `collected_at`
  kiểu `datetime` UTC. Client bỏ qua `NaN`, `+Inf`, `-Inf` và trả `[]` khi không còn mẫu.
- Lỗi kết nối, lỗi API và phản hồi sai định dạng phát sinh `PrometheusError`.
  Khi hết thời gian chờ, client phát sinh `PrometheusTimeoutError`, lớp con của `PrometheusError`.

## 6. API metrics của node

Dùng UUID `id` lấy từ danh sách node. Backend tra cứu `node_id` tương ứng để lọc dữ liệu Prometheus.

```http
GET /api/v1/monitoring/nodes/{id}
GET /api/v1/monitoring/nodes/{id}?metrics=cpu_usage_percent,memory_usage_percent
```

### API-016 · Metrics tức thời

API trả cả 8 metric nếu bỏ `metrics`. Khi chọn CPU và RAM, backend chỉ gửi hai truy vấn
PromQL với cùng tham số `time`. Các trường trong `data.metrics` dùng tên và đơn vị theo
[mục 5.2 của API Contract](../docs/api/api_contract_v1.md).

Mỗi metric có `value`, `unit` và `timestamp` UTC của mẫu Prometheus. Khi thiếu mẫu hoặc
giá trị không hữu hạn, API giữ đơn vị và trả `null` cho cả giá trị lẫn thời gian.
Ví dụ, node không có cảm biến nhiệt độ có thể trả về kết quả sau trong `data.metrics`.

```json
{
  "memory_usage_percent": {"value": 50.0, "unit": "percent", "timestamp": "2026-12-17T07:00:00Z"},
  "temperature_celsius": {"value": null, "unit": "celsius", "timestamp": null}
}
```

Node không tồn tại hoặc đã xóa trả `404 NOT_FOUND`. Nếu mất kết nối Prometheus, API trả
`503 PROMETHEUS_UNAVAILABLE`. Nếu truy vấn hết thời gian chờ, API trả `504 UPSTREAM_TIMEOUT`.

### API-018 · Metrics theo khoảng thời gian

Ví dụ lấy CPU và RAM trong một giờ, mỗi phút một điểm.

```http
GET /api/v1/monitoring/nodes/{id}/range?metrics=cpu_usage_percent,memory_usage_percent&from=2026-12-17T06:00:00Z&to=2026-12-17T07:00:00Z&step=1m
```

- API-018 yêu cầu `metrics`, `from`, `to`.
- Dùng thời gian UTC có hậu tố `Z`. Khoảng `[from, to)` bao gồm `from` và loại trừ `to`.
  Ví dụ trên trả hai chuỗi, mỗi chuỗi 60 điểm từ 06:00 đến 06:59 UTC.
  Backend loại bỏ mẫu tại 07:00 nếu Prometheus trả thêm mẫu này.
- Frontend đọc `data.series` theo thứ tự metric đã yêu cầu. Mỗi chuỗi có `metric`, `unit`
  và `points` được sắp xếp theo thời gian tăng dần. Các chuỗi có cùng mốc `timestamp`.
  Khi thiếu mẫu, backend giữ mốc thời gian và trả `value: null` để biểu đồ hiển thị khoảng trống.
- `step` nhận số giây nguyên hoặc thời lượng như `15s`, `1m`, `5m`, `1h`. Nếu bỏ qua,
  backend chọn `max(15, ceil(số_giây / 300))`. Phản hồi trả bước thực tế trong `data.step_seconds`.
- Khoảng vượt 30 ngày hoặc hơn 1.440 điểm mỗi chuỗi trả `422 RANGE_TOO_LARGE`.
  Các lỗi định dạng, metric ngoài danh sách và step dưới 15 giây trả `422 VALIDATION_ERROR`.

## 7. API-019 · Metrics tức thời của container

Dùng UUID `data.id` từ API-011. Bỏ `metrics` để lấy cả CPU và RAM cùng thời điểm.

```http
GET /api/v1/monitoring/containers/{id}
GET /api/v1/monitoring/containers/{id}?metrics=container_cpu_usage_percent
GET /api/v1/monitoring/containers/{id}?metrics=container_memory_usage_bytes
```

Backend lọc dữ liệu cAdvisor theo mã node và runtime ID của container. CPU là phần trăm
của một vCPU tính trong 5 phút, có thể vượt 100%. RAM là working set tính bằng byte.
Mỗi khóa trong `data.metrics` có `value`, `unit` và `timestamp` UTC. Nếu không có mẫu
trong 120 giây gần nhất, `value` và `timestamp` là `null`. Giá trị đo bằng 0 được giữ nguyên.

Container không tồn tại hoặc thuộc node đã xóa trả `404 NOT_FOUND`. Metric rỗng hoặc
sai phạm vi trả `422 VALIDATION_ERROR`. Lỗi Prometheus trả `503 PROMETHEUS_UNAVAILABLE`
hoặc `504 UPSTREAM_TIMEOUT` khi hết thời gian chờ.

## 8. API-020 · Chuỗi thời gian của container

Dùng UUID container từ API-011. Ví dụ lấy CPU và RAM mỗi phút trong một giờ UTC.

```http
GET /api/v1/monitoring/containers/{id}/range?metrics=container_cpu_usage_percent,container_memory_usage_bytes&from=2026-12-19T02:00:00Z&to=2026-12-19T03:00:00Z&step=60
```

- Bắt buộc có `metrics`, `from`, `to`. Chọn một hoặc cả hai metric của API-019.
  Thời gian theo ISO 8601 UTC có hậu tố `Z` và phải thỏa `from < to`.
- `step` nhận số giây nguyên hoặc thời lượng như `15s`, `1m`, `1h`. Khi bỏ qua tham số này,
  API chọn `max(15, ceil(số_giây / 300))` và trả bước thực tế trong `data.step_seconds`.
- Với ví dụ trên, `data.series` gồm hai chuỗi, mỗi chuỗi có 60 điểm từ 02:00 đến 02:59 UTC.
  Khoảng `[from, to)` loại trừ 03:00. Mẫu thiếu có `value: null` tại đúng mốc thời gian.
- Khoảng vượt 30 ngày hoặc vượt 1.440 điểm mỗi chuỗi trả `422 RANGE_TOO_LARGE`.
  Sai định dạng, sai metric hoặc bước dưới 15 giây trả `422 VALIDATION_ERROR`.
  Các lỗi 404, 503 và 504 được xử lý như API-019.

## 9. API-017 · Tổng quan Dashboard

```http
GET /api/v1/monitoring/overview
GET /api/v1/monitoring/overview?environment_id={uuid}
```

Khi có `environment_id`, Dashboard chỉ tính tài nguyên, cảnh báo và sự cố thuộc môi trường
đã chọn. Node và service đã xóa mềm cùng container thuộc node đã xóa được loại khỏi thống kê.
Các trường `data_sources` phản ánh tình trạng kết nối của Backend tới từng nguồn.

- `nodes`, `containers`, `services` dùng cùng quy tắc trạng thái với các API danh sách.
  Container có trạng thái ngoài `RUNNING` và `EXITED` được gộp vào `unknown`.
- `alerts.firing` và các mức độ chỉ đếm cảnh báo đang hoạt động. `inhibited` đếm riêng
  cảnh báo bị ức chế. Cảnh báo chỉ bị tắt thông báo bằng silence không tính vào hai nhóm.
- `incidents.open` là tổng số sự cố ở ba trạng thái DETECTED, ACKNOWLEDGED và INVESTIGATING.
- `avg_resource_usage` tính trung bình riêng từng chỉ số CPU, RAM và Disk của phân vùng gốc.
  Mỗi node có trọng số bằng nhau. Bỏ qua mẫu thiếu, giữ số 0 và trả `null` nếu không có mẫu.

Khi nguồn lỗi, API trả HTTP 200 cho yêu cầu hợp lệ đã qua xác thực. Kiểm tra
`data_sources.<nguồn>.status`, `latency_ms`, `error` và `meta.warnings`.

| Nguồn lỗi | Dữ liệu trả về |
| --- | --- |
| Alertmanager | `alerts` là `null`. |
| Prometheus | Giữ tổng số trong PostgreSQL, trạng thái thiếu dữ liệu là `unknown`. Giữ các chỉ số truy vấn thành công. Nếu cả ba truy vấn tài nguyên lỗi, `avg_resource_usage` là `null`. |
| PostgreSQL | `nodes`, `containers`, `services` và `incidents` là `null`. Tổng quan toàn hệ thống vẫn có thể trả cảnh báo và mức sử dụng tài nguyên. Khi lọc môi trường, hai nhóm này cũng là `null` vì thiếu dữ liệu đối chiếu UUID. |

