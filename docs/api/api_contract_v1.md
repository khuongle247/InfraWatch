# Đặc tả Hợp đồng API (API Contract)

## 1. Phạm vi, Kiến trúc Nguồn Dữ liệu và Nguyên tắc Thiết kế

### 1.1. Phân nhóm API

| Nhóm API | Phạm vi chức năng | Dải API ID | Nguồn dữ liệu chính |
| :--- | :--- | :--- | :--- |
| **Host API** | Environment, Node (inventory, filter, DC/Rack grouping, metadata) | `API-001` → `API-009` | PostgreSQL + Prometheus (status/latest metrics) |
| **Service API** | Service, Container (inventory, mapping, availability status) | `API-010` → `API-015` | PostgreSQL + Prometheus / cAdvisor |
| **Monitoring Metrics API** | Overview, metrics tức thời, metrics chuỗi thời gian (range) | `API-016` → `API-020` | Prometheus (PromQL nội bộ) |
| **Alert API** | Alert active, alert group, summary, history & Alertmanager webhook | `API-021` → `API-026` | Alertmanager + PostgreSQL (Alert History) |
| **Incident API** | Vòng đời incident, state machine, timeline, liên kết alert, KPI | `API-027` → `API-033` | PostgreSQL |
| **User & Auth API** | Đăng nhập, refresh token, quản lý người dùng, phân quyền RBAC | `API-034` → `API-041` | PostgreSQL (Phạm vi phụ thuộc `OI-006`) |
| **Health API** | Sức khỏe Backend và kết nối PostgreSQL, Prometheus, Alertmanager | `API-042` | Backend Runtime + Downstream Probes |

### 1.2. Nguyên tắc thiết kế cốt lõi

* **Single Gateway:** Frontend chỉ giao tiếp với Backend qua REST API, tuyệt đối không gọi trực tiếp Prometheus hay Alertmanager.
* **Phân tách trách nhiệm lưu trữ:** Backend không tự scrape metric, không tự đánh giá alert rule và không lưu dữ liệu time-series trong PostgreSQL (`CON-004`). Time-series truy vấn từ Prometheus; alert đang kích hoạt lấy từ Alertmanager; lịch sử alert, metadata inventory, service mapping và incident lưu tại PostgreSQL.
* **Bảo vệ truy vấn:** Không nhận biểu thức PromQL thô từ client. Client chỉ truyền danh sách metric key nằm trong whitelist tại **Mục 5.2** để kiểm soát hiệu năng (`NFR-001/003`).
* **Quy tắc giá trị thiếu:** Mọi giá trị metric bị thiếu, mất kết nối hoặc không áp dụng trên môi trường đích (ví dụ `temperature_celsius` trên VM) phải trả về `null`, tuyệt đối không ép về `0` (`DR-009`, `NFR-006`, `BR-014`).
* **Tính nhất quán & Contract-First:** Mọi endpoint trả danh sách đều phân trang; mọi lỗi dùng chung một cấu trúc JSON chuẩn; toàn bộ Request/Response schema được định nghĩa bằng Pydantic v2 tại **Mục 10** để FastAPI tự sinh OpenAPI (`NFR-012`).

### 1.3. Cơ chế nạp Inventory Node & Đồng bộ Metadata (Giải quyết bỏ `POST /nodes`)

> **Cơ chế nạp & đồng bộ Node Inventory (`DR-002`, `DR-010`, `NFR-018`)**
> 
> Hệ thống không mở public endpoint `POST /api/nodes` cho người dùng tạo tay node trên UI nhằm tránh sai lệch với target giám sát thực tế. Dữ liệu Node được nạp vào PostgreSQL qua 2 cơ chế:
> 1. **Infrastructure Seed / Migration lúc khởi tạo hệ thống:** Nạp danh sách Environment (`CLOUD`, `ON_PREM`) và danh sách Node ban đầu từ file cấu hình inventory (YAML/JSON) hoặc Alembic seed script. Nếu trùng `node_id` trong quá trình nạp/đồng bộ, hệ thống ghi nhận lỗi xung đột `DR-002` (mã `CONFLICT`).
> 2. **Background Inventory Sync Worker (chạy định kỳ mỗi 60s):** Đồng bộ danh sách target từ Prometheus Service Discovery (`/api/v1/targets`) đối chiếu với bảng `nodes` theo trường `node_id` (nhãn `instance` / `node_id`). Worker tự động cập nhật trạng thái kết nối và phát hiện drift metadata giữa nhãn Prometheus (`env`, `provider`, `region`, `dc`, `rack`) với PostgreSQL (`DR-010`, `NFR-018`). Người dùng chỉ được phép cập nhật thông tin mô tả/vị trí bổ sung qua `PATCH /api/nodes/{id}` (hoặc tự động đồng bộ từ cấu hình).

---

## 2. Quy ước Chung, Xử lý Lỗi, Phân trang & Lọc

### 2.1. Giao thức và Định dạng chuẩn

| Hạng mục | Quy ước áp dụng |
| :--- | :--- |
| **Base Path** | `/api` (theo SRS). Hỗ trợ nâng cấp lên `/api/v1` qua router prefix khi cần versioning. |
| **Content-Type** | `application/json; charset=utf-8` (bắt buộc cho mọi request có body và mọi response trừ `204`). |
| **Quy tắc đặt tên** | `snake_case` cho toàn bộ tên trường JSON và query parameter; giá trị enum viết **HOA** (`UP`, `DOWN`, `FIRING`, `DETECTED`). |
| **Định dạng thời gian** | ISO 8601 chuẩn UTC, hậu tố `Z`, ví dụ: `2026-11-30T08:15:30Z` (`NFR-022`, `DR-011`). Frontend tự chuyển đổi sang múi giờ hiển thị. |
| **Định danh (ID)** | UUID v4 cho toàn bộ bản ghi lưu trong PostgreSQL (`id`), ví dụ: `3f2b8c1e-5d7a-4e0b-9c1d-2a6f8e4b7d10`. Riêng Alert từ Alertmanager dùng `fingerprint` (chuỗi hex 16 ký tự). |
| **Xác thực** | Header `Authorization: Bearer <access_token>` (khi bật `AUTH_ENABLED=true` theo `OI-006`; ở chế độ MVP tắt auth có thể bỏ qua header). |
| **Request Tracing** | Backend tự sinh UUID cho header `X-Request-ID` (hoặc kế thừa từ client nếu hợp lệ) và trả về trong cả Response Header lẫn `meta.request_id` / `error.request_id` (`NFR-021`). |

### 2.2. Cấu trúc Response thống nhất

```json
// 1. Response một đối tượng (HTTP 200 / 201)
{
  "data": {
    "id": "3f2b8c1e-5d7a-4e0b-9c1d-2a6f8e4b7d10",
    "node_id": "aws-ap-se1-web-01",
    "status": "UP"
  },
  "meta": {
    "request_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7"
  }
}

// 2. Response danh sách phân trang (HTTP 200)
{
  "data": [
    { "id": "3f2b8c1e-5d7a-4e0b-9c1d-2a6f8e4b7d10", "node_id": "aws-ap-se1-web-01" },
    { "id": "9a1d4f2c-8b3e-4c1a-b5d6-7e8f9a0b1c2d", "node_id": "dc1-rack02-db-01" }
  ],
  "meta": {
    "request_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "pagination": { "page": 1, "page_size": 20, "total_items": 57, "total_pages": 3 },
    "warnings": [
      {
        "code": "PROMETHEUS_UNAVAILABLE",
        "message": "Không truy vấn được Prometheus; trạng thái node được đặt UNKNOWN."
      }
    ]
  }
}

// 3. Response lỗi chuẩn (HTTP 4xx / 5xx)
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Tham số đầu vào không hợp lệ.",
    "details": [
      { "field": "page_size", "issue": "Giá trị phải nằm trong khoảng từ 1 đến 100." }
    ],
    "request_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7"
  }
}
```

