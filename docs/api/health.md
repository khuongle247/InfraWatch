# Yêu cầu nghiệp vụ Health API (API-042)

Nguồn đối chiếu gồm `InfraWatch - SRS.docx` §4.10 (Module J), `API_Contract.docx` §8.3, §9.2, §10.4 và [bản hợp đồng trong repo](api_contract_v1.md). Bảng trạng thái dưới đây áp dụng quy tắc nghiệp vụ của Bước 1.

## Phạm vi kiểm tra

Hợp đồng ghi `GET /api/health`. Với cấu hình mặc định `API_V1_STR=/api/v1`, gọi **`GET /api/v1/health`** để kiểm tra Backend và ba dịch vụ phụ thuộc. Endpoint công khai, không yêu cầu JWT hay tham số truy vấn. Docker vẫn dùng `GET /health` để kiểm tra riêng Backend.

Cả năm yêu cầu sau đều ở mức **Must**.

| Mã | Nội dung | Kết quả cần quan sát |
| --- | --- | --- |
| FR-HLT-001 | Backend hoạt động | Backend phản hồi với phiên bản, thời gian đã chạy và thời điểm kiểm tra. Nếu tiến trình ngừng hoạt động, bên gọi phát hiện qua lỗi kết nối hoặc hết thời gian chờ. |
| FR-HLT-002 | Kết nối Prometheus | `data.dependencies.prometheus` cho biết khả năng kết nối và độ trễ. |
| FR-HLT-003 | Kết nối Alertmanager | `data.dependencies.alertmanager` cho biết khả năng kết nối và độ trễ. |
| FR-HLT-004 | Kết nối PostgreSQL | `data.dependencies.postgresql` cho biết khả năng kết nối và độ trễ. Mất kết nối luôn dẫn đến HTTP 503. |
| FR-HLT-005 | Dữ liệu giám sát thiếu hoặc cũ | Phân biệt mẫu đã cũ, mẫu bị thiếu và giá trị đo thực bằng `0`. Đánh giá riêng với kết nối Prometheus. |

