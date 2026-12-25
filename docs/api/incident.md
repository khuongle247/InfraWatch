# Demo Incident Management · API-027, API-028, API-030

Dùng backend và PostgreSQL dành riêng cho demo đã chạy Alembic đến `head`. POST sẽ ghi dữ liệu. Đường dẫn mặc định là [Swagger UI](http://localhost:8000/docs) và [OpenAPI](http://localhost:8000/api/v1/openapi.json).

## Thử ba API trong Swagger

1. Khi bật `AUTH_ENABLED`, dùng **Authorize** với access token của ADMIN, CLOUD_OPERATOR, ONPREM_OPERATOR hoặc SERVICE_OWNER. VIEWER chỉ được đọc. Khi tắt xác thực, `created_by` có giá trị null.
2. Gọi `GET /api/v1/environments`, lấy `data[].id`. Để tạo từ cảnh báo, gọi `GET /api/v1/alerts/history` và chọn fingerprint có `environment_id` khớp. API-026 ghi lịch sử cho từng lần phát sinh. Cảnh báo chỉ hiện trên Alertmanager mà chưa có trong lịch sử sẽ trả 422 khi liên kết.
3. Mở **Incidents → POST /api/v1/incidents → Try it out**. Thay UUID và fingerprint minh họa bên dưới bằng dữ liệu vừa lấy. Để tạo thủ công, bỏ `alert_fingerprints` hoặc truyền `[]`. Chọn **Execute**.

```json
{
  "title": "CPU vượt ngưỡng trên máy chủ ứng dụng",
  "description": "Kiểm tra tiến trình sử dụng CPU cao.",
  "severity": "CRITICAL",
  "environment_id": "3f2b8c1e-5d7a-4e0b-9c1d-2a6f8e4b7d10",
  "alert_fingerprints": ["a123456789abcdef"]
}
```

4. Kiểm tra HTTP 201, `data.status = DETECTED`, `Location` và `data.id`. Tiêu đề dài 5–255 ký tự. Mức độ gồm CRITICAL, WARNING và INFO. Có thể thêm `assignee_id` là UUID người dùng và `started_at` theo ISO 8601 có múi giờ. T0 ưu tiên thời gian nhập, tiếp đến thời điểm sớm nhất của các cảnh báo, cuối cùng là T1 khi tạo thủ công. Phản hồi trả UTC.
5. Dùng [GET danh sách mẫu](http://localhost:8000/api/v1/incidents?status=DETECTED&severity=CRITICAL&q=CPU&sort=-created_at&page=1&page_size=20) hoặc nhập cùng tham số vào Swagger. Kiểm tra `data[].id` và `meta.pagination`. Lọc nhiều giá trị bằng dấu phẩy. Khoảng `[from, to)` áp dụng cho `created_at`. Thử `sort=-severity,created_at` và `page_size=1`.
6. Dùng `GET http://localhost:8000/api/v1/incidents/{id}` với ID ở bước 4. Đối chiếu `environment_id`, `created_by`, `assignee`, `linked_alerts`. MTTA = acknowledged_at − created_at, MTTR = resolved_at − started_at, đơn vị giây. Thiếu mốc kết thúc thì kết quả là null.
7. Thử lặp cùng fingerprint hai lần trong một POST để nhận 409. Fingerprint sai định dạng, thiếu trong lịch sử hoặc khác môi trường trả 422. GET chi tiết với UUID hợp lệ chưa tồn tại trả 404. Dùng `X-Request-ID` để đối chiếu phản hồi lỗi và log.

## SQL đối chiếu chỉ đọc

Thay `<incident_id>` bằng `data.id` từ POST. Truy vấn đầu dùng để chọn dữ liệu demo.

```sql
SELECT environment_id, fingerprint, status, starts_at, ends_at
FROM alert_history
WHERE environment_id IS NOT NULL
ORDER BY starts_at DESC
LIMIT 20;

SELECT id, code, title, status, severity, environment_id, created_by, assignee_id,
       started_at, created_at, acknowledged_at, impact_stopped_at, resolved_at, closed_at,
       trunc(extract(epoch FROM acknowledged_at - created_at)) AS mtta_seconds,
       trunc(extract(epoch FROM resolved_at - started_at)) AS mttr_seconds
FROM incidents WHERE id = '<incident_id>'::uuid;

SELECT ia.alert_fingerprint, ia.alert_name, ia.labels_snapshot, ia.linked_by, ia.linked_at,
       h.status, h.starts_at, h.ends_at
FROM incident_alerts ia
JOIN incidents i ON i.id = ia.incident_id
LEFT JOIN LATERAL (
    SELECT status, starts_at, ends_at FROM alert_history
    WHERE fingerprint = ia.alert_fingerprint AND environment_id = i.environment_id
      AND created_at <= ia.linked_at
    ORDER BY starts_at DESC, id LIMIT 1
) h ON true
WHERE ia.incident_id = '<incident_id>'::uuid;

SELECT event_type, actor_id, from_status, to_status, created_at
FROM incident_events WHERE incident_id = '<incident_id>'::uuid
ORDER BY created_at, id;
```

## Checklist phối hợp

- [ ] **M03** kiểm tra URL webhook, token và nhãn nhận diện môi trường hoặc node. Gửi FIRING thực, xác nhận có lịch sử đúng môi trường và số incident chưa tăng. Tạo incident từ fingerprint đó. Gửi RESOLVED cho cùng fingerprint và startsAt. Khi tất cả cảnh báo liên kết đã phục hồi, kiểm tra `impact_stopped_at` và trạng thái incident vẫn là DETECTED.
- [ ] **M04** kiểm tra URL backend, CORS và quyền truy cập. Dùng `data.id` từ POST để mở chi tiết, kiểm tra tìm kiếm, lọc, phân trang, thời gian UTC và giá trị null. Phân biệt phản hồi 404, 409 và 422. Trang Alerts / Incidents hiện cần kết nối dữ liệu thật trước khi demo giao diện.
- [ ] **Backend** kiểm tra các bảng trên và sự kiện CREATED. Ghi lại request ID cho ba API. Các thao tác chuyển trạng thái, timeline và thêm cảnh báo sau khi tạo thuộc API khác.

## Chạy lại kiểm thử

Từ thư mục `backend` với môi trường Python của dự án. Đưa thư mục `bin` của PostgreSQL 16 vào PATH để có `initdb` và `pg_ctl`. Fixture tạo cụm tạm riêng trên loopback, kiểm tra thư mục dữ liệu và cổng trước migration, sau đó dừng cụm và dọn dữ liệu tạm.

```powershell
.\venv\Scripts\python.exe -m pytest tests/unit -q
.\venv\Scripts\python.exe -m pytest tests/integration/incidents tests/integration/services -q
```

Các bài tích hợp gửi JSON webhook bằng HTTPX trực tiếp vào ứng dụng FastAPI qua ASGI. Chúng dùng JWT thử nghiệm, PostgreSQL thật và migration thật. Fixture thay thế truy vấn Prometheus. Không có kết nối tới Alertmanager hoặc giao diện đang chạy.
