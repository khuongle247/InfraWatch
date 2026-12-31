# Khởi tạo PostgreSQL 17 cho InfraWatch

Chạy các lệnh PowerShell từ thư mục gốc của repo hoặc thư mục giải nén gói
database. Cần Docker Compose v2 và Python 3.11. Gói database hỗ trợ bước 1–3.
Để chạy FastAPI ở bước 4, dùng repo InfraWatch đầy đủ. PostgreSQL lưu dữ liệu
nghiệp vụ và metadata. Prometheus lưu metrics chuỗi thời gian. Bộ seed chỉ dành
cho môi trường phát triển riêng.

## 1. Cấu hình và chạy PostgreSQL

Tạo `.env` từ [file mẫu](.env.example) nếu chưa có. Lệnh sau sinh mật khẩu
ngẫu nhiên dạng hex trên máy của bạn và giữ nguyên file đã có.

```powershell
if (-not (Test-Path .env)) {
    python -c "from pathlib import Path; import secrets; Path('.env').write_text(Path('.env.example').read_text(encoding='utf-8').replace('POSTGRES_PASSWORD=change_me', 'POSTGRES_PASSWORD='+secrets.token_hex(32)), encoding='utf-8')"
}
```

Giữ `POSTGRES_DB=infrawatch` và `POSTGRES_USER=infrawatch` để dùng seed.
Nếu cổng `5432` đã có dịch vụ khác, đặt `POSTGRES_PORT=5434` trong `.env`.
Backend trong Compose dùng `postgres:5432`. Ứng dụng chạy trên máy dùng
`127.0.0.1` và cổng đã chọn. Giữ mật khẩu thật trong file cục bộ, không gửi
`.env` hoặc `backend/.env` cho team.

```powershell
docker compose config --quiet
docker compose up -d --wait postgres
docker compose ps postgres
```

Chờ dịch vụ báo `healthy`. [Compose](docker-compose.yml) dùng image `postgres:17`
và volume `postgres_data` tại `/var/lib/postgresql/data`.

## 2. Khởi tạo schema bằng một trong hai cách

### Cách A · Alembic cho phát triển và nâng cấp

[Các migration](backend/alembic/versions/) là nguồn tạo schema. Dùng môi trường
Python của backend nếu đã có. Khi thiết lập lần đầu, chạy các lệnh sau.

```powershell
python -m venv backend/venv
.\backend\venv\Scripts\python.exe -m pip install -r backend/requirements.txt
```

Đọc thông tin kết nối từ `.env` gốc để chọn database Docker trong phiên PowerShell này.
Alembic yêu cầu `ALEMBIC_DATABASE_URL` riêng. Lệnh `current -v` hiển thị đích
đã che mật khẩu. Kiểm tra đúng host, cổng và tên database trước khi nâng cấp.

```powershell
$py = '.\backend\venv\Scripts\python.exe'
$env:ALEMBIC_DATABASE_URL = @'
from dotenv import dotenv_values
from sqlalchemy import URL
c = dotenv_values(".env")
url = URL.create("postgresql+asyncpg", username=c["POSTGRES_USER"], password=c["POSTGRES_PASSWORD"],
                 host="127.0.0.1", port=int(c["POSTGRES_PORT"]), database=c["POSTGRES_DB"])
print(url.render_as_string(hide_password=False))
'@ | & $py -
if ($LASTEXITCODE -ne 0) { throw 'Cannot read .env' }
& $py -m alembic -c backend/alembic.ini current -v
& $py -m alembic -c backend/alembic.ini history
```

Database mới chưa có revision. Nếu đã có bảng nghiệp vụ nhưng thiếu lịch sử
Alembic, dừng để [đối chiếu schema](docs/api/database.md) trước khi nâng cấp.

```powershell
& $py -m alembic -c backend/alembic.ini upgrade head
& $py -m alembic -c backend/alembic.ini current
& $py -m alembic -c backend/alembic.ini check
```

