# Quy tắc vòng đời Incident · M05 · Bước 2

Phạm vi gồm API-031 (cập nhật), API-032 (lịch sử) và API-029 (thống kê).
Căn cứ vào [API Contract, mục 7.1–7.3 và 10.3](api_contract_v1.md) và
[Database, bảng 9, 11 và các ràng buộc toàn vẹn](database.md).
Các mục ghi **Quy ước triển khai** làm rõ những trường hợp tài liệu gốc chưa quy định chi tiết.

## 2.1. Chuyển trạng thái qua API-031

`PATCH /api/v1/incidents/{id}` thành công trả `200` và chi tiết Incident sau cập nhật.
Mỗi hàng dưới đây là một lần chuyển hợp lệ. Các mốc không nêu trong hàng được giữ nguyên, trừ Tstop nếu có nhập tay khi giải quyết.

| Từ | Sang | Thay đổi mốc thời gian | Sự kiện chuyển trạng thái |
| --- | --- | --- | --- |
| `DETECTED` | `ACKNOWLEDGED` | Ghi T2 lần đầu | `STATUS_CHANGED` |
| `DETECTED` | `INVESTIGATING` | Ghi T2 lần đầu | `STATUS_CHANGED` |
| `DETECTED` | `RESOLVED` | Ghi T2 và T3 cùng thời điểm | `STATUS_CHANGED` |
| `ACKNOWLEDGED` | `INVESTIGATING` | Giữ T2 | `STATUS_CHANGED` |
| `ACKNOWLEDGED` | `RESOLVED` | Ghi T3 | `STATUS_CHANGED` |
| `INVESTIGATING` | `RESOLVED` | Ghi T3 | `STATUS_CHANGED` |
| `RESOLVED` | `CLOSED` | Ghi T4, giữ T3 | `STATUS_CHANGED` |
| `RESOLVED` | `INVESTIGATING` | Xóa T3, giữ T2 | `REOPENED` |

- Incident không tồn tại trả `404 NOT_FOUND`. Đích thuộc enum nhưng cặp chuyển ngoài bảng trả `409 INVALID_STATE_TRANSITION`. `CLOSED` là trạng thái cuối. Nếu sự cố tái phát sau khi đóng, tạo Incident mới.
- Mọi lần chuyển hợp lệ sang `RESOLVED`, kể cả giải quyết lại, phải gửi `resolution_note` có ít nhất 5 ký tự sau khi bỏ khoảng trắng hai đầu. Thiếu, rỗng hoặc quá ngắn trả `422 VALIDATION_ERROR`. `comment` không thay thế được `resolution_note`.
- **Quy ước triển khai** — Gửi lại chính trạng thái hiện tại cũng trả `409`. Khi chỉ sửa thông tin hoặc thêm ghi chú, bỏ trường `status`. Nếu PATCH thất bại, giữ nguyên cả Incident lẫn timeline.

## 2.2. Mốc thời gian và KPI

Lưu các mốc tại `incidents` dưới dạng `TIMESTAMPTZ`. API trả ISO 8601 UTC có hậu tố `Z`.

| Mốc | Trường | Nguồn giá trị |
| --- | --- | --- |
| T0 | `started_at` | Thời điểm phát sinh đã xác định khi tạo Incident. PATCH giữ nguyên. |
| T1 | `created_at` | Thời điểm tạo Incident. PATCH giữ nguyên. |
| T2 | `acknowledged_at` | Lần đầu rời `DETECTED`, kể cả khi bỏ qua bước xác nhận. |
| Tstop | `impact_stopped_at` | Khi tất cả alert liên kết đã `RESOLVED` và có `ends_at`, lấy `max(ends_at)`. Có thể nhập tay khi giải quyết. Incident thủ công có thể để `null`. |
| T3 | `resolved_at` | Thời điểm chuyển sang `RESOLVED` gần nhất. Đặt về `null` khi mở lại. |
| T4 | `closed_at` | Thời điểm chuyển từ `RESOLVED` sang `CLOSED`. |

Theo BR-011, webhook phục hồi chỉ cập nhật Tstop trên Incident. Khi còn alert đang phát, webhook chưa ghi Tstop. Việc xác nhận giải quyết và đóng thuộc về người vận hành.

**Quy ước triển khai** — Mở lại giữ Tstop đã ghi nhận. Nếu lần xử lý tiếp theo có mốc ngừng tác động mới, người vận hành có thể nhập lại khi giải quyết. [Webhook hiện tại](../../backend/app/services/alert_history_service.py) chỉ tự điền Tstop còn thiếu.

| Chỉ số | Cách tính theo giây | Khi thiếu mốc |
| --- | --- | --- |
| `mtta_seconds` | T2 − T1 | `null` cho đến lần đầu rời `DETECTED` |
| `mttr_seconds` | T3 − T0 | `null` trước khi giải quyết và trong thời gian mở lại |
| Recovery Detection Time (G6) | T3 − Tstop | Chỉ tính khi có cả T3 và Tstop |

API-031 và API-030 cùng tính MTTA, MTTR từ các mốc và bỏ phần lẻ của giây. Khi giải quyết lại, MTTR vẫn tính từ T0 ban đầu. Đóng Incident giữ nguyên cả hai KPI.

## 2.3. Ghi sự kiện và đọc timeline qua API-032

