# API-014 · Khai báo dịch vụ giám sát

`POST /api/v1/services` dùng tiền tố v1 của ứng dụng. Router Service khai báo
`/services`. Header `Location` dùng cùng đường dẫn với request và thêm UUID vừa tạo.

## Kiểm tra bằng Swagger

1. Dùng database phát triển riêng đã có [dữ liệu mẫu Service](service_seed.md). Khi chạy trên máy local, khởi động backend từ thư mục gốc bằng PowerShell.

   ```powershell
   Set-Location .\backend
   .\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

2. Mở [Swagger UI](http://127.0.0.1:8000/docs). Nếu bật `AUTH_ENABLED`, chọn **Authorize** và nhập access token hợp lệ của `ADMIN`, `CLOUD_OPERATOR`, `ONPREM_OPERATOR` hoặc `SERVICE_OWNER`.
3. Trong **Services**, chọn **POST /api/v1/services** → **Try it out**. Dán JSON bên dưới rồi chọn **Execute**. Mỗi lần tạo thành công qua Swagger sẽ lưu dữ liệu.
4. Kiểm tra HTTP 201, `Location` kết thúc bằng `data.id` và `X-Request-ID` khớp `meta.request_id`. Dùng UUID trả về trong câu SQL cuối trang.

## Request có mapping

Các UUID là khóa chính `environments.id`, `nodes.id`, `containers.id`. Nếu bỏ qua
cả hai danh sách, service được tạo với hai danh sách rỗng. UUID lặp lại chỉ tạo
một liên kết. Tên và môi trường là hai trường bắt buộc. Protocol mặc định là `HTTP`.

```json
{
  "name": "smoke-014-867ee77a20",
  "environment_id": "f0140015-0001-4ac0-8e10-00000000000a",
  "description": "Smoke test API-014",
  "protocol": "HTTPS",
  "endpoint_url": "https://api.example.test/health",
  "node_ids": ["f0140015-0002-4ac0-8e10-0000000000a1"],
  "container_ids": ["f0140015-0003-4ac0-8e10-0000000000a1"]
}
```

## Response 201

Ví dụ lấy từ lần kiểm tra có rollback. UUID và thời gian sẽ thay đổi khi chạy lại.
API tạo mới dùng trạng thái `UNKNOWN` của schema khi chưa có dữ liệu giám sát.

```http
Location: /api/v1/services/8e5dfca2-6a66-49dd-9db7-5fe56c3e8333
X-Request-ID: 3578b101-7e5d-4487-8433-c6bff31297ce
```

```json
{
  "data": {
    "name": "smoke-014-867ee77a20",
    "protocol": "HTTPS",
    "endpoint_url": "https://api.example.test/health",
    "description": "Smoke test API-014",
    "is_monitored": true,
    "id": "8e5dfca2-6a66-49dd-9db7-5fe56c3e8333",
    "environment_id": "f0140015-0001-4ac0-8e10-00000000000a",
    "status": "UNKNOWN",
    "created_at": "2026-12-16T14:03:39.758626Z",
    "updated_at": "2026-12-16T14:03:39.758626Z",
    "nodes": [
      {
        "id": "f0140015-0002-4ac0-8e10-0000000000a1",
        "node_id": "qa-svc-node-a1",
        "hostname": "qa-svc-node-a1",
        "status": "UNKNOWN"
      }
    ],
    "containers": [
      {
        "runtime_id": "a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1",
        "name": "qa-svc-container-a1",
        "image": null,
        "started_at": null,
        "id": "f0140015-0003-4ac0-8e10-0000000000a1",
        "node_id": "f0140015-0002-4ac0-8e10-0000000000a1",
        "created_at": "2026-12-16T13:43:47.377029Z",
        "updated_at": "2026-12-16T13:43:47.377029Z"
      }
    ],
    "alerts": []
  },
  "meta": {
    "request_id": "3578b101-7e5d-4487-8433-c6bff31297ce",
    "warnings": null
  }
}
```

## SQL kiểm tra ba bảng

Thay UUID ở cuối bằng `data.id` vừa nhận. Kết quả gồm một dòng cho mỗi service.
Hai mảng được truy vấn độc lập để tránh nhân số liên kết khi có nhiều node và container.

```sql
SELECT s.id, s.environment_id, s.name, s.protocol, s.is_monitored,
       ARRAY(SELECT sn.node_id FROM public.service_nodes sn
             WHERE sn.service_id = s.id ORDER BY sn.node_id) AS node_ids,
       ARRAY(SELECT sc.container_id FROM public.service_containers sc
             WHERE sc.service_id = s.id ORDER BY sc.container_id) AS container_ids
FROM public.services s
WHERE s.id = '8e5dfca2-6a66-49dd-9db7-5fe56c3e8333'::uuid;
```

## Kiểm tra lỗi

| Thao tác | Kết quả |
| --- | --- |
| Gửi lại cùng tên trong cùng môi trường khi service chưa xóa mềm | 409 `CONFLICT` |
| Dùng tên mới và thay một UUID bằng [UUID không tồn tại](service_seed.md#sql-kiểm-tra) | 422 `VALIDATION_ERROR`, trường lỗi nằm trong `error.details` |
| Bật xác thực và bỏ token hoặc dùng token không hợp lệ | 401 `UNAUTHORIZED` |
| Bật xác thực và dùng tài khoản `VIEWER` | 403 `FORBIDDEN` |