Kết quả mong đợi là `0003_event_actor (head)` và `No new upgrade operations detected.`

### Cách B · Nhập schema.sql vào database trống

Để dựng nhanh database từ [schema.sql](schema.sql), bỏ qua cách A và chạy lệnh
sau đúng một lần trên database trống. File do Alembic sinh ra, gồm cả bảng
`alembic_version`, enum, index, hàm và trigger. Khi có migration mới, dùng cách A.

```powershell
Get-Content -Raw -LiteralPath .\schema.sql | docker compose exec -T postgres psql -X -w -v ON_ERROR_STOP=1 -U infrawatch -d infrawatch
if ($LASTEXITCODE -ne 0) { throw 'Schema import failed' }
```

## 3. Nạp và kiểm tra dữ liệu mẫu

[`scripts/seed.py`](scripts/seed.py) dùng thư viện chuẩn Python để chuyển
[`scripts/seed-docker.sql`](scripts/seed-docker.sql) tới `psql` trong container.
Giữ cả hai file trong thư mục `scripts`. Có thể chạy lại seed để kiểm tra tính
lặp lại. Các liên kết đã gỡ qua PATCH sẽ không tự khôi phục.

```powershell
python .\scripts\seed.py
if ($LASTEXITCODE -ne 0) { throw 'Seed failed' }
@'
SELECT version_num FROM alembic_version;
SELECT count(*) AS business_tables FROM pg_tables
WHERE schemaname = 'public' AND tablename <> 'alembic_version';
SELECT e.name, e.type, count(n.id) AS nodes
FROM environments e LEFT JOIN nodes n ON n.environment_id = e.id
GROUP BY e.id ORDER BY e.name;
SELECT code, status FROM incidents ORDER BY code;
'@ | docker compose exec -T postgres psql -X -w -v ON_ERROR_STOP=1 -U infrawatch -d infrawatch
```

Trên database mới có **14 bảng nghiệp vụ, 55 bản ghi**. Môi trường `qa-svc-env-a`
có 2 node, `qa-svc-env-b` có 3 node. Hai sự cố mẫu ở trạng thái `DETECTED` và
`RESOLVED`. Tài khoản mẫu không có mật khẩu đăng nhập.

## 4. Kiểm tra API

Sau cách A, chạy FastAPI trong cùng phiên PowerShell bằng URL vừa kiểm tra.
Sau cách B, cài dependencies và tạo URL như ở cách A nếu cần chạy backend cục bộ.

```powershell
$env:DATABASE_URL = $env:ALEMBIC_DATABASE_URL
& $py -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Mở [Swagger UI](http://127.0.0.1:8000/docs) và gọi `GET /api/v1/environments`.
Kết quả có hai môi trường mẫu. Xem [các request kiểm thử](scripts/README.md#thử-api-trên-windows).
Nếu Prometheus chưa có metrics cho node giả, trạng thái có thể là `UNKNOWN`.

## 5. Vận hành và cập nhật

- Dừng bằng `docker compose stop postgres` và chạy lại bằng `docker compose up -d --wait postgres`.
  Volume giữ dữ liệu qua các lần khởi động. `docker compose down -v` có thể xóa cả
  volume PostgreSQL lẫn các volume giám sát của dự án.
- Nếu thay mật khẩu trong `.env` sau lần khởi tạo đầu tiên, mật khẩu trong volume
  vẫn giữ nguyên. Dùng đúng thông tin đã khởi tạo hoặc đổi mật khẩu role trong PostgreSQL.
- Khi thay đổi model, kiểm tra migration và cập nhật `schema.sql` bằng lệnh
  `& $py -m alembic -c backend/alembic.ini upgrade head --sql`. Lưu kết quả SQL
  dưới dạng UTF-8. Kiểm tra lại revision mà `scripts/seed-docker.sql` yêu cầu.