### 2.3. Bảng mã trạng thái HTTP và Mã lỗi nghiệp vụ

| HTTP | `error.code` | Ngữ cảnh phát sinh & Quy tắc xử lý |
| :--- | :--- | :--- |
| **200 / 201 / 204** | `–` | `200 OK`; `201 Created` (kèm header `Location: /api/.../{id}`); `204 No Content` (khi xóa thành công). |
| **400** | `BAD_REQUEST` | Payload không phải JSON hợp lệ hoặc thiếu header `Content-Type: application/json`. |
| **401** | `UNAUTHORIZED` | Thiếu token, token sai chữ ký hoặc `access_token` đã hết hạn. |
| **403** | `FORBIDDEN` | Tài khoản không có vai trò được phép thực hiện thao tác (`NFR-010`). |
| **404** | `NOT_FOUND` | Không tìm thấy tài nguyên theo `id` hoặc `fingerprint`. |
| **409** | `CONFLICT` | Xung đột dữ liệu duy nhất: trùng `node_id` (`DR-002`), trùng tên service/email, hoặc trùng liên kết alert. |
| **409** | `INVALID_STATE_TRANSITION` | Chuyển trạng thái Incident vi phạm ma trận tại **Mục 7.2**. |
| **422** | `VALIDATION_ERROR` | Sai kiểu dữ liệu, giá trị enum ngoài danh sách, field sort/filter ngoài whitelist, thiếu `resolution_note` khi resolve, hoặc `alert_fingerprints` không tồn tại / không thuộc phạm vi hợp lệ (`BR-009`). |
| **422** | `RANGE_TOO_LARGE` | Khoảng thời gian `[from, to)` hoặc số điểm dữ liệu vượt quá giới hạn cho phép tại **Mục 5.3**. |
| **502** | `UPSTREAM_ERROR` | Prometheus hoặc Alertmanager phản hồi mã lỗi HTTP 4xx/5xx bất thường. |
| **503** | `PROMETHEUS_UNAVAILABLE`<br>`ALERTMANAGER_UNAVAILABLE`<br>`DATABASE_UNAVAILABLE` | Không thể thiết lập kết nối tới nguồn dữ liệu tương ứng. |
| **504** | `UPSTREAM_TIMEOUT` | Truy vấn tới Prometheus hoặc Alertmanager vượt quá timeout cấu hình (mặc định `5s`). |

* **Degraded Mode (Inventory):** Các endpoint inventory (`/nodes`, `/containers`, `/services`, `/environments`): nếu Prometheus lỗi vẫn trả HTTP `200` từ PostgreSQL, đặt `status = UNKNOWN` (hoặc `metrics = null`) và gắn cảnh báo vào `meta.warnings`. Lỗi của một node không làm hỏng response của các node khác.
* **Strict Mode (Metrics):** Các endpoint metrics (`/api/monitoring/nodes/...`, `/containers/...`): trả `503` hoặc `504` vì không có dữ liệu time-series dự phòng.
* **Partial Overview:** Endpoint `/api/monitoring/overview`: luôn trả `200`; phần dữ liệu nào lỗi được đặt `null` và báo rõ trạng thái trong đối tượng `data_sources` (chi tiết **Mục 5.4**).

### 2.4. Quy ước Phân trang, Sắp xếp và Lọc

* **Phân trang:** `page` (int, mặc định `1`, `>= 1`) và `page_size` (int, mặc định `20`, `1..100`). Tổng trang `total_pages = ceil(total_items / page_size)`.
* **Sắp xếp (`sort`):** Tham số `sort` nhận danh sách field cách nhau bởi dấu phẩy, tiền tố `-` biểu thị giảm dần (ví dụ: `sort=-severity,created_at`). Nếu truyền field ngoài whitelist của endpoint đó, trả `422 VALIDATION_ERROR`. Không hỗ trợ sort theo metric Prometheus trong MVP.
* **Lọc (`filter`) & Tìm kiếm (`q`):** Lọc khớp chính xác theo tên field (`?environment=CLOUD&status=DOWN`). Nhiều giá trị trên cùng một field phân tách bằng dấu phẩy hiểu là phép `OR` (`?status=DOWN,UNKNOWN`); giữa các field khác nhau hiểu là `AND`. Tìm kiếm `q` tìm chuỗi con không phân biệt hoa thường (`ILIKE`) trên các field văn bản quy định riêng ở từng bảng.
* **Khoảng thời gian:** Tham số `from` và `to` dùng chuẩn ISO 8601 UTC, áp dụng khoảng nửa mở `[from, to)`. Bộ lọc không bao giờ trộn lẫn dữ liệu giữa các environment độc lập khi lọc theo `environment_id`.

---

## 3. Host API (Environment & Node)

### 3.1. Bảng đặc tả Endpoint Host API

| API ID | Method & Endpoint | Mục đích & Req | Ưu tiên | Filter / Sort / Search (`q`) | Request & Response Schema |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **API-001** | `GET /api/environments` | Danh sách môi trường kèm số node & trạng thái tổng hợp (`FR-ENV-001, 006`) | Must | **Filter:** `type`<br>**Search (`q`):** `name`, `description`<br>**Sort:** `name`, `created_at` (mặc định: `name`) | **Query:** `PaginationQuery` + `type`, `q`, `sort`<br>**Res 200:** `PaginatedResponse<EnvironmentSummary>` |
| **API-002** | `GET /api/environments/{id}` | Chi tiết môi trường, metadata, thống kê node theo trạng thái (`FR-ENV-003, 005`) | Must | **Path:** `id` (UUID) | **Res 200:** `SingleResponse<EnvironmentDetail>`<br>**Res 404:** `NOT_FOUND` |
| **API-003** | `PATCH /api/environments/{id}` | Cập nhật tên, mô tả, metadata môi trường (`FR-ENV-005`) | Must | **Path:** `id` (UUID) | **Body:** `EnvironmentUpdateRequest`<br>**Res 200:** `SingleResponse<EnvironmentDetail>`<br>**Res 404 / 422** |
| **API-004** | `GET /api/nodes` | Danh sách node, hỗ trợ đính kèm metrics tức thời cho UI list (`FR-NODE-001, 003, 009, UI-003/005`) | Must | **Filter:** `environment_id`, `env_type`, `status`, `provider`, `region`, `dc`, `rack`<br>**Query phụ:** `include=latest_metrics`<br>**Search (`q`):** `node_id`, `hostname`, `ip_address`<br>**Sort:** `node_id`, `hostname`, `status`, `dc`, `created_at` (mặc định: `node_id`) | **Query:** `NodeListQuery`<br>**Res 200:** `PaginatedResponse<NodeItem>` (kèm `latest_metrics` nếu `include=latest_metrics`) |
| **API-005** | `GET /api/nodes/filter-options` | Lấy danh sách giá trị hiện có để dựng dropdown bộ lọc (`FR-CLOUD-008, FR-DC-006`) | Should | **Filter:** `environment_id` (tùy chọn để lọc cascade theo môi trường) | **Res 200:** `SingleResponse<NodeFilterOptions>` (`providers`, `regions`, `dcs`, `racks`, `statuses`) |
| **API-006** | `GET /api/nodes/grouped` | Gom nhóm node theo cấu trúc DC -> Rack (hoặc Provider -> Region) kèm tổng hợp trạng thái (`FR-DC-008`) | Should | **Filter:** `environment_id`, `status`<br>**Query:** `group_by` (`dc_rack` \| `provider_region`, mặc định: `dc_rack`) | **Res 200:** `SingleResponse<NodeGroupedResponse>` |
| **API-007** | `GET /api/nodes/{id}` | Chi tiết node, nhãn Prometheus, metadata và trạng thái kết nối (`FR-NODE-008`) | Must | **Path:** `id` (UUID) | **Res 200:** `SingleResponse<NodeDetail>`<br>**Res 404:** `NOT_FOUND` |
| **API-008** | `GET /api/nodes/{id}/containers` | Danh sách container đang chạy trên node (`FR-CON-005`) | Should | **Path:** `id` (UUID)<br>**Filter:** `status`<br>**Search (`q`):** `name`, `image`<br>**Sort:** `name`, `status`, `created_at` (mặc định: `name`) | **Res 200:** `PaginatedResponse<ContainerItem>`<br>**Res 404:** `NOT_FOUND` |
| **API-009** | `GET /api/nodes/{id}/services` | Danh sách service được ánh xạ tới node (`FR-SVC-004`) | Should | **Path:** `id` (UUID)<br>**Filter:** `status`<br>**Search (`q`):** `name`<br>**Sort:** `name`, `status` (mặc định: `name`) | **Res 200:** `PaginatedResponse<ServiceItem>`<br>**Res 404:** `NOT_FOUND` |

