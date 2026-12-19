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

## 4. Webhook Alertmanager

Đặt `ALERTMANAGER_WEBHOOK_TOKEN` cho backend. Webhook nhận token shared secret
qua `X-Webhook-Token` hoặc `Authorization: Bearer <token>`. Khi định tuyến
Alertmanager tới backend trong Compose, thêm cấu hình sau vào receiver cần ghi
lịch sử. Mount file token vào Alertmanager với quyền đọc, dùng cùng token với backend.

```yaml
webhook_configs:
  - url: http://backend:8000/api/v1/webhooks/alertmanager
    send_resolved: true
    http_config:
      authorization:
        type: Bearer
        credentials_file: /run/secrets/infrawatch_webhook_token
```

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