Module J còn có FR-HLT-006 (thông báo lỗi, mức **Should**). [Mục 8.3](api_contract_v1.md#83-bảng-đặc-tả-endpoint-health-api) chỉ gắn API-042 với FR-HLT-001 đến FR-HLT-005.

## Trạng thái khi Backend phản hồi

| PostgreSQL | Prometheus | Alertmanager | `data.status` | HTTP |
| --- | --- | --- | --- | --- |
| UP | UP | UP | HEALTHY | 200 |
| UP | DOWN | UP | DEGRADED | 200 |
| UP | UP | DOWN | DEGRADED | 200 |
| UP | DOWN | DOWN | DEGRADED | 200 |
| DOWN | Bất kỳ | Bất kỳ | UNHEALTHY | 503 |

Theo [mục 10.4](api_contract_v1.md#104-user-auth--health-schemas), cả HTTP 200 và 503 đều trả `SingleResponse<HealthCheckResponse>`. Khi PostgreSQL mất kết nối, bên gọi vẫn đọc được kết quả kiểm tra từng thành phần.

- `data` gồm `status`, `version`, `uptime_seconds`, `timestamp` (UTC) và `dependencies`.
- [Health Service](../../backend/app/services/health_service.py) chạy đồng thời ba phép kiểm tra, mỗi phép có thời gian chờ mặc định 3 giây. `uptime_seconds` tính từ lúc tiến trình Backend nạp module này khi khởi tạo router. `timestamp` ghi nhận thời điểm hoàn tất các phép kiểm tra.
- `dependencies` có ba khóa trong bảng yêu cầu. Mỗi phần tử có `status` (`UP` hoặc `DOWN`), `latency_ms` (số nguyên hoặc `null`), cùng hai trường tùy chọn `version` và `error`.
- `meta.request_id` khớp với header `X-Request-ID`.

## Kiểm thử tích hợp trên Docker local

Từ thư mục `backend`, kích hoạt môi trường Python của dự án và chạy lệnh sau khi Docker Desktop đang hoạt động.

```bash
python -m pytest tests/integration/health/test_health.py -v -s
```

[Bài test](../../backend/tests/integration/health/test_health.py) tạo một [project Compose riêng](../../backend/tests/integration/health/compose.yaml) cho mỗi lần chạy. Trên Windows, bài test dùng Docker Desktop Linux Engine. Trên Linux, bài test dùng socket Docker local. Project không công bố cổng lên máy chủ. Lệnh `curl -i http://localhost:8000/api/v1/health` chạy bên trong container backend của project test, nên có thể chạy song song với stack đang dùng cổng 8000.

Sau khi xác nhận cả ba dịch vụ đều `UP`, pytest lần lượt dừng và khởi động lại `prometheus`, `alertmanager` và `postgres`. Mỗi lần, bài test kiểm tra mã HTTP, trạng thái tổng thể, trạng thái từng dịch vụ và `request_id`. Sau mỗi lần khôi phục, bài test chờ tối đa 60 giây để hệ thống trở về `HEALTHY`.

Cuối lượt chạy, pytest đối chiếu ID container, thời điểm khởi động và số lần restart của backend, sau đó dọn container, mạng, volume và image backend của project test.

## FR-HLT-005 và độ mới của dữ liệu

SRS §4.10 yêu cầu thể hiện dữ liệu thiếu hoặc cũ. NFR-006, DR-009 và BR-014 yêu cầu giữ nguyên số 0 hợp lệ và tránh hiển thị mẫu cũ như dữ liệu hiện tại. Khi truy vấn thành công nhưng thiếu mẫu hợp lệ, API metrics trả giá trị `null`.

| Phạm vi | Quy tắc đã có |
| --- | --- |
| Mẫu `up` của node theo API Contract §9.2 và [TC-HLT-01](../TEST_CASES.md) | Tính tuổi từ thời điểm lấy mẫu gốc. Mẫu đúng 120 giây vẫn còn hiệu lực. Mẫu cũ hơn 120 giây hoặc thiếu chuỗi của node cho kết quả `UNKNOWN`. Với mẫu còn hiệu lực, `up = 1` là `UP`, `up = 0` là `DOWN`. |
| [Cảnh báo HostMetricsStale](../ALERT_AND_INHIBITION_SPEC.md) | Prometheus kiểm tra từng nhóm CPU, RAM và filesystem trên Node Exporter còn scrape được. Nhóm không có mẫu trong cửa sổ 30 giây kích hoạt cảnh báo. |
| Health API | SRS §4.10 và API Contract §8.3, §10.4 chưa quy định tập chuỗi cần kiểm tra, ngưỡng chung hay trường riêng cho độ mới dữ liệu. `data.timestamp` là thời điểm kiểm tra sức khỏe. |

### Đề xuất cho API-042, chưa được quy định trong hợp đồng

Dùng mẫu `up` của từng node dự kiến giám sát theo inventory và áp dụng mốc 120 giây của §9.2. Khi truy vấn Prometheus thành công, so sánh từng node để một node còn cập nhật không che mất node khác đã ngừng gửi mẫu.

| Quan sát | Cách phản ánh qua [`meta.warnings`](../../backend/app/schemas/common.py) |
| --- | --- |
| Có mẫu mới nhất và tuổi mẫu lớn hơn 120 giây | `MONITORING_DATA_STALE` |
| Không tìm thấy mẫu của node dự kiến trong khoảng tra cứu | `MONITORING_DATA_MISSING` |
| Không truy vấn được Prometheus | Ghi nhận lỗi nguồn. Chưa đủ thông tin để kết luận mẫu cũ hay thiếu. |

Mỗi cảnh báo gồm `code` và `message`. Ví dụ khi cả ba kết nối đều `UP` và có một mẫu cũ 121 giây, API vẫn trả `HEALTHY` cùng HTTP 200 và có thể bổ sung cảnh báo sau trong `meta.warnings`.

```json
[
  {
    "code": "MONITORING_DATA_STALE",
    "message": "Có 1 node có mẫu gần nhất cách thời điểm kiểm tra 121 giây."
  }
]
```

Để phân biệt hai trường hợp, cần tra cứu cả mẫu trước mốc 120 giây. [NodeTelemetry.fetch](../../backend/app/services/node_telemetry.py) đã lọc bỏ mẫu cũ nên kết quả rỗng sau lọc chưa đủ để kết luận thiếu dữ liệu. Khoảng tra cứu lịch sử và phạm vi node cần được thống nhất khi đặc tả phần mở rộng.