### 3.2. Chi tiết hỗ trợ UI List Metrics (`UI-003/005`) & DC Grouping (`FR-DC-008`)

* **Batch Latest Metrics trên `GET /api/nodes`:** Để màn hình danh sách Node (`UI-003/005`) hiển thị được cột CPU % và RAM % mà không phải gọi $N$ request lẻ, `GET /api/nodes` hỗ trợ tham số `?include=latest_metrics`. Khi bật tham số này, Backend thực hiện 2 truy vấn batch vector tới Prometheus (`cpu_usage_percent` và `memory_usage_percent`) và ghép vào từng phần tử node dưới khóa `latest_metrics: { "cpu_usage_percent": 42.5, "memory_usage_percent": 68.1, "collected_at": "..." }`. Nếu Prometheus lỗi, `latest_metrics` là `null` và gắn `meta.warnings`.
* **Gom nhóm DC/Rack (`API-006`):** Endpoint `GET /api/nodes/grouped?group_by=dc_rack` trả về cây phân cấp các Data Center, bên trong mỗi DC là danh sách Rack, trong mỗi Rack là số lượng node theo trạng thái (`up`, `down`, `unknown`) và danh sách tóm tắt các node thuộc rack đó.

---

## 4. Service & Container API

| API ID | Method & Endpoint | Mục đích & Req | Ưu tiên | Filter / Sort / Search (`q`) | Request & Response Schema |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **API-010** | `GET /api/containers` | Danh sách container, hỗ trợ đính kèm CPU/RAM tức thời (`FR-CON-001, 002, 005`) | Must | **Filter:** `node_id`, `environment_id`, `status`<br>**Query phụ:** `include=latest_metrics`<br>**Search (`q`):** `name`, `runtime_id`, `image`<br>**Sort:** `name`, `status`, `started_at` (mặc định: `name`) | **Query:** `ContainerListQuery`<br>**Res 200:** `PaginatedResponse<ContainerItem>` |
| **API-011** | `GET /api/containers/{id}` | Chi tiết container và thông tin node vật lý/ảo đang chứa (`FR-CON-007`) | Should | **Path:** `id` (UUID) | **Res 200:** `SingleResponse<ContainerDetail>`<br>**Res 404:** `NOT_FOUND` |
| **API-012** | `GET /api/services` | Danh sách dịch vụ giám sát, trạng thái khả dụng & số alert mở (`FR-SVC-001, 002, 003`) | Must | **Filter:** `environment_id`, `status`, `protocol`<br>**Search (`q`):** `name`, `endpoint_url`<br>**Sort:** `name`, `status`, `created_at` (mặc định: `name`) | **Query:** `ServiceListQuery`<br>**Res 200:** `PaginatedResponse<ServiceItem>` |
| **API-013** | `GET /api/services/{id}` | Chi tiết dịch vụ, danh sách node/container ánh xạ & alert liên quan (`FR-SVC-004, 006`) | Should | **Path:** `id` (UUID) | **Res 200:** `SingleResponse<ServiceDetail>`<br>**Res 404:** `NOT_FOUND` |
| **API-014** | `POST /api/services` | Khai báo dịch vụ mới cần giám sát & ánh xạ tài nguyên (`FR-SVC-001`) | Must | `–` | **Body:** `ServiceCreateRequest`<br>**Res 201:** `SingleResponse<ServiceDetail>`<br>**Res 409** (trùng tên) / **422** |
| **API-015** | `PATCH /api/services/{id}` | Cập nhật endpoint kiểm tra, ánh xạ node/container hoặc mô tả (`FR-SVC-004`) | Must | **Path:** `id` (UUID) | **Body:** `ServiceUpdateRequest`<br>**Res 200:** `SingleResponse<ServiceDetail>`<br>**Res 404 / 409 / 422** |

### 4.1. Dữ liệu cho màn hình danh sách và chi tiết Container

API-010 tìm theo `name`, `image` và `runtime_id`. `runtime_id` là ID của Docker/Containerd, tương ứng với ID container từ cAdvisor. Bộ lọc `node_id` nhận UUID của node (`nodes.id`). Khi sắp xếp theo `started_at`, các bản ghi có thời điểm khởi chạy `null` nằm cuối theo cả hai chiều.

API-010 chỉ đưa trường `latest_metrics` vào từng bản ghi khi client gửi `include=latest_metrics`. Backend truy vấn CPU và RAM theo batch, rồi ghép kết quả vào các container trên trang theo cặp `nodes.node_id` và `containers.runtime_id`.

| Trường trong `latest_metrics` | Kiểu | Đơn vị và ý nghĩa |
| :--- | :--- | :--- |
| `cpu_usage_percent` | `number` hoặc `null` | Phần trăm của một vCPU, tính từ mức sử dụng CPU trung bình trong 5 phút. Giá trị có thể vượt `100` khi dùng nhiều vCPU. |
| `memory_usage_bytes` | `integer` hoặc `null` | RAM working set theo byte, lấy từ `container_memory_working_set_bytes`. |
| `collected_at` | Chuỗi ISO 8601 UTC hoặc `null` | Thời điểm mới nhất trong các mẫu CPU/RAM được trả về, dùng hậu tố `Z`. |

Khi chỉ có một chỉ số, trường còn lại là `null`. Khi thiếu cả hai mẫu, `latest_metrics` là `null`. Giá trị đo được bằng `0` được giữ nguyên. Nếu truy vấn Prometheus lỗi, API-010 và API-011 vẫn trả HTTP `200` từ PostgreSQL với `meta.warnings` có mã `PROMETHEUS_UNAVAILABLE`. Trạng thái trả `UNKNOWN` khi dữ liệu nguồn để suy diễn trạng thái không khả dụng.

Màn hình chi tiết gọi API-011 để lấy metadata, trạng thái và `data.node`. Trường `node.id` là UUID của node và bằng `data.node_id`. Trường `node.node_id` là mã node dùng trong Prometheus. Hai trường còn lại là `node.hostname` và `node.status` (`UP`, `DOWN`, `UNKNOWN`).

Để tải CPU/RAM tức thời cho màn hình chi tiết, gọi API-019 với `data.id` từ API-011. Với prefix `/api/v1`, request là `GET /api/v1/monitoring/containers/{id}?metrics=container_cpu_usage_percent,container_memory_usage_bytes`. Bỏ `metrics` để lấy cả hai chỉ số theo mặc định. Đọc `value`, `unit` và `timestamp` tại `data.metrics` theo từng metric key. Khi API-019 trả `503` hoặc `504`, màn hình vẫn hiển thị dữ liệu từ API-011 và đánh dấu phần metrics là không khả dụng.

---

## 5. Monitoring Metrics API

### 5.1. Bảng đặc tả Endpoint Monitoring Metrics

