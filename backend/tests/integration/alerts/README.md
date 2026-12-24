# Kiểm thử tích hợp API-025 và API-026

Bộ kiểm thử chạy Uvicorn trên `127.0.0.1` và dùng schema tạm do
`backend/tests/conftest.py` tạo trong PostgreSQL test. Mỗi request dùng một
session riêng. Các truy vấn trong `check_history.sql` chạy từ kết nối khác để
xác nhận dữ liệu đã commit. Pytest gỡ schema sau khi chạy.

## Chạy tự động

Cần Python và các gói test của backend, PostgreSQL test, Node.js và Newman.
Dùng `TEST_DATABASE_URL` cho cơ sở dữ liệu test có quyền tạo schema. Mặc định
dự án dùng `infra_watch_test` trên localhost. Chạy từ thư mục gốc dự án
bằng PowerShell.

```powershell
npm.cmd install --prefix tmp/alert-history --ignore-scripts --no-audit --no-fund newman@6.2.3
Set-Location backend
venv/Scripts/python.exe -m pytest tests/integration/alerts/run_postman.py -q -s
```

File `run_postman.py` được chạy riêng để bộ test thường không cần cài Node.js.
Để chạy cả ca gửi webhook tự động, đặt biến `ALERTMANAGER_BIN` trỏ tới chương
trình Alertmanager v0.28.1 hoặc đặt chương trình tại
`tmp/alert-history/alertmanager-0.28.1.windows-amd64/alertmanager.exe` từ gốc dự án.
Nếu không có chương trình, pytest đánh dấu ca này là `SKIPPED`.

Runner sinh một shared secret tạm cho `X-Webhook-Token`, tắt JWT người dùng
trên backend test và chỉ ghi phản hồi vào `evidence/test-results/YYYY-MM-DD-alert-history/`.
Alertmanager dùng cổng loopback, cấu hình và thư mục lưu trữ riêng, chỉ có một
receiver gửi tới API-026. Ca này dùng thời gian hiện tại và fingerprint do
Alertmanager tự sinh.

## Chạy thủ công bằng Postman

Import `InfraWatch.postman_collection.json`. Đặt hai biến cục bộ `baseUrl`
(ví dụ `http://127.0.0.1:8000/api/v1`) và `webhookToken` khớp với
`ALERTMANAGER_WEBHOOK_TOKEN` của backend test. Dùng schema test trống và
chạy các thư mục theo thứ tự trong cùng một Collection Run. Khi chạy từng
thư mục riêng, giữ giá trị `occurrenceId` từ lần đọc FIRING cho bước so sánh.

| Thư mục | Kiểm tra | Kết quả SQL mong đợi sau mỗi thư mục |
| --- | --- | --- |
| 01-firing | POST nội dung firing.json | 1 dòng FIRING, ends_at NULL |
| 02-retry | Đọc API-025, gửi lại firing.json, đọc lại | 1 dòng FIRING, giữ nguyên UUID |
| 03-resolve | POST nội dung resolved.json | 1 dòng RESOLVED, giữ UUID, duration 00:15:00 |
| 04-verify | Đối chiếu UUID, kiểm tra 401 và 422, tìm kiếm, bộ lọc, phân trang | Cùng 1 dòng RESOLVED cho đợt mẫu |

Thư mục cuối tạo thêm một cảnh báo có fingerprint khác để kiểm tra hai trang.
`check_history.sql` chỉ đếm đợt có fingerprint `a1b2c3d4e5f67890` và
`starts_at = 2026-12-23T02:00:00Z`. Khi chạy thủ công, thực thi truy vấn
trên cùng schema test với backend.
