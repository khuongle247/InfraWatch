# Bàn giao M04 — Environment và Node API

Các màn hình UI-002 (Environment), UI-003 (Node List) và UI-004 (Node Detail) dùng tiền tố `/api/v1`. Gói JSON chứa request và response thực tế của FastAPI với PostgreSQL ở revision `0002_integrity`, gồm ví dụ chính của cả 9 API, các biến thể truy vấn và response lỗi. Cổng `18080` trong gói là địa chỉ của phiên thu payload. Khi tích hợp, dùng base URL của môi trường triển khai. [Payload JSON](environment_node_api_payloads.json) · [API Contract](api_contract_v1.md#3-host-api-environment--node)

Trong JSON, `endpoints["API-004"].examples` chứa các ví dụ của API-004. Ví dụ chính có `primary_example: true`. Lấy HTTP status từ `response.http_status` và body từ `response.json`. Có thể tra một biến thể bằng `case_id`.

## Truy vấn và phân trang

| API | Request | Path, query hoặc body |
| --- | --- | --- |
| API-001 | `GET /environments` | `page`, `page_size`, `type` (`ON_PREM`, `CLOUD`), `q` tìm theo tên hoặc mô tả, `sort` gồm `name`, `created_at` (mặc định `name`). |
| API-002 | `GET /environments/{id}` | `id` là UUID Environment. |
| API-003 | `PATCH /environments/{id}` | `id` là UUID Environment. JSON có thể gửi từng trường `name` (2–100 ký tự), `description` (tối đa 500 ký tự hoặc `null`), `metadata` (object). Gửi `metadata` object sẽ thay cả object. Để giữ một trường, bỏ trường đó khỏi request. |
| API-004 | `GET /nodes` | `page`, `page_size`, `environment_id`, `env_type`, `status`, `provider`, `region`, `dc`, `rack`. `q` tìm theo `node_id`, `hostname`, IP. `sort` gồm `node_id`, `hostname`, `status`, `dc`, `created_at` (mặc định `node_id`). Dùng `include=latest_metrics` cho cột CPU/RAM. |
| API-005 | `GET /nodes/filter-options` | `environment_id` tùy chọn để lấy các giá trị có trong phạm vi đã chọn. |
| API-006 | `GET /nodes/grouped` | `environment_id`, `status`, `group_by=dc_rack` (mặc định) hoặc `provider_region`. |
| API-007 | `GET /nodes/{id}` | `id` là UUID Node. |
| API-008 | `GET /nodes/{id}/containers` | UUID Node, `page`, `page_size`, `status`, `q` tìm theo tên/image, `sort` gồm `name`, `status`, `created_at` (mặc định `name`). |
| API-009 | `GET /nodes/{id}/services` | UUID Node, `page`, `page_size`, `status`, `q` tìm theo tên, `sort` gồm `name`, `status` (mặc định `name`). |

- Các list API-001, 004, 008, 009 dùng `page` bắt đầu từ 1 và `page_size` từ 1 đến 100, mặc định 20. Đọc `meta.pagination.page`, `page_size`, `total_items` và `total_pages` để vẽ bộ phân trang. `total_items` là tổng sau lọc, trước khi cắt trang. Khi kết quả lọc rỗng, backend trả `data: []`, `total_items: 0` và `total_pages: 0`.
- Tiền tố `-` sắp xếp giảm dần, ví dụ `sort=-node_id`. Dấu phẩy phân tách các trường sắp xếp. Các bộ lọc nhiều giá trị của Node và `status` trên danh sách con cũng dùng dấu phẩy. Các giá trị của cùng bộ lọc được kết hợp theo OR, các bộ lọc khác nhau theo AND. `type` trên API-001 nhận một giá trị enum.
- Khi đổi Environment, bộ lọc hoặc `q`, đưa UI về `page=1`. Lấy lại API-005 theo `environment_id` mới và bỏ các giá trị bộ lọc đã chọn nếu chúng vắng mặt trong kết quả mới.

## Field mapping theo màn hình

| Màn hình / Thành phần | API | Trường và cách sử dụng |
| --- | --- | --- |
| UI-002 — Chọn môi trường | 001 | Dùng `data[].id` làm khóa bộ lọc và `data[].name` làm nhãn. `type` chỉ có `ON_PREM` và `CLOUD`. Local Server và HCM Core DC cùng là `ON_PREM`, nên phân tách bằng UUID Environment. |
| UI-002 — Chi tiết / chỉnh sửa | 002, 003 | Hiển thị `name`, `description`, `type`, `metadata` và `node_counts.{total,up,down,unknown}`. Chọn key `provider`, `region`, `dc` từ `metadata` khi có. Sau PATCH, cập nhật màn hình bằng `data` và UUID trả về. |
| UI-002 — Bộ lọc / topology | 005, 006 | API-005 trả các mảng `providers`, `regions`, `dcs`, `racks`, `statuses`. API-006 trả `data.group_by` và `data.groups`. Render `groups[].dc → racks[].rack` hoặc `groups[].provider → regions[].region`. Mỗi rack/region có `total`, `up`, `down`, `unknown`, `nodes`. Các nhãn nhóm có thể `null` khi Node chưa được phân loại. |
| UI-003 — Bảng Node | 004 | Khóa dòng và URL chi tiết dùng `data[].id` (UUID). Dùng `node_id` làm mã hiển thị và nhận diện với Prometheus. Dùng `environment_id` để tra tên Environment. Các cột khác đọc `hostname`, `ip_address`, `env_type`, `status`, `provider`, `region`, `dc`, `rack`, `os_info`, `last_seen_at`. |
| UI-003 — CPU/RAM | 004 | Với `include=latest_metrics`, đọc `latest_metrics.cpu_usage_percent`, `memory_usage_percent` và `collected_at`. Hiển thị đơn vị `%` và đọc `collected_at` như ISO 8601 UTC. Khi bỏ `include`, khóa `latest_metrics` được lược bỏ. Khi thiếu telemetry, object hoặc từng metric có thể `null`. |
| UI-004 — Chi tiết Node | 007 | Dùng `data.id`, `node_id`, `environment_id`, `hostname`, `status` và thuộc tính inventory như API-004. Thêm `metadata`, `labels`, `tags`, `agent_version`, `is_monitored`, `created_at`, `updated_at`. `labels` là nhãn telemetry. `tags[]` chứa `tag_key` và `tag_value`. Biểu đồ lịch sử thuộc API Monitoring ngoài gói Host API. |
| UI-004 — Containers | 008 | Gọi theo UUID Node. Hiển thị `id`, `name`, `runtime_id`, `image`, `status`, `started_at`. `data[].node_id` ở đây là UUID liên kết đến Node. |
| UI-004 — Services | 009 | Gọi theo UUID Node. Hiển thị `id`, `name`, `protocol`, `endpoint_url`, `description`, `is_monitored`, `status`. Backend đã giới hạn kết quả theo liên kết `service_nodes`. Một Service có thể được liên kết với nhiều Node. |

## Trạng thái, giá trị thiếu và cảnh báo

- Node dùng `UP`, `DOWN`, `UNKNOWN`. `UNKNOWN` có thể do thiếu mẫu mới hoặc upstream mất kết nối. `last_seen_at`, `agent_version`, `os_info`, `provider`, `region`, `dc`, `rack` có thể là `null`. `metadata` và `labels` có thể là `{}`, `tags` có thể là `[]`.
- Container dùng `RUNNING`, `EXITED`, `PAUSED`, `RESTARTING`, `DEAD`, `UNKNOWN`. `image` và `started_at` có thể là `null`. Service dùng `UP`, `DOWN`, `DEGRADED`, `UNKNOWN`. `endpoint_url` và `description` có thể là `null`.
- Hiển thị `null` bằng dấu `—` hoặc trạng thái chưa có dữ liệu. Giữ `0` là giá trị đo hợp lệ. `NODE-004-METRICS` minh họa cùng lúc CPU `0`, RAM `null`, `UP`, `DOWN` và `UNKNOWN`. Response này đến từ FastAPI với telemetry fixture có kiểm soát.
- Đọc `meta.warnings` như một mảng tùy chọn có `code` và `message`. Với HTTP 200 và `PROMETHEUS_UNAVAILABLE`, giữ bảng inventory đã tải, hiển thị cảnh báo monitoring và dùng trạng thái `UNKNOWN` hoặc metrics trống theo response. `NODE-004-DEGRADED` chứa đủ 5 Node trong tình huống này. Một danh sách con rỗng có thể trả `warnings: null` vì backend chưa cần gọi telemetry cho danh sách đó.
- Khi `labels` và thuộc tính inventory cấp cao nhất mâu thuẫn, dùng `environment_id`, `provider`, `region`, `dc`, `rack` từ PostgreSQL cho bộ lọc và topology. `TC-022-DRIFT` cho thấy API trả cả hai nguồn và `meta.warnings: null` trong thử nghiệm lệch nhãn có kiểm soát. M06 có ca riêng để kiểm tra tín hiệu phát hiện sai lệch.

## Lỗi và liên kết minh chứng

| HTTP | `error.code` | Cách tiêu thụ | Ví dụ JSON |
| --- | --- | --- | --- |
| 404 | `NOT_FOUND` | Hiển thị tài nguyên không còn hoặc UUID ngoài dữ liệu hiện có. | `ENV-002-MISSING`, `NODE-007-MISSING`, `NODE-008-MISSING`, `NODE-009-MISSING` |
| 409 | `CONFLICT` | Giữ dữ liệu người dùng vừa nhập và báo trùng tên Environment. | `ENV-003-CONFLICT` |
| 422 | `VALIDATION_ERROR` | Dùng `error.details[]` nếu có để gắn `issue` vào `field` tương ứng. | `ENV-003-BAD-NAME`, `NODE-004-BAD-PAGE`, `NODE-006-BAD-GROUP` |

Với thành công, lưu `meta.request_id` khi cần tra log. Với lỗi, lưu `error.request_id`. Response có header `X-Request-ID`. Dữ liệu ví dụ được thu trên bản sao seed, có thêm fixture riêng để chứng minh mapping API-008 và API-009. [Payload JSON](environment_node_api_payloads.json) · [Bảng kiểm thử M06](../reports/environment_node_test_cases.csv)