| API ID | Method & Endpoint | Mục đích & Req | Ưu tiên | Tham số Query bắt buộc & tùy chọn | Response Schema |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **API-016** | `GET /api/monitoring/nodes/{id}` | Lấy giá trị metrics tức thời (instant) của một node (`FR-NODE-004→007, 011, BR-014`) | Must | **Path:** `id` (UUID)<br>**Query:** `metrics` (tùy chọn, danh sách key cách nhau dấu phẩy; mặc định trả toàn bộ 8 metric phạm vi node) | **Res 200:** `SingleResponse<InstantMetricsResponse>`<br>**Res 404 / 422 / 503 / 504** |
| **API-017** | `GET /api/monitoring/overview` | Tổng quan toàn hệ thống cho trang Dashboard chính (`FR-DASH-001, 003, 004`) | Must | **Query:** `environment_id` (tùy chọn; bỏ trống = tổng hợp toàn hệ thống) | **Res 200:** `SingleResponse<MonitoringOverviewResponse>` (luôn `200`, kèm `data_sources`) |
| **API-018** | `GET /api/monitoring/nodes/{id}/range` | Chuỗi thời gian (time-series) metrics của node (`FR-NODE-010`) | Must | **Path:** `id` (UUID)<br>**Query bắt buộc:** `metrics`, `from`, `to`<br>**Query tùy chọn:** `step` (mặc định tự tính theo khoảng thời gian) | **Res 200:** `SingleResponse<RangeMetricsResponse>`<br>**Res 404 / 422** (`VALIDATION_ERROR`, `RANGE_TOO_LARGE`) / **503 / 504** |
| **API-019** | `GET /api/monitoring/containers/{id}` | Lấy giá trị metrics tức thời của một container (`FR-CON-003, 004`) | Must | **Path:** `id` (UUID)<br>**Query:** `metrics` (tùy chọn; mặc định trả toàn bộ 2 metric phạm vi container) | **Res 200:** `SingleResponse<InstantMetricsResponse>`<br>**Res 404 / 422 / 503 / 504** |
| **API-020** | `GET /api/monitoring/containers/{id}/range` | Chuỗi thời gian metrics của một container (`FR-CON-003, 004`) | Must | **Path:** `id` (UUID)<br>**Query bắt buộc:** `metrics`, `from`, `to`<br>**Query tùy chọn:** `step` | **Res 200:** `SingleResponse<RangeMetricsResponse>`<br>**Res 404 / 422 / 503 / 504** |

### 5.2. Danh mục Metric Key được phép (Whitelist)

| Metric Key | Phạm vi | Đơn vị | Nguồn & Ghi chú kỹ thuật |
| :--- | :--- | :--- | :--- |
| `cpu_usage_percent` | `node` | `percent` (`0..100`) | Node Exporter — `100 - avg(rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100` |
| `memory_usage_percent` | `node` | `percent` (`0..100`) | Node Exporter — `(1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100` |
| `disk_usage_percent` | `node` | `percent` (`0..100`) | Node Exporter — `mountpoint="/"` (root filesystem) |
| `network_receive_bytes_per_sec` | `node` | `bytes_per_second` | Node Exporter — tổng băng thông nhận trên các interface vật lý/chính (loại trừ `lo`) |
| `network_transmit_bytes_per_sec` | `node` | `bytes_per_second` | Node Exporter — tổng băng thông truyền trên các interface vật lý/chính (loại trừ `lo`) |
| `disk_read_bytes_per_sec` | `node` | `bytes_per_second` | Node Exporter — `rate(node_disk_read_bytes_total[5m])` |
| `disk_write_bytes_per_sec` | `node` | `bytes_per_second` | Node Exporter — `rate(node_disk_written_bytes_total[5m])` |
| `temperature_celsius` | `node` | `celsius` | Node Exporter (`hwmon`). **Lưu ý:** Trên VM Cloud hoặc Container không có cảm biến phần cứng sẽ luôn trả `null` (`BR-014`). |
| `container_cpu_usage_percent` | `container` | `percent` | cAdvisor — `rate(container_cpu_usage_seconds_total[5m]) * 100` (tính theo % của 1 vCPU core, có thể `>100%` nếu container dùng đa nhân). |
| `container_memory_usage_bytes` | `container` | `bytes` | cAdvisor — `container_memory_working_set_bytes` |
| `service_up` | `service` | `boolean_gauge` (`0` \| `1`) | Blackbox Exporter / Service Probe — `probe_success` (`1` = UP, `0` = DOWN). Dùng cho tính khả dụng dịch vụ (`FR-SVC-003`). |
| `service_response_time_ms` | `service` | `milliseconds` | Blackbox Exporter / Service Probe — `probe_duration_seconds * 1000` (`FR-SVC-003`). |

### 5.3. Quy tắc tham số & Ngưỡng chống quá tải cho Endpoint `/range`

| Tham số | Kiểu & Định dạng | Ràng buộc & Giá trị mặc định |
| :--- | :--- | :--- |
| `metrics` | `string` (comma-separated) | Bắt buộc trên `/range`; tùy chọn trên instant endpoint. Mọi key phải thuộc **Bảng 5.2** và đúng phạm vi (`node`/`container`). Sai trả `422 VALIDATION_ERROR`. |
| `from` | ISO 8601 UTC `string` | Bắt buộc trên `/range`. Thời điểm bắt đầu (bao gồm). |
| `to` | ISO 8601 UTC `string` | Bắt buộc trên `/range`. Thời điểm kết thúc (không bao gồm). Phải thỏa điều kiện `from < to`. |
| `step` | `string` (duration) hoặc `int` (giây) | Tùy chọn. Chấp nhận số giây (ví dụ `60`) hoặc chuỗi Prometheus duration (`15s`, `1m`, `5m`, `1h`). **Tối thiểu:** `15s` (15 giây). Nếu bỏ trống, Backend tự chọn step tối ưu để trả về khoảng `240–360` điểm dữ liệu. |
| **Ngưỡng `RANGE_TOO_LARGE`** | Kiểm tra số điểm & khoảng thời gian | 1. **Khoảng thời gian tối đa:** `(to - from) <= 30 ngày` ($2.592.000\text{ giây}$).<br>2. **Số điểm tối đa trên mỗi chuỗi:** $\lceil(\text{to} - \text{from}) / \text{step}\rceil \le 1.440\text{ điểm}$ (tương đương 24h với step `1m` hoặc 30 ngày với step `30m`).<br>Vi phạm một trong hai điều kiện trên trả HTTP `422` với `error.code = RANGE_TOO_LARGE`. |

### 5.4. Cấu trúc `data_sources` trong `GET /api/monitoring/overview`

Endpoint `GET /api/monitoring/overview` tổng hợp dữ liệu từ cả 3 nguồn (PostgreSQL, Prometheus, Alertmanager). Để tránh sập toàn trang Dashboard khi một thành phần gặp sự cố, response luôn trả HTTP `200` và đính kèm khối `data_sources` mô tả sức khỏe từng nguồn:

```json
{
  "data": {
    "nodes": { "total": 24, "up": 22, "down": 1, "unknown": 1 },
    "containers": { "total": 86, "running": 82, "exited": 3, "unknown": 1 },
    "services": { "total": 12, "up": 11, "down": 1, "degraded": 0, "unknown": 0 },
    "alerts": null,
    "incidents": { "open": 2, "detected": 1, "acknowledged": 1, "investigating": 0 },
    "avg_resource_usage": {
      "cpu_usage_percent": 41.8,
      "memory_usage_percent": 64.2,
      "disk_usage_percent": 53.0
    },
    "data_sources": {
      "postgresql": { "status": "UP", "latency_ms": 4, "error": null },
      "prometheus": { "status": "UP", "latency_ms": 18, "error": null },
      "alertmanager": { "status": "DOWN", "latency_ms": 5002, "error": "ALERTMANAGER_UNAVAILABLE: Connection timeout after 5000ms" }
    }
  },
  "meta": {
    "request_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "warnings": [
      { "code": "ALERTMANAGER_UNAVAILABLE", "message": "Không lấy được cảnh báo từ Alertmanager." }
    ]
  }
}
```