Ghi thay đổi và các dòng `incident_events` trong cùng giao dịch. Mỗi dòng có `incident_id`, `created_at` và `actor_id` của người thao tác nếu có danh tính. Sự kiện hệ thống hoặc thao tác khi tắt xác thực có thể có `actor_id = null`. Giữ nguyên lịch sử cũ.

| Thao tác | `event_type` | Nội dung |
| --- | --- | --- |
| Tạo Incident | `CREATED` | `from_status = null`, `to_status = DETECTED` |
| Đổi trạng thái thông thường | `STATUS_CHANGED` | Trạng thái cũ và mới. Khi giải quyết, lưu `resolution_note` vào `note`. |
| Mở lại | `REOPENED` | `RESOLVED` → `INVESTIGATING`, đúng một dòng cho lần chuyển này |
| Thêm ghi chú | `NOTE_ADDED` | Lưu `comment` vào `note` |
| Gán người hoặc sửa thông tin | `UPDATED` | Ghi nhận các trường thực sự thay đổi |
| Liên kết Alert | `ALERT_LINKED` | Ghi nhận fingerprint của alert được liên kết |

**Quy ước triển khai** — Một PATCH có thể thực hiện nhiều thao tác. Ví dụ, giải quyết kèm đổi người phụ trách và thêm `comment` tạo một `STATUS_CHANGED`, một `UPDATED` và một `NOTE_ADDED`. Các mốc tự sinh và `resolution_note` đi cùng lần chuyển không tạo thêm `UPDATED`.

`GET /api/v1/incidents/{id}/timeline` trả danh sách phân trang, mặc định tăng dần theo `created_at`. Dùng `id` cùng chiều để phân định các dòng trùng thời điểm. Hỗ trợ `sort=-created_at`. Incident không tồn tại trả `404 NOT_FOUND`.

### Đối chiếu triển khai

- API-031 khóa Incident bằng `SELECT ... FOR UPDATE` rồi kiểm tra ma trận. [Trigger tại revision 0003](../../backend/alembic/versions/0003_event_actor.py) ghi `STATUS_CHANGED` hoặc `REOPENED` kèm `actor_id` từ giao dịch. Service chỉ ghi thêm `UPDATED` và `NOTE_ADDED` nếu có thao tác tương ứng.
- [API-028 hiện tại](../../backend/app/services/incident_service.py) chỉ ghi `CREATED` kể cả khi tạo kèm alert. Để ghi `ALERT_LINKED` cho từng liên kết lúc tạo, cần đồng bộ API-028 và [kiểm thử đang yêu cầu đúng một sự kiện](../../backend/tests/integration/incidents/test_incidents.py). API-032 chỉ đọc các dòng đã lưu.

## Thống kê qua API-029

`GET /api/v1/incidents/summary` đếm Incident theo trạng thái và mức độ nghiêm trọng, hỗ trợ `environment_id`, `from`, `to`.

**Quy ước triển khai** — Dùng `created_at` trong khoảng `[from, to)` như [API-027](incident.md). Đếm mỗi Incident đúng một lần trong từng nhóm thống kê theo dữ liệu hiện tại. Ví dụ, mở lại làm giảm một `RESOLVED` và tăng một `INVESTIGATING`, giữ nguyên tổng số và phân bố mức độ nếu severity không đổi.

## Đối chiếu nghiệm thu G6

Theo [kế hoạch kiểm thử W11](../TEST_PLAN.md), lưu kết quả [TC-INC-01 đến TC-INC-06](../TEST_CASES.md), log đo MTTR và các mốc để đối chiếu Recovery Detection Time. TC-INC-04 còn kiểm tra liên kết trùng qua API-033, ngoài phạm vi ba API này.

| Tình huống cần kiểm chứng | Minh chứng cần lưu |
| --- | --- |
| Vòng đời đủ 5 trạng thái | Phản hồi PATCH, GET chi tiết, timeline và [SQL đối chiếu](incident.md) cho cùng ID. Có 4 dòng chuyển trạng thái với đúng người thao tác. |
| Chuyển rút gọn, mở lại rồi giải quyết lại | Kiểm tra T2 chỉ ghi một lần, đúng một `REOPENED`, T3 và MTTR tạm thời là `null`, ghi chú giải quyết cũ vẫn còn trong timeline. |
| Chuyển sai hoặc ghi chú giải quyết không hợp lệ | Lưu mã lỗi, request ID và dữ liệu trước/sau để chứng minh không ghi dở dang. |
| Hai alert phục hồi lần lượt | Đối chiếu webhook, `alert_history` và Tstop sau từng lần. Trạng thái Incident giữ nguyên cho đến PATCH. |
| Thống kê sau khi mở lại | So sánh API-029 với API-027 trên cùng môi trường và khoảng thời gian, gồm cả Incident có nhiều alert và sự kiện. |

**Ví dụ tính tay để kiểm thử** — Cùng ngày UTC, T0 lúc 08:00, T1 lúc 08:02. Chuyển thẳng từ `DETECTED` sang `RESOLVED` lúc 08:05, với Tstop lúc 08:04. MTTA là 180 giây, MTTR là 300 giây và Recovery Detection Time là 60 giây. Mở lại lúc 08:06 thì MTTA vẫn là 180 giây, MTTR là `null`. Giải quyết lại lúc 08:10 thì MTTR là 600 giây.
