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