Khi Alertmanager hoạt động, `alerts` có dạng `{"firing": 3, "critical": 1, "warning": 2, "info": 0, "inhibited": 1}`.
Cảnh báo bị ức chế được đếm riêng trong `inhibited`. Các bộ đếm theo mức độ chỉ tính cảnh báo đang firing.
Nếu cả ba nguồn hoạt động, `meta.warnings` là `[]` và `error` của từng nguồn là `null`.

---

## 6. Alert API (Active Alerts, Inhibition & Alert History)

### 6.1. Bảng đặc tả Endpoint Alert API

| API ID | Method & Endpoint | Mục đích & Req | Ưu tiên | Filter / Sort / Search (`q`) | Request & Response Schema |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **API-021** | `GET /api/alerts` | Danh sách alert hiện hành từ Alertmanager (bao gồm cả alert bị inhibited) (`FR-ALT-004, 006, 009`) | Must | **Filter:** `environment_id`, `severity`, `state` (`FIRING`, `INHIBITED`, `SUPPRESSED`), `node_id`, `service_id`, `alertname`<br>**Query phụ:** `include_inhibited` (`bool`, mặc định `true`)<br>**Search (`q`):** `alertname`, `summary`, `instance`<br>**Sort:** `severity`, `starts_at`, `alertname` (mặc định: `-severity,-starts_at`) | **Query:** `AlertListQuery`<br>**Res 200:** `PaginatedResponse<AlertItem>`<br>**Res 503 / 504** |
| **API-022** | `GET /api/alerts/groups` | Alert gom nhóm theo cấu hình `route/group_by` của Alertmanager (`FR-ALT-007, 014`) | Must | **Filter:** `environment_id`, `severity`, `state` | **Res 200:** `SingleResponse<list[AlertGroupItem]>`<br>**Res 503 / 504** |
| **API-023** | `GET /api/alerts/summary` | Đếm số alert đang hoạt động theo `severity` và `environment` cho Dashboard (`FR-DASH-005`) | Must | **Filter:** `environment_id`, `include_inhibited` (`bool`, mặc định `false`) | **Res 200:** `SingleResponse<AlertSummaryResponse>`<br>**Res 503 / 504** |
| **API-024** | `GET /api/alerts/{fingerprint}` | Chi tiết một alert theo fingerprint (xem ghi chú đối chiếu SRS 6.2 bên dưới) (`FR-ALT-005, 009`) | Must | **Path:** `fingerprint` (`string`, 16-char hex) | **Res 200:** `SingleResponse<AlertDetail>`<br>**Res 404:** `NOT_FOUND` |
| **API-025** | `GET /api/alerts/history` | Lịch sử alert đã kích hoạt và đã phục hồi (lưu trong PostgreSQL) (`FR-ALT-012, 013`) | Should | **Filter:** `environment_id`, `severity`, `status` (`FIRING`, `RESOLVED`), `fingerprint`, `node_id`, `from`, `to`<br>**Search (`q`):** `alertname`, `summary`<br>**Sort:** `starts_at`, `ends_at`, `severity` (mặc định: `-starts_at`) | **Query:** `AlertHistoryQuery`<br>**Res 200:** `PaginatedResponse<AlertHistoryItem>` |
| **API-026** | `POST /api/webhooks/alertmanager` | Internal Webhook nhận sự kiện firing/resolved từ Alertmanager để ghi Alert History & cập nhật mốc phục hồi (`FR-ALT-012, 013`) | Should | **Header:** `X-Webhook-Token` (shared secret nội bộ, không dùng JWT user) | **Body:** `AlertmanagerWebhookPayload`<br>**Res 200:** `{ "status": "accepted", "processed": 3 }` |

---

## 7. Incident API, Ma trận Trạng thái & KPI Thời gian

### 7.1. Bảng đặc tả Endpoint Incident API

| API ID | Method & Endpoint | Mục đích & Requirement | Ưu tiên | Filter / Sort / Search (`q`) | Request & Response Schema |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **API-027** | `GET /api/incidents` | Danh sách sự cố (incident), phân trang, lọc, sắp xếp (`FR-INC-002, 009`) | Must | **Filter:** `environment_id`, `status`, `severity`, `assignee_id`, `from`, `to`<br>**Search (`q`):** `title`, `description`<br>**Sort:** `created_at`, `updated_at`, `severity`, `status` (mặc định: `-created_at`) | **Query:** `IncidentListQuery`<br>**Res 200:** `PaginatedResponse<IncidentItem>` |
| **API-028** | `POST /api/incidents` | Tạo incident mới (từ danh sách alert hoặc tạo thủ công), tự động ghi nhận mốc $T_0/T_1$ (`FR-INC-001, 010, 012, BR-009`) | Must | `–` | **Body:** `IncidentCreateRequest`<br>**Res 201:** `SingleResponse<IncidentDetail>`<br>**Res 409 / 422** |
| **API-029** | `GET /api/incidents/summary` | Thống kê số lượng incident theo trạng thái và mức độ nghiêm trọng (`FR-DASH-006`) | Must | **Filter:** `environment_id`, `from`, `to` | **Res 200:** `SingleResponse<IncidentSummaryResponse>` |
| **API-030** | `GET /api/incidents/{id}` | Chi tiết incident, danh sách alert liên kết và các chỉ số KPI thời gian (MTTA, MTTR) (`FR-INC-003, 010, 012`) | Must | **Path:** `id` (UUID) | **Res 200:** `SingleResponse<IncidentDetail>`<br>**Res 404:** `NOT_FOUND` |
| **API-031** | `PATCH /api/incidents/{id}` | Chuyển trạng thái, gán người xử lý, cập nhật thông tin & ghi chú xử lý (`FR-INC-004→007, 011, 012`) | Must | **Path:** `id` (UUID) | **Body:** `IncidentUpdateRequest`<br>**Res 200:** `SingleResponse<IncidentDetail>`<br>**Res 404 / 409** (`INVALID_STATE_TRANSITION`) / **422** |
| **API-032** | `GET /api/incidents/{id}/timeline` | Lấy lịch sử chuyển trạng thái và nhật ký xử lý (audit log) của incident (`FR-INC-008`) | Must | **Path:** `id` (UUID)<br>**Sort:** `created_at` (mặc định: `created_at` tăng dần) | **Res 200:** `PaginatedResponse<IncidentTimelineItem>`<br>**Res 404:** `NOT_FOUND` |
| **API-033** | `POST /api/incidents/{id}/alerts` | Liên kết thêm một hoặc nhiều alert vào incident đang mở (`FR-INC-010, BR-009`) | Should | **Path:** `id` (UUID) | **Body:** `IncidentLinkAlertsRequest`<br>**Res 200:** `SingleResponse<IncidentDetail>`<br>**Res 404 / 409 / 422** |

### 7.2. Ma trận chuyển trạng thái Incident (State Transition Matrix)

Vòng đời Incident gồm 5 trạng thái tuần tự: `DETECTED` $\rightarrow$ `ACKNOWLEDGED` $\rightarrow$ `INVESTIGATING` $\rightarrow$ `RESOLVED` $\rightarrow$ `CLOSED`. Mọi yêu cầu chuyển trạng thái qua `PATCH /api/incidents/{id}` phải tuân thủ bảng chuyển đổi dưới đây; nếu vi phạm sẽ trả HTTP `409 INVALID_STATE_TRANSITION`:

