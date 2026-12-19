# API-015 · Cập nhật dịch vụ và liên kết tài nguyên

`PATCH /api/v1/services/{id}` nhận UUID của Service và trả HTTP 200 với
`SingleResponse[ServiceDetail]`. Khi bật xác thực, quyền ghi giống [API-014](service_create.md).

## Thử trên một Service riêng

Trong [Swagger UI](http://127.0.0.1:8000/docs), dùng `POST /api/v1/services` để tạo
Service thử trong [Environment A](service_seed.md). Chọn tên mới nếu đã chạy trước đó.
Dùng `data.id` trả về cho PATCH để giữ nguyên bộ seed A1, A2 và B1.

```json
{
  "name": "qa-patch-demo",
  "environment_id": "f0140015-0001-4ac0-8e10-00000000000a",
  "description": "Trước khi cập nhật",
  "protocol": "HTTPS",
  "endpoint_url": "https://demo.example.test/health",
  "node_ids": ["f0140015-0002-4ac0-8e10-0000000000a1"],
  "container_ids": ["f0140015-0003-4ac0-8e10-0000000000a1"]
}
```

## Các trường hợp PATCH

Mỗi dòng là một request riêng. Trường bị bỏ qua giữ nguyên giá trị. Chạy lần lượt
để kiểm tra thay đổi của từng nhóm liên kết trên cùng Service.

| Mục đích | JSON request | Kết quả mong đợi |
| --- | --- | --- |
| Sửa mô tả | `{"description":"Kiểm tra thanh toán"}` | Chỉ thay mô tả và thời điểm cập nhật |
| Xóa mô tả | `{"description":null}` | Mô tả thành `null` |
| Đổi tên | `{"name":"qa-patch-renamed"}` | Đổi tên nếu chưa trùng trong A |
| Giữ tên vừa đổi | `{"name":"qa-patch-renamed"}` | 200, giữ nguyên `updated_at` |
| Đổi giao thức và endpoint | `{"protocol":"TCP","endpoint_url":"demo.example.test:443"}` | Lưu cả hai trường |
| Xóa endpoint | `{"endpoint_url":null}` | Giữ nguyên giao thức |
| Giữ A1, thêm Node A2 | `{"node_ids":["f0140015-0002-4ac0-8e10-0000000000a1","f0140015-0002-4ac0-8e10-0000000000a2"]}` | Liên kết Node A1 giữ nguyên `created_at` |
| Chỉ giữ Node A2 | `{"node_ids":["f0140015-0002-4ac0-8e10-0000000000a2"]}` | Gỡ liên kết Node A1, Container A1 vẫn còn |
| Thay Container bằng A2 | `{"container_ids":["f0140015-0003-4ac0-8e10-0000000000a2"]}` | Node A2 giữ nguyên |
| Gửi UUID lặp | `{"node_ids":["f0140015-0002-4ac0-8e10-0000000000a2","f0140015-0002-4ac0-8e10-0000000000a2"]}` | Chỉ có một liên kết Node A2 |
| Bỏ qua mọi trường | `{}` | Không thay đổi dữ liệu |
| Gửi danh sách bằng null | `{"node_ids":null,"container_ids":null}` | Giữ nguyên cả hai nhóm liên kết |
| Gỡ hết liên kết Node | `{"node_ids":[]}` | Container A2 vẫn còn |
| Gỡ hết liên kết Container | `{"container_ids":[]}` | Không xóa Container gốc |
| Thay cả hai nhóm | `{"node_ids":["f0140015-0002-4ac0-8e10-0000000000a1"],"container_ids":["f0140015-0003-4ac0-8e10-0000000000a1"]}` | Liên kết lại Node A1 và Container A1 |

Contract chưa định nghĩa tác dụng của `null` cho danh sách. API giữ nguyên mapping
trong trường hợp này. Muốn gỡ toàn bộ liên kết của một nhóm, gửi `[]` cho nhóm đó.

## Kiểm tra lỗi

Dùng cùng UUID Service vừa tạo, ngoại trừ dòng kiểm tra 404. Khi request thất bại,
đối chiếu cả dữ liệu Service, `updated_at` và hai bảng liên kết trước và sau request.

| Mục đích | JSON request | Kết quả |
| --- | --- | --- |
| Tên trùng Service A2 | `{"name":"qa-svc-a2"}` | 409 `CONFLICT` |
| Node không tồn tại kèm mô tả hợp lệ | `{"description":"Không được lưu","node_ids":["f0140015-0002-4ac0-8e10-ffffffffffff"]}` | 422, mô tả không đổi |
| Container sai kèm yêu cầu gỡ Node | `{"node_ids":[],"container_ids":["f0140015-0003-4ac0-8e10-ffffffffffff"]}` | 422, liên kết Node vẫn còn |
| Trường bắt buộc nhận null | `{"name":null,"protocol":null}` | 422 `VALIDATION_ERROR` |
| Thay đổi khóa | `{"environment_id":"f0140015-0001-4ac0-8e10-00000000000b"}` | 422 `VALIDATION_ERROR` |
| Dùng đường dẫn `/api/v1/services/f0140015-0004-4ac0-8e10-ffffffffffff` | `{"description":"Thử 404"}` | 404 `NOT_FOUND` |

## SQL kiểm tra trước và sau

Thay UUID mẫu ở dòng cuối bằng `data.id` của Service thử. Các mảng hiển thị cả UUID
và thời điểm tạo liên kết để kiểm tra những liên kết được giữ lại. Truy vấn độc lập
hai nhóm để số dòng không bị nhân lên khi có nhiều tài nguyên.

```sql
SELECT s.id, s.environment_id, s.name, s.description, s.protocol, s.endpoint_url,
       s.is_monitored, s.created_at, s.updated_at, s.deleted_at,
       COALESCE((
           SELECT jsonb_agg(jsonb_build_object('id', sn.node_id, 'created_at', sn.created_at)
                            ORDER BY sn.node_id)
           FROM public.service_nodes sn WHERE sn.service_id = s.id
       ), '[]'::jsonb) AS nodes,
       COALESCE((
           SELECT jsonb_agg(jsonb_build_object('id', sc.container_id, 'created_at', sc.created_at)
                            ORDER BY sc.container_id)
           FROM public.service_containers sc WHERE sc.service_id = s.id
       ), '[]'::jsonb) AS containers
FROM public.services s
WHERE s.id = 'f0140015-0004-4ac0-8e10-0000000000a1'::uuid;
```
