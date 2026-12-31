# Demo Incident Management · API-027 đến API-032

Xem [quy tắc vòng đời, timeline và thống kê Incident](incident_lifecycle.md) cho API-031, API-032, API-029 và các tình huống cần kiểm chứng ở G6.

Dùng backend và PostgreSQL dành riêng cho demo đã chạy Alembic đến `head`. POST sẽ ghi dữ liệu. Đường dẫn mặc định là [Swagger UI](http://localhost:8000/docs) và [OpenAPI](http://localhost:8000/api/v1/openapi.json).

## Tạo, liệt kê và đọc chi tiết trong Swagger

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

## Cập nhật qua API-031

Kiểm tra [migration](database.md) đã đến `0003_event_actor`. Dùng `PATCH /api/v1/incidents/{id}` với ID ở bước 4. Gửi từng dòng theo thứ tự, thay `<user_uuid>` bằng ID người dùng có trong bảng `users`.

| Body JSON | Kết quả cần đối chiếu |
| --- | --- |
| `{"status":"ACKNOWLEDGED","assignee_id":"<user_uuid>","comment":"Đã tiếp nhận sự cố."}` | Ghi T2, trả người phụ trách và MTTA. Có 3 sự kiện mới gồm `STATUS_CHANGED`, `UPDATED`, `NOTE_ADDED`. |
| `{"status":"RESOLVED","resolution_note":"Đã khởi động lại dịch vụ và kiểm tra ổn định."}` | Có T3 và MTTR. Dòng chuyển trạng thái lưu ghi chú khắc phục. |
| `{"status":"INVESTIGATING","comment":"Sự cố tiếp tục tái diễn."}` | Giữ T2, T3 và MTTR trở về `null`. Có `REOPENED` và `NOTE_ADDED`. |
| `{"status":"CLOSED"}` | Trả `409 INVALID_STATE_TRANSITION` vì đang điều tra. |
| `{"status":"RESOLVED","resolution_note":" abc "}` | Trả `422 VALIDATION_ERROR`. Hai yêu cầu lỗi giữ nguyên lịch sử và dữ liệu. |

PATCH chỉ ghi các trường được gửi. Dùng `{"assignee_id":null}` để bỏ phân công hoặc `{"comment":"Đã kiểm tra log."}` để thêm ghi chú. Khi giải quyết thủ công, có thể gửi thêm `impact_stopped_at` theo ISO 8601 có múi giờ. Sau mỗi lần thành công, so sánh `data` của PATCH với GET chi tiết.

## Đọc lịch sử qua API-032

Gọi `GET /api/v1/incidents/{id}/timeline?page=1&page_size=2` với ID đã dùng khi PATCH. Đọc `data` và `meta.pagination`, sau đó tăng `page` cho đến `total_pages`. Mỗi phần tử chứa `id`, `incident_id`, `event_type`, `from_status`, `to_status`, `note`, `actor_id` và `created_at` theo UTC.

- Mặc định `page=1`, `page_size=20` (cho phép 1–100), `sort=created_at`. Các sự kiện trùng thời điểm được sắp theo `id ASC`. Dùng `sort=-created_at` để đảo cả hai khóa.
- Với cùng bộ dữ liệu, ghép các trang phải thu được đúng các dòng của truy vấn `incident_events` bên dưới. Sau ba PATCH thành công trong ví dụ API-031, lịch sử gồm 7 sự kiện tính cả `CREATED`, chia thành 4 trang khi `page_size=2`.
- Incident tồn tại nhưng chưa có sự kiện hoặc trang vượt giới hạn trả `200` với `data=[]`. UUID không tồn tại trả `404 NOT_FOUND`. UUID sai định dạng, phân trang hoặc sắp xếp sai trả `422 VALIDATION_ERROR`.

## Tổng hợp qua API-029

Gọi `GET /api/v1/incidents/summary` để thống kê toàn hệ thống. Dùng cùng `environment_id`, `from`, `to` với API-027 để thu hẹp phạm vi. Có thể truyền nhiều UUID cách nhau bằng dấu phẩy. Thời gian phải có múi giờ và được so sánh theo UTC trên `created_at`. Ví dụ sau lấy các Incident được tạo trong ngày 01/12/2026 UTC.

```http
GET /api/v1/incidents/summary?from=2026-12-01T00:00:00Z&to=2026-12-02T00:00:00Z
```

Ví dụ trường `data` trên bộ 10 Incident của [kiểm thử API-029](../../backend/tests/integration/incidents/test_api029.py).

```json
{
  "total": 10,
  "open": 6,
  "by_status": {
    "DETECTED": 2, "ACKNOWLEDGED": 1, "INVESTIGATING": 3, "RESOLVED": 2, "CLOSED": 2
  },
  "by_severity": {"CRITICAL": 5, "WARNING": 3, "INFO": 2}
}
```

- Mỗi Incident được đếm một lần theo trạng thái và mức độ hiện tại. Hai phân bố đều cộng lại bằng `total`. Nhóm không có dữ liệu nhận giá trị 0, kể cả khi toàn bộ kết quả rỗng.
- `open` bằng tổng `DETECTED`, `ACKNOWLEDGED` và `INVESTIGATING`. Với toàn hệ thống hoặc từng môi trường, đối chiếu với `data.incidents.open` của API-017 và thẻ **Incidents đang mở** của Dashboard. API-017 chỉ hỗ trợ bộ lọc môi trường.
- Đối chiếu `total` với `meta.pagination.total_items` của API-027. Mốc `from` được tính, mốc `to` bị loại trừ. Nếu `from >= to`, API trả `422 VALIDATION_ERROR`.

Truy vấn sau dùng cùng điều kiện lọc cho ba phép đếm. Bỏ các dòng điều kiện tương ứng với tham số không truyền. Thay UUID bằng môi trường cần kiểm tra.

```sql
SELECT status, severity, environment_id, count(*) AS total
FROM incidents
WHERE true
  AND environment_id IN ('<environment_uuid>'::uuid)
  AND created_at >= TIMESTAMPTZ '2026-12-01T00:00:00Z'
  AND created_at <  TIMESTAMPTZ '2026-12-02T00:00:00Z'
GROUP BY GROUPING SETS ((status), (severity), (environment_id), ());
```

Mỗi dòng có một khóa nhóm. Dòng có cả ba khóa `NULL` là tổng chung.

## SQL đối chiếu chỉ đọc

Thay `<incident_id>` bằng `data.id` từ POST. Truy vấn đầu dùng để chọn dữ liệu demo.

```sql
SELECT environment_id, fingerprint, status, starts_at, ends_at
FROM alert_history
WHERE environment_id IS NOT NULL
ORDER BY starts_at DESC
LIMIT 20;

SELECT id, code, title, status, severity, environment_id, created_by, assignee_id,
       started_at, created_at, acknowledged_at, impact_stopped_at, resolved_at, closed_at, updated_at,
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

SELECT id, incident_id, event_type, actor_id, from_status, to_status, note, created_at
FROM incident_events WHERE incident_id = '<incident_id>'::uuid
ORDER BY created_at, id;
```

## Checklist phối hợp

- [ ] **M03** kiểm tra URL webhook, token và nhãn nhận diện môi trường hoặc node. Gửi FIRING thực, xác nhận có lịch sử đúng môi trường và số incident chưa tăng. Tạo incident từ fingerprint đó. Gửi RESOLVED cho cùng fingerprint và startsAt. Khi tất cả cảnh báo liên kết đã phục hồi, kiểm tra `impact_stopped_at` và trạng thái incident vẫn là DETECTED.
- [ ] **M04** kiểm tra URL backend, CORS và quyền truy cập. Dùng `data.id` từ POST để mở chi tiết, kiểm tra tìm kiếm, lọc, phân trang, thời gian UTC và giá trị null. Phân biệt phản hồi 404, 409 và 422. Trang Alerts / Incidents hiện cần kết nối dữ liệu thật trước khi demo giao diện.
- [ ] **Backend** lưu request ID, kết quả GET và PATCH, các mốc thời gian và sự kiện trong SQL. Đối chiếu từng trang API-032 với cùng Incident, gồm cả lịch sử trước khi mở lại.

## Chạy lại kiểm thử

Từ thư mục `backend` với môi trường Python của dự án. Đưa thư mục `bin` của PostgreSQL 16 vào PATH để có `initdb` và `pg_ctl`. Fixture tạo cụm tạm riêng trên loopback, kiểm tra thư mục dữ liệu và cổng trước migration, sau đó dừng cụm và dọn dữ liệu tạm.

```powershell
.\venv\Scripts\python.exe -m pytest tests/unit -q
.\venv\Scripts\python.exe -m pytest tests/integration/incidents tests/integration/services -q
```

Các bài tích hợp gửi JSON webhook bằng HTTPX trực tiếp vào ứng dụng FastAPI qua ASGI. Chúng dùng JWT thử nghiệm, PostgreSQL thật và migration thật. Fixture thay thế truy vấn Prometheus. Không có kết nối tới Alertmanager hoặc giao diện đang chạy.

### Bước 4 · Kiểm thử riêng API-031

Từ `backend`, chạy [12 ca nghiệm thu](../../backend/tests/integration/incidents/test_api031.py) và lưu cả request, response cùng dữ liệu SQL trước và sau vào thuộc tính `api031` của từng ca trong JUnit.

```powershell
.\venv\Scripts\python.exe -m pytest tests/integration/incidents/test_api031.py -q -o junit_family=legacy --junitxml=../evidence/test-results/api031-step4.xml
```

- Ca 01–05 kiểm tra gán người, thêm ghi chú, xác nhận, giải quyết trực tiếp và mở lại. Mỗi PATCH phải trả 200, khớp với GET và thêm đúng một sự kiện cho thao tác đó.
- Ca 06–10 kiểm tra ID không tồn tại (404), hai chuyển đổi bị cấm (409), thiếu ghi chú khắc phục và trạng thái ngoài enum (422). So sánh toàn bộ dòng Incident và lịch sử trước, sau yêu cầu.
- Ca đồng thời giữ khóa trên một Incident `RESOLVED` đến khi cả hai kết nối PATCH đều chờ khóa, rồi nhả khóa. Một trong hai đích `CLOSED` hoặc `INVESTIGATING` được lưu. Yêu cầu còn lại trả `409 INVALID_STATE_TRANSITION`. Lịch sử tăng đúng một dòng.
- Ca rollback tạo chỉ mục duy nhất trong giao dịch thử nghiệm để trigger gặp lỗi khi chèn `STATUS_CHANGED`. Kiểm tra `409 CONFLICT` và cả hai bảng giữ nguyên, kể cả `updated_at`. Fixture tự hoàn tác chỉ mục.

### Bước 5 · Kiểm thử riêng API-032

Từ `backend`, chạy [kiểm thử timeline](../../backend/tests/integration/incidents/test_api032.py) bằng lệnh sau.

```powershell
.\venv\Scripts\python.exe -m pytest tests/integration/incidents/test_api032.py -q -o junit_family=legacy --junitxml=../evidence/test-results/api032-step5.xml
```

Ba luồng chỉ chuyển trạng thái có lần lượt 5 sự kiện (đầy đủ), 3 sự kiện (rút gọn) và 5 sự kiện (mở lại). Các ca đối chiếu phân trang lưu kết quả SQL và từng trang HTTP vào thuộc tính `api032` trong JUnit. Ca trùng thời gian chèn các ghi chú theo thứ tự ID xáo trộn vào PostgreSQL tạm để kiểm tra cả hai khóa sắp xếp.

### Bước 6 · Kiểm thử riêng API-029

Từ `backend`, chạy lệnh sau để lưu các kết quả so sánh vào thuộc tính `api029` trong JUnit.

```powershell
.\venv\Scripts\python.exe -m pytest tests/integration/incidents/test_api029.py -q -o junit_family=legacy --junitxml=../evidence/test-results/api029-step6.xml
```

Dữ liệu mẫu gồm Local (3 Incident, 2 mở), Cloud (3 Incident, 1 mở) và DC (4 Incident, 3 mở). Kiểm thử dùng PostgreSQL tạm và giả lập phản hồi Prometheus, Alertmanager khi gọi API-017. Để đối chiếu giao diện với cùng dữ liệu, lần lượt chọn **All**, **Local**, **Cloud Simulation** và **Data Center** trên Dashboard. Số Incident mở tương ứng là 6, 2, 1 và 3.