| Trạng thái hiện tại | Trạng thái đích hợp lệ | Điều kiện & Quy tắc nghiệp vụ bắt buộc |
| :--- | :--- | :--- |
| **`DETECTED`** | `ACKNOWLEDGED`<br>`INVESTIGATING`<br>`RESOLVED` | Cho phép xác nhận (`ACKNOWLEDGED`), bắt đầu điều tra ngay (`INVESTIGATING`) hoặc đóng nhanh (`RESOLVED`) nếu sự cố đã tự phục hồi. Nếu chuyển thẳng sang `RESOLVED`, bắt buộc truyền `resolution_note`. |
| **`ACKNOWLEDGED`** | `INVESTIGATING`<br>`RESOLVED` | Cho phép chuyển sang điều tra hoặc giải quyết trực tiếp (bắt buộc `resolution_note` khi sang `RESOLVED`). Không được quay ngược về `DETECTED`. |
| **`INVESTIGATING`** | `RESOLVED` | Chỉ được phép chuyển sang `RESOLVED` khi hoàn tất xử lý. Bắt buộc truyền `resolution_note` (chuỗi không rỗng, tối thiểu 5 ký tự) theo `FR-INC-006`; thiếu trả `422 VALIDATION_ERROR`. |
| **`RESOLVED`** | `CLOSED`<br>`INVESTIGATING` (Re-open) | Cho phép xác nhận đóng hẳn (`CLOSED`) hoặc mở lại (`INVESTIGATING`) nếu sự cố tái phát trước khi đóng. Khi mở lại, Backend xóa giá trị `resolved_at` ($T_3$) và ghi nhận sự kiện `REOPENED` vào timeline. |
| **`CLOSED`** | Không có (Terminal State) | Trạng thái kết thúc hoàn toàn. Mọi yêu cầu đổi trạng thái từ `CLOSED` đều trả `409 INVALID_STATE_TRANSITION` (nếu tái phát sau khi đã `CLOSED`, vận hành viên tạo Incident mới). |

### 7.3. Các mốc thời gian KPI của Incident (`FR-INC-012`)

| Mốc / Chỉ số | Tên trường JSON | Cách xác định & Công thức tính |
| :--- | :--- | :--- |
| **$T_0$ (Thời điểm phát sinh)** | `started_at` | Nếu tạo từ alert: lấy giá trị `starts_at` sớm nhất trong các alert được liên kết. Nếu tạo thủ công: cho phép nhập hoặc mặc định bằng `created_at` ($T_1$). |
| **$T_1$ (Thời điểm ghi nhận)** | `created_at` | Thời điểm bản ghi Incident được tạo trong hệ thống (tự động sinh khi gọi `POST /api/incidents`). |
| **$T_2$ (Thời điểm xác nhận)** | `acknowledged_at` | Thời điểm Incident lần đầu chuyển từ `DETECTED` sang `ACKNOWLEDGED` (hoặc chuyển thẳng sang `INVESTIGATING`/`RESOLVED` nếu bỏ qua bước). |
| **$T_{\text{stop}}$ (Ngừng tác động)** | `impact_stopped_at` | Thời điểm tất cả alert liên kết với incident chuyển sang trạng thái `RESOLVED` (cập nhật tự động qua Alertmanager webhook hoặc nhập tay khi resolve). Có thể `null` nếu tạo thủ công. |
| **$T_3$ (Thời điểm giải quyết)** | `resolved_at` | Thời điểm Incident chuyển sang trạng thái `RESOLVED`. |
| **$T_4$ (Thời điểm đóng)** | `closed_at` | Thời điểm Incident chuyển sang trạng thái `CLOSED`. |
| **MTTA (giây)** | `mtta_seconds` | Mean Time To Acknowledge $= (T_2 - T_1)$ tính bằng giây (`null` nếu chưa xác nhận). |
| **MTTR (giây)** | `mttr_seconds` | Mean Time To Resolve $= (T_3 - T_0)$ tính bằng giây (`null` nếu chưa giải quyết). |

### 7.4. Quy tắc kiểm tra hợp lệ khi liên kết Alert (`BR-009`, `UC-010` nhánh lỗi)

* **Xác thực tồn tại:** Khi gọi `POST /api/incidents` (kèm `alert_fingerprints`) hoặc `POST /api/incidents/{id}/alerts`: Backend kiểm tra từng fingerprint trong Alertmanager hoặc bảng `alert_history`.
* **Nhánh lỗi 1 — Không tồn tại:** Nếu fingerprint không tồn tại trong hệ thống, trả HTTP `422 VALIDATION_ERROR` với `details` chỉ rõ fingerprint không hợp lệ.
* **Nhánh lỗi 2 — Khác môi trường:** Nếu các alert được gắn vào cùng một incident thuộc về các environment khác nhau (trộn lẫn `CLOUD` và `ON_PREM`), trả HTTP `422 VALIDATION_ERROR` (vi phạm cô lập môi trường `BR-009`).
* **Nhánh lỗi 3 — Trùng lặp / Đã đóng:** Nếu alert đã được liên kết với chính incident hiện tại, trả HTTP `409 CONFLICT`. Nếu incident đang ở trạng thái `CLOSED`, trả HTTP `409 INVALID_STATE_TRANSITION` (không cho phép gắn thêm alert vào incident đã đóng).

---

## 8. User & Auth API và Health API

### 8.1. Bảng đặc tả Endpoint User & Auth API (Phạm vi phụ thuộc `OI-006`)

> **Ghi chú phạm vi:** Theo Open Issue `OI-006`, toàn bộ nhóm User & Auth API được kích hoạt khi cấu hình `AUTH_ENABLED=true`. Khi `AUTH_ENABLED=false` ở giai đoạn MVP nội bộ, các endpoint này vẫn tồn tại trên router nhưng middleware xác thực bỏ qua kiểm tra JWT.

| API ID | Method & Endpoint | Mục đích & Requirement | Ưu tiên | Quyền truy cập | Request & Response Schema |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **API-034** | `POST /api/auth/login` | Đăng nhập bằng username/email & password, cấp cặp JWT token (`FR-AUTH-001`) | Should | Công khai (Public) | **Body:** `LoginRequest`<br>**Res 200:** `SingleResponse<TokenResponse>`<br>**Res 401:** `UNAUTHORIZED` |
| **API-035** | `POST /api/auth/refresh` | Cấp mới `access_token` từ `refresh_token` còn hiệu lực (`FR-AUTH-002`) | Should | Công khai (Refresh Token) | **Body:** `RefreshTokenRequest`<br>**Res 200:** `SingleResponse<TokenResponse>`<br>**Res 401:** `UNAUTHORIZED` |
| **API-036** | `GET /api/users/me` | Lấy hồ sơ và vai trò của người dùng đang đăng nhập (`FR-USER-001`) | Should | Mọi vai trò đã xác thực | **Res 200:** `SingleResponse<UserProfile>`<br>**Res 401:** `UNAUTHORIZED` |
| **API-037** | `PUT /api/users/me/password` | Tự đổi mật khẩu của tài khoản đang đăng nhập (`FR-USER-002`) | Should | Mọi vai trò đã xác thực | **Body:** `ChangePasswordRequest`<br>**Res 200:** `SingleResponse<MessageResponse>`<br>**Res 401 / 422** |
| **API-038** | `GET /api/users` | Danh sách tài khoản người dùng trong hệ thống (`FR-USER-003`) | Should | `ADMIN`<br>(**Filter:** `role`, `is_active`; **q:** `username`, `email`, `full_name`; **Sort:** `username`, `created_at`) | **Query:** `UserListQuery`<br>**Res 200:** `PaginatedResponse<UserProfile>`<br>**Res 403:** `FORBIDDEN` |
| **API-039** | `POST /api/users` | Tạo tài khoản người dùng mới và gán vai trò (`FR-USER-004`) | Should | `ADMIN` | **Body:** `UserCreateRequest`<br>**Res 201:** `SingleResponse<UserProfile>`<br>**Res 403 / 409** (trùng username/email) / **422** |
| **API-040** | `GET /api/users/{id}` | Xem chi tiết tài khoản người dùng theo UUID (`FR-USER-003`) | Should | `ADMIN` | **Res 200:** `SingleResponse<UserProfile>`<br>**Res 403 / 404** |
| **API-041** | `PATCH /api/users/{id}` | Cập nhật họ tên, đổi vai trò (`role`) hoặc khóa/mở khóa tài khoản (`FR-USER-005`) | Should | `ADMIN` | **Body:** `UserUpdateRequest`<br>**Res 200:** `SingleResponse<UserProfile>`<br>**Res 403 / 404 / 422** |

