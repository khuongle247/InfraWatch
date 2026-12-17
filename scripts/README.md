# Operational & Automation Scripts — InfraWatch

Thư mục này tập hợp các tiện ích dòng lệnh (Shell Scripts) phục vụ tự động hóa việc khởi tạo, kiểm tra sức khỏe hệ thống, sao lưu/phục hồi dữ liệu và kiểm thử khả năng chịu lỗi (Chaos Testing).

## Danh mục Scripts:

| Tên Script | Mục đích | Cách sử dụng |
| :--- | :--- | :--- |
| `setup.sh` | Kiểm tra môi trường tiên quyết (Docker, Compose) và chuẩn bị cấu hình `.env` | `bash scripts/setup.sh` |
| `health-check.sh` | Kiểm tra kết nối và trạng thái của tất cả container & endpoint API | `bash scripts/health-check.sh` |
| `backup.sh` | Sao lưu cấu hình và dữ liệu Prometheus TSDB, Grafana | `bash scripts/backup.sh` |
| `restore.sh` | Phục hồi dữ liệu từ bản sao lưu | `bash scripts/restore.sh <backup_file>` |
| [`seed.py`](seed.py) | Nạp dữ liệu giả cho 14 bảng PostgreSQL để thử API | [Hướng dẫn PowerShell](#seed-postgresql-docker) |

## Seed PostgreSQL Docker

Nếu chưa có schema, làm theo [hướng dẫn khởi tạo](../database-setup.md).
Chạy từ thư mục gốc dự án trên môi trường phát triển riêng. Script chuyển
[`seed-docker.sql`](seed-docker.sql) cho `psql`
trong container `postgres`, kết nối qua Unix socket với database và role
`infrawatch`. Schema cần ở [revision `0002_integrity`](../docs/api/database.md).

```powershell
docker compose up -d --wait postgres
python .\scripts\seed.py
if ($LASTEXITCODE -ne 0) { throw 'Seed failed' }
```

Script chạy trong một transaction và dừng khi gặp lỗi. UUID cố định và khóa duy nhất
giúp chạy lại mà không tạo bản ghi trùng. Script chỉ khởi tạo liên kết khi tạo mới
service hoặc incident, nên chạy lại sẽ giữ nguyên liên kết đã gỡ qua PATCH.

Trên database trống, seed tạo **55 bản ghi**.

| Nhóm | Dữ liệu ban đầu |
| --- | --- |
| Phân quyền và thông báo | 5 user ứng với 5 vai trò, 1 kênh webhook tắt. Cột bắt buộc `password_hash` dùng dấu `!` vô hiệu. Không có mật khẩu đăng nhập. |
| Hạ tầng | 2 môi trường `ON_PREM` và `CLOUD`, 5 node, 10 tag, 5 container |
| Dịch vụ | 5 service gồm HTTP, HTTPS, TCP và GRPC, 5 liên kết node và 5 liên kết container |
| Lịch sử | 2 cảnh báo, 2 sự cố, 2 liên kết cảnh báo, 4 sự kiện và 2 bản ghi audit |

### Thử API trên Windows

Nếu backend đang dùng database khác, chạy lệnh sau từ thư mục gốc để trỏ riêng
tiến trình FastAPI tới PostgreSQL Docker. Lệnh đọc thông tin kết nối từ `.env`
ở thư mục gốc và giữ nguyên `backend/.env`.

```powershell
@'
import os
from dotenv import dotenv_values
from sqlalchemy import URL
import uvicorn

c = dotenv_values(".env")
url = URL.create("postgresql+asyncpg", username=c["POSTGRES_USER"], password=c["POSTGRES_PASSWORD"],
                 host="127.0.0.1", port=int(c.get("POSTGRES_PORT") or 5432), database=c["POSTGRES_DB"])
os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
os.chdir("backend")
uvicorn.run("app.main:app", host="127.0.0.1", port=8000, app_dir=".")
'@ | .\backend\venv\Scripts\python.exe -
```

Mở [Swagger UI](http://127.0.0.1:8000/docs). Khi bật xác thực, dùng token hợp lệ
của môi trường kiểm thử. Nếu Prometheus chưa có metrics cho các node giả,
trạng thái giám sát có thể là `UNKNOWN`.

| Request | Kết quả trên bộ seed ban đầu |
| --- | --- |
| `GET /api/v1/environments?type=CLOUD` | Môi trường `qa-svc-env-b` |
| `GET /api/v1/nodes?environment_id=f0140015-0001-4ac0-8e10-00000000000a` | Hai node `qa-svc-node-a1` và `qa-svc-node-a2` |
| `GET /api/v1/nodes/f0140015-0002-4ac0-8e10-0000000000a1/containers` | Container `qa-svc-container-a1` |
| `GET /api/v1/nodes/f0140015-0002-4ac0-8e10-0000000000a1/services` | Service `qa-svc-a1` |
| [`POST /api/v1/services`](../docs/api/service_create.md) | Dùng JSON mẫu với UUID A1. Tên mới trả 201, trùng tên trong cùng môi trường trả 409, node không tồn tại trả 422. |
| [`PATCH /api/v1/services/{id}`](../docs/api/service_update.md) | Dùng `data.id` của service vừa tạo để thử thay đổi liên kết. |

## Thư mục con:
- `chaos/`: Chứa các kịch bản mô phỏng sự cố có kiểm soát (Chaos Engineering) để đánh giá khả năng kích hoạt cảnh báo của Prometheus & Alertmanager.

> **CẢNH BÁO AN TOÀN:** Không tự ý chạy các script trong thư mục `chaos/` trên môi trường Production!