### 8.2. Ma trận phân quyền theo 5 nhóm người dùng (Đối chiếu SRS Mục 1.3)

| Vai trò (Enum) | Nhóm người dùng SRS 1.3 | Phạm vi quyền hạn trên REST API |
| :--- | :--- | :--- |
| **`ADMIN`** | Quản trị viên hệ thống (System Administrator) | Toàn quyền trên mọi nhóm API, bao gồm quản lý tài khoản người dùng (`/api/users/*`), cấu hình Environment, Service và xử lý Incident. |
| **`CLOUD_OPERATOR`** | Vận hành viên Cloud (Cloud Operations Engineer) | Xem toàn bộ hạ tầng, cập nhật metadata Node/Environment, tạo/cập nhật Service, tạo và xử lý Incident (dữ liệu ưu tiên/lọc mặc định theo môi trường `CLOUD`). |
| **`ONPREM_OPERATOR`** | Vận hành viên On-Premise (On-Premise / DC Engineer) | Xem toàn bộ hạ tầng, cập nhật metadata Node/DC-Rack, tạo/cập nhật Service, tạo và xử lý Incident (dữ liệu ưu tiên/lọc mặc định theo môi trường `ON_PREM`). |
| **`SERVICE_OWNER`** | Chủ sở hữu dịch vụ / DevOps (Application & Service Owner) | Xem Node/Container, toàn quyền khai báo và cập nhật Service (`/api/services/*`), xem Alert và tạo/cập nhật Incident liên quan đến dịch vụ. |
| **`VIEWER`** | Người dùng chỉ xem / Quản lý (Read-Only Viewer / Manager) | Chỉ được gọi các phương thức `GET` (xem Dashboard, Host, Service, Metrics, Alert, Incident) và tự quản lý hồ sơ cá nhân (`/api/users/me*`). Mọi request `POST`/`PATCH`/`PUT`/`DELETE` trả `403 FORBIDDEN`. |

### 8.3. Bảng đặc tả Endpoint Health API

| API ID | Method & Endpoint | Mục đích & Requirement | Ưu tiên | Quyền truy cập | Request & Response Schema |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **API-042** | `GET /api/health` | Kiểm tra sức khỏe dịch vụ Backend (liveness) và trạng thái kết nối tới PostgreSQL, Prometheus, Alertmanager (readiness) kèm độ trễ từng thành phần. (`FR-HLT-001→005`) | Must | Công khai (Public — không yêu cầu JWT để phục vụ Load Balancer / K8s probe) | **Query:** `None`<br>**Res 200:** `SingleResponse<HealthCheckResponse>` (khi status là `HEALTHY` hoặc `DEGRADED`)<br>**Res 503:** `SingleResponse<HealthCheckResponse>` (khi PostgreSQL `DOWN` — trạng thái `UNHEALTHY`) |

---

## 9. Định nghĩa Enum & Quy tắc Suy diễn Trạng thái

### 9.1. Danh mục Enum chuẩn của hệ thống

| Tên Enum | Các giá trị hợp lệ (VIẾT HOA) | Nơi sử dụng |
| :--- | :--- | :--- |
| `EnvironmentType` | `CLOUD`, `ON_PREM` | `Environment.type`, bộ lọc `env_type` |
| `NodeStatus` | `UP`, `DOWN`, `UNKNOWN` | `Node.status`, Environment summary |
| `ContainerStatus` | `RUNNING`, `EXITED`, `PAUSED`, `RESTARTING`, `DEAD`, `UNKNOWN` | `Container.status` (chuẩn hóa từ Docker/cAdvisor state) |
| `ServiceStatus` | `UP`, `DOWN`, `DEGRADED`, `UNKNOWN` | `Service.status` |
| `AlertState` | `FIRING`, `INHIBITED`, `SUPPRESSED`, `RESOLVED` | `Alert.state` (Active & History) |
| `Severity` | `CRITICAL`, `WARNING`, `INFO` | `Alert.severity`, `Incident.severity` |
| `IncidentStatus` | `DETECTED`, `ACKNOWLEDGED`, `INVESTIGATING`, `RESOLVED`, `CLOSED` | `Incident.status` |
| `UserRole` | `ADMIN`, `CLOUD_OPERATOR`, `ONPREM_OPERATOR`, `SERVICE_OWNER`, `VIEWER` | `UserProfile.role` |
| `HealthStatus` | `HEALTHY`, `DEGRADED`, `UNHEALTHY` | `HealthCheckResponse.status` |

### 9.2. Quy tắc suy diễn trạng thái Node, Container và Service (`FR-NODE-003/011`, `FR-SVC-003`)

| Đối tượng | Trạng thái | Điều kiện suy diễn kỹ thuật & Ngưỡng Stale |
| :--- | :--- | :--- |
| **Node**<br>(Prometheus `up{job="node"}`) | `UP`<br>`DOWN`<br>`UNKNOWN` | • **`UP`:** Prometheus trả về `up == 1` VÀ mẫu dữ liệu mới nhất nằm trong ngưỡng tươi (`freshness <= 120 giây` so với thời điểm hiện tại).<br>• **`DOWN`:** Prometheus trả về `up == 0` (target mất kết nối / exporter ngừng phản hồi).<br>• **`UNKNOWN`:** Không kết nối được Prometheus (`503`/`504`), hoặc không tìm thấy chuỗi thời gian cho `node_id`, hoặc mẫu dữ liệu cuối cùng cũ hơn ngưỡng stale (`> 120 giây`). |
| **Container**<br>(cAdvisor / Docker) | `RUNNING`<br>`EXITED` / `PAUSED` / ...<br>`UNKNOWN` | • **`RUNNING`:** Có metric `container_last_seen` trong vòng `120 giây` gần nhất và trạng thái runtime là `running`.<br>• **`EXITED` / `PAUSED` / `RESTARTING` / `DEAD`:** Ánh xạ trực tiếp từ nhãn trạng thái container hoặc container không còn xuất hiện trong cAdvisor trong khi Node chủ quản vẫn đang `UP`.<br>• **`UNKNOWN`:** Node chủ quản đang `DOWN`/`UNKNOWN` hoặc Prometheus không khả dụng. |
| **Service**<br>(Probe + Mapping) | `UP`<br>`DOWN`<br>`DEGRADED`<br>`UNKNOWN` | • **`UP`:** Metric `service_up == 1` (nếu có endpoint probe) VÀ toàn bộ Node/Container được ánh xạ đều `UP`/`RUNNING`.<br>• **`DOWN`:** Metric `service_up == 0` HOẶC toàn bộ Node/Container ánh xạ đều `DOWN`/`EXITED`.<br>• **`DEGRADED`:** `service_up == 1` nhưng có ít nhất 1 Node/Container dự phòng trong cụm đang `DOWN`/`EXITED` (hoặc `service_response_time_ms` vượt ngưỡng cảnh báo cấu hình).<br>• **`UNKNOWN`:** Không truy vấn được Prometheus và chưa có dữ liệu probe trong `120 giây` gần nhất. |

---

## 10. Đặc tả Schema Request & Response (Pydantic v2 / OpenAPI)

Dưới đây là đặc tả đầy đủ các cấu trúc dữ liệu (Schema) tương ứng với mô hình Pydantic v2 trong Backend FastAPI (`NFR-012`) để đội ngũ Frontend triển khai TypeScript interfaces và mock data:

### 10.1. Host, Container & Service Schemas

```python
from datetime import datetime
from typing import Any, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

# --- Environment ---
class EnvironmentSummary(BaseModel):
    id: UUID
    name: str                          # VD: "AWS Production", "HCM Core DC"
    type: EnvironmentType              # CLOUD | ON_PREM
    description: str | None
    node_counts: dict[str, int]        # {"total": 12, "up": 11, "down": 1, "unknown": 0}
    created_at: datetime
    updated_at: datetime

class EnvironmentUpdateRequest(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=100)
    description: str | None = Field(None, max_length=500)
    metadata: dict[str, Any] | None = None

# --- Node ---
class NodeLatestMetrics(BaseModel):
    cpu_usage_percent: float | None
    memory_usage_percent: float | None
    collected_at: datetime | None

class NodeItem(BaseModel):
    id: UUID
    node_id: str                       # Khóa định danh duy nhất khớp nhãn Prometheus (DR-002)
    hostname: str
    ip_address: str
    environment_id: UUID
    env_type: EnvironmentType
    status: NodeStatus                 # UP | DOWN | UNKNOWN
    provider: str | None               # VD: "aws", "gcp", "vmware", "baremetal"
    region: str | None                 # VD: "ap-southeast-1"
    dc: str | None                     # VD: "DC-HCM-01"
    rack: str | None                   # VD: "RACK-A04"
    os_info: str | None
    last_seen_at: datetime | None
    latest_metrics: NodeLatestMetrics | None = None  # Chỉ điền khi ?include=latest_metrics

# --- Container ---
class ContainerListQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
    node_id: str | None = None
    environment_id: str | None = None
    status: str | None = None
    include: str | None = None
    q: str | None = None
    sort: str = "name"

class ContainerLatestMetrics(BaseModel):
    cpu_usage_percent: float | None
    memory_usage_bytes: int | None
    collected_at: datetime | None

class ContainerItem(BaseModel):
    id: UUID
    node_id: UUID
    runtime_id: str
    name: str
    image: str | None = None
    status: ContainerStatus
    started_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    latest_metrics: ContainerLatestMetrics | None = None

class NodeSummary(BaseModel):
    id: UUID
    node_id: str
    hostname: str
    status: NodeStatus

class ContainerDetail(ContainerItem):
    node: NodeSummary

# --- Service ---
class ServiceCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    environment_id: UUID
    description: str | None = None
    protocol: Literal["HTTP", "HTTPS", "TCP", "GRPC"] = "HTTP"
    endpoint_url: str | None = None
    node_ids: list[UUID] = []
    container_ids: list[UUID] = []

class ServiceUpdateRequest(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=120)
    description: str | None = None
    protocol: Literal["HTTP", "HTTPS", "TCP", "GRPC"] | None = None
    endpoint_url: str | None = None
    node_ids: list[UUID] | None = None
    container_ids: list[UUID] | None = None
```

### 10.2. Monitoring Metrics Schemas

```python
class InstantMetricValue(BaseModel):
    value: float | None                # Luôn null nếu thiếu dữ liệu (DR-009)
    unit: str
    timestamp: datetime | None

class InstantMetricsResponse(BaseModel):
    target_id: UUID
    target_type: Literal["node", "container"]
    metrics: dict[str, InstantMetricValue]

class TimeSeriesPoint(BaseModel):
    timestamp: datetime
    value: float | None

class MetricSeries(BaseModel):
    metric: str
    unit: str
    points: list[TimeSeriesPoint]

class RangeMetricsResponse(BaseModel):
    target_id: UUID
    target_type: Literal["node", "container"]
    from_time: datetime = Field(..., alias="from")
    to_time: datetime = Field(..., alias="to")
    step_seconds: int
    series: list[MetricSeries]
```

### 10.3. Alert & Incident Schemas

```python
# --- Alert ---
class AlertItem(BaseModel):
    fingerprint: str                   # Chuỗi định danh từ Alertmanager
    alertname: str
    severity: Severity                 # CRITICAL | WARNING | INFO
    state: AlertState                  # FIRING | INHIBITED | SUPPRESSED
    inhibited_by: list[str] = []       # Danh sách fingerprint của alert cha đang ức chế alert này (FR-ALT-009)
    environment_id: UUID | None
    node_id: UUID | None
    service_id: UUID | None
    instance: str
    summary: str
    description: str | None
    labels: dict[str, str]
    annotations: dict[str, str]
    starts_at: datetime
    updated_at: datetime
    incident_id: UUID | None = None    # ID incident đang liên kết (nếu có)

# --- Incident ---
class IncidentCreateRequest(BaseModel):
    title: str = Field(..., min_length=5, max_length=255)
    description: str | None = None
    severity: Severity
    environment_id: UUID
    assignee_id: UUID | None = None
    started_at: datetime | None = None # T0; nếu bỏ trống & có alert thì lấy min(starts_at) của alert
    alert_fingerprints: list[str] = [] # Danh sách fingerprint alert cần liên kết ngay khi tạo (BR-009)

class IncidentUpdateRequest(BaseModel):
    title: str | None = Field(None, min_length=5, max_length=255)
    description: str | None = None
    severity: Severity | None = None
    status: IncidentStatus | None = None
    assignee_id: UUID | None = None
    impact_stopped_at: datetime | None = None  # Tstop (FR-INC-012)
    resolution_note: str | None = None         # Bắt buộc nếu status == RESOLVED (FR-INC-006)
    comment: str | None = None                 # Ghi chú bổ sung vào timeline

class IncidentLinkAlertsRequest(BaseModel):
    alert_fingerprints: list[str] = Field(..., min_length=1)  

class IncidentDetail(BaseModel):
    id: UUID
    code: str                          # VD: "INC-2026-0042"
    title: str
    description: str | None
    status: IncidentStatus
    severity: Severity
    environment_id: UUID
    assignee: dict[str, Any] | None    # {"id": UUID, "full_name": str}
    resolution_note: str | None
    # Các mốc thời gian & KPI (FR-INC-012)
    started_at: datetime               # T0
    created_at: datetime               # T1
    acknowledged_at: datetime | None   # T2
    impact_stopped_at: datetime | None # Tstop
    resolved_at: datetime | None       # T3
    closed_at: datetime | None         # T4
    mtta_seconds: int | None
    mttr_seconds: int | None
    linked_alerts: list[AlertItem]
```

### 10.4. User, Auth & Health Schemas

```python
from pydantic import EmailStr

# --- Auth & User ---
class LoginRequest(BaseModel):
    username: str                      # Chấp nhận username hoặc email
    password: str = Field(..., min_length=6)

class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "Bearer"
    expires_in: int = 3600

class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=8)
    role: UserRole = UserRole.VIEWER

class UserUpdateRequest(BaseModel):
    full_name: str | None = None
    role: UserRole | None = None
    is_active: bool | None = None

class UserProfile(BaseModel):
    id: UUID
    username: str
    email: EmailStr
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime

# --- Health Check (API-042) ---
class DependencyHealth(BaseModel):
    status: Literal["UP", "DOWN"]
    latency_ms: int | None
    version: str | None = None
    error: str | None = None

class HealthCheckResponse(BaseModel):
    status: HealthStatus               # HEALTHY | DEGRADED | UNHEALTHY
    version: str
    uptime_seconds: int
    timestamp: datetime
    dependencies: dict[str, DependencyHealth]  # keys: "postgresql", "prometheus", "alertmanager"
```
