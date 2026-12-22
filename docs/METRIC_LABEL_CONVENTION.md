# Quy ước Metric, Label, Scrape Target và phân loại Alert

**Dự án:** InfraWatch

**Phạm vi:** VMware lab host và bốn Docker container mô phỏng profile Cloud/DC

**Trạng thái:** Quy ước chuẩn cho lab; địa chỉ target thật sẽ được điền khi VM sẵn sàng

---

## 1. Mục đích và nguyên tắc

Tài liệu này chốt cách đặt nhãn để:

- So sánh metrics giữa `local`, `cloud` và `dc`.
- Nhận diện riêng vị trí, nhóm máy, rack, node, scrape endpoint và service.
- Viết PromQL/dashboard có thể lọc nhất quán.
- Đảm bảo Alertmanager inhibition chỉ ghép đúng node hoặc service.

Tên label dùng `snake_case`, giá trị ổn định, ngắn và không chứa secret, thông tin cá nhân hay dữ liệu hạ tầng nhạy cảm. Không tạo nhiều label có cùng ý nghĩa. Không dùng label có cardinality cao như container ID, request ID, URL path động hoặc timestamp.

Trong quy ước này, khái niệm **node** dùng label key hiện có `node_id`; không tạo thêm label `node` làm alias. Khái niệm **service** dùng label key hiện có `service_name`; không tạo thêm `service` làm alias.

---

## 2. Canonical labels

| Label | Bắt buộc? | Ý nghĩa và quy tắc | Giá trị lab ví dụ |
|---|---|---|---|
| `environment` | Có | Vai trò target trong lab. `local` là monitoring host; `cloud`/`dc` là profile logic trên container, không phải Cloud/DC thật. | `local`, `cloud`, `dc` |
| `site` | Có cho hạ tầng thuộc lab | Địa điểm/site vật lý hoặc lab cụ thể. Dùng để tách site; không dùng thay `environment`. Không đưa tên DC thật nếu chưa được phép. | `lab-site-01` |
| `region` | Có khi xác định được; nếu không thì bỏ | Vùng địa lý/region của cloud hoặc khu vực lab đã được phê duyệt. Khác `site`: region là vùng lớn, site là vị trí cụ thể. Không gán AWS region cho VM chỉ mô phỏng Cloud. | `lab-region-01`; hoặc region provider thật khi được phép |
| `cluster` | Có trong prototype này | Nhóm tài nguyên logic đang được InfraWatch giám sát; ở đây là `infrawatch-lab`. Đây là nhãn nhóm monitoring, **không** khẳng định đang chạy Kubernetes hay một cluster HA. | `infrawatch-lab` |
| `rack` | Chỉ khi node thuộc rack đã xác định | Rack vật lý hoặc rack giả lập. Chỉ gán cho node phù hợp; nếu không có rack thì bỏ label, không đặt chuỗi rỗng. | `rack-sim-01` |
| `node_id` | Có cho metrics/alert gắn với một host hoặc simulation container | ID ổn định của target logic; không phải địa chỉ IP hay port. Container vẫn chạy trên cùng VMware host. | `monitoring-vm-01`, `cloud-instance-01`, `dc-node-01` |
| `instance` | Có trên series scrape/probe | Địa chỉ target do Prometheus gán. Với exporter là `host:port`; với Blackbox, quy ước là địa chỉ endpoint đang được probe. Đây là định danh endpoint, không phải ID host. | `node-exporter:9100`, `10.0.0.12:9100`, `http://10.0.0.12:8080/health` |
| `service_name` | Có cho probe/service/container alert | Tên service logic ổn định; cùng một service phải có cùng tên ở Blackbox và alert container liên quan. Không gắn port hoặc URL path vào tên. | `infrawatch-backend`, `cloud-demo-api` |
| `entity_type` | Có cho entity mô phỏng | Loại đối tượng logic, không phải loại host thật. Chỉ nhận `cloud_instance` hoặc `dc_node` trên simulation targets. | `cloud_instance`, `dc_node` |
| `workload_mode` | Có trên simulation targets | Cách exporter tạo chuỗi workload; chỉ nhận `replay` hoặc `baseline`. Không dùng thay cho `entity_type`. | `replay`, `baseline` |

### Nhãn bổ sung

- `job`: Prometheus tự gán theo scrape job; dùng phân biệt nguồn (`node-exporter-cloud`, `cadvisor`, `blackbox-http`).
- `provider`: tùy chọn để mô tả công nghệ/nơi cung cấp thật. Với VM mô phỏng dùng giá trị trung thực như `vmware-lab` hoặc `local-virtualization`; không giữ `aws` nếu không chạy trên AWS thật.
- `simulation`: đặt `true` trên metric/alert mô phỏng để tách route/nhận diện với live alerts; simulation alerts vẫn được gửi tới Telegram theo cấu hình lab.
- `scenario`: nhãn runtime trên metrics mô phỏng; phản ánh scenario đang chạy (`healthy`, lỗi instance/node hoặc lỗi zone/rack), không đặt vào static scrape labels.
- `fault_domain`: phạm vi lỗi mô phỏng (`none`, `instance`, `node`, `zone`, `rack`); chỉ có trên metrics entity mô phỏng.
- `dc_id`: không dùng song song với `site` để biểu diễn cùng một địa điểm. Trong lab, dùng `site` làm nhãn site chung và `rack` cho rack giả lập; chỉ bổ sung `dc_id` nếu có yêu cầu nghiệp vụ rõ ràng.
- `severity`: nhãn của alert, nhận `critical`, `warning` hoặc `info`.
- `alert_class`, `alert_group`: nhãn phân loại alert, định nghĩa ở Mục 5.

Nếu một chiều nhãn không có ý nghĩa đối với target thì **bỏ nhãn đó**. Không gán giá trị giả chỉ để mọi series có cùng tập label; riêng nhãn dùng trong `equal` phải hiện diện nhất quán ở source và target alert tương ứng.

---

## 3. Giá trị chuẩn cho ba VM lab

| Vai trò | `environment` | `site` | `region` | `cluster` | `rack` | `node_id` | `provider` |
|---|---|---|---|---|---|---|---|
| VM Ubuntu chạy monitoring stack | `local` | `lab-site-01` | `lab-region-01` nếu nhóm xác nhận | `infrawatch-lab` | Bỏ nếu không có rack | `monitoring-vm-01` | `local-virtualization` nếu hữu ích |
| Cloud profile container | `cloud` | `lab-site-01` | `lab-region-01` (logic) | `infrawatch-lab` | Bỏ | `cloud-instance-01|02` | `vmware-lab` |
| DC profile container | `dc` | `lab-site-01` | Bỏ | `infrawatch-lab` | `lab-rack-01|02` (logic) | `dc-node-01|02` | `vmware-lab` |

Các giá trị trên là tên minh họa, không phải IP hay cấu hình cuối. Ghi địa chỉ target thật trong file cấu hình lab được kiểm soát; chỉ đưa IP vào evidence nếu được phép.

---

## 4. Scrape targets và probe targets

Prometheus có hai lớp địa chỉ cần phân biệt:

1. **Scrape target**: endpoint cung cấp metrics cho Prometheus.
2. **Probe target**: endpoint/dịch vụ mà Blackbox Exporter kiểm tra. Prometheus scrape Blackbox Exporter tại `/probe`, còn URL/port ứng dụng được truyền làm tham số `target`.

| Job | Loại | Endpoint cấu hình | Nhãn cần gắn/giữ |
|---|---|---|---|
| `prometheus` | Scrape metrics | `localhost:9090` trong container Prometheus | `environment=local`, `site`, `cluster`, `node_id=monitoring-vm-01`; `instance` vẫn là endpoint Prometheus tự scrape |
| `node-exporter-local` | Scrape metrics | `node-exporter:9100` trong Compose | Nhãn chuẩn của monitoring VM; `instance` là `node-exporter:9100` |
| `node-exporter-cloud` | Scrape metrics | `<CLOUD_VM_ADDRESS>:9100` | `environment=cloud`, `site`, `cluster`, `node_id=cloud-vm-01`; `instance` là địa chỉ scrape |
| `node-exporter-dc` | Scrape metrics | `<DC_VM_ADDRESS>:9100` | `environment=dc`, `site`, `cluster`, `node_id=dc-vm-01`, `rack` nếu dùng |
| `cadvisor` | Scrape metrics | `cadvisor:8080` | Cùng `environment/site/cluster/node_id` của monitoring VM; metrics chỉ đại diện container trên node cài cAdvisor |
| `alertmanager` | Scrape metrics đề xuất bổ sung | `alertmanager:9093` | Nhãn của monitoring VM; cần scrape job riêng nếu muốn theo dõi metric nội bộ/health của Alertmanager |
| `blackbox-exporter` | Scrape metrics đề xuất bổ sung | `blackbox-exporter:9115` | Nhãn của monitoring VM; giúp tự giám sát exporter, khác với các probe jobs |
| `blackbox-http` | Scrape probe result | Blackbox Exporter `:9115/probe` | Mỗi series giữ `environment`, `site`, `cluster`, `node_id` của **node sở hữu service** và `service_name`; `instance` là URL đang probe |
| `blackbox-tcp` | Scrape probe result | Blackbox Exporter `:9115/probe` | Nhãn như HTTP probe; `instance` là `host:port` được probe |

### Probe target mẫu

| Service được kiểm tra | Probe target ví dụ | `service_name` |
|---|---|---|
| Backend Compose | `http://backend:8000/health` hoặc endpoint đã xác nhận | `infrawatch-backend` |
| Frontend Compose | `http://frontend:80/` | `infrawatch-frontend` |
| Grafana Compose | `http://grafana:3000/api/health` | `infrawatch-grafana` |
| Prometheus Compose | `http://prometheus:9090/-/healthy` | `infrawatch-prometheus` |
| Dịch vụ demo trên VM Cloud | `http://<CLOUD_VM_ADDRESS>:<PORT>/<HEALTH_PATH>` | Tên cố định như `cloud-demo-api` |
| Dịch vụ demo trên VM DC | `http://<DC_VM_ADDRESS>:<PORT>/<HEALTH_PATH>` | Tên cố định như `dc-demo-api` |

Chỉ thêm probe target sau khi xác nhận DNS/IP, port lắng nghe, health path và firewall. Từ container Blackbox trong cùng network Compose, dùng cổng **container** (ví dụ frontend `:80`, Grafana `:3000`), không dùng host-published port. Với probe tới VM, dùng địa chỉ có thể route từ monitoring VM.

Mỗi probe target cần có mapping tường minh tới `service_name` và node sở hữu. Không suy ra mapping quan trọng bằng regex tên host nếu việc đó có thể làm inhibition sai. Tên `service_name` của container trong cAdvisor cần được chuẩn hóa để trùng chính xác tên của probe/service alert liên quan.

### Quy tắc gắn nhãn ở scrape config

- Gắn metadata tĩnh của host/site bằng `relabel_configs` ở scrape target; không sửa metric name để mã hóa environment/site.
- Target labels sẽ được gắn vào các series scrape từ target đó. Alert expression có aggregation phải giữ các chiều cần thiết bằng `by (...)`; tránh hardcode `environment` hoặc `node_id` trong rule multi-environment.
- Giữ `instance` do Prometheus tạo từ địa chỉ scrape. Riêng Blackbox, đặt `instance` thành probe target để UI/API cho biết endpoint đang được kiểm tra.
- Với Blackbox, gắn nhãn chủ sở hữu (`node_id`, `site`, `environment`) theo **target được probe**, không phải theo Blackbox Exporter; địa chỉ exporter nằm ở `__address__` sau relabel.
- Nếu cùng host có Node Exporter, cAdvisor và nhiều probe, dùng cùng `environment`, `site`, `cluster`, `node_id` trên các alert tương ứng để có thể đối chiếu.
- Với simulation targets, `entity_type` phải đi cùng `environment` (`cloud_instance` với `cloud`; `dc_node` với `dc`). `workload_mode` thể hiện replay/baseline và không được diễn giải là khác biệt domain.
- cAdvisor container metrics kế thừa Compose labels; Prometheus chuẩn hóa `container_label_region/zone/dc/rack` thành topology labels để CPU/RAM/network/uptime có thể lọc theo Cloud/DC profile.
- `infrawatch_simulation_entity_available` mô tả trạng thái entity giả lập; Prometheus `up` và Blackbox `probe_success` tiếp tục mô tả exporter/endpoint. Không gộp hai khái niệm.

---

## 5. Phân loại Alert

Mỗi alert cần có `severity` và `alert_class`. `alert_group` dùng cho nhóm tài nguyên cần inhibition Warning/Critical cùng loại.

| `alert_class` | Ý nghĩa | Alert hiện có | `severity` dự kiến | `alert_group` |
|---|---|---|---|---|
| `availability` | Node/container/service không phản hồi hoặc không còn heartbeat | `NodeDown`, `ContainerDown`, `ServiceEndpointDown` | `critical` | Không bắt buộc |
| `resource` | Host/container sử dụng tài nguyên vượt ngưỡng | `HostHighCpuUsageWarning/Critical`, `HostHighMemoryUsageWarning/Critical`, `HostDiskSpaceFillingWarning/Critical`, `HostHighNetworkUsage`, `ContainerHighCpuUsage`, `ContainerHighMemoryUsage` | `warning` hoặc `critical` theo rule | `cpu`, `memory`, `disk`, `network` |
| `performance` | Probe/service còn phản hồi nhưng latency vượt ngưỡng | `BlackboxHighLatency` | `warning` | `latency` |
| `monitoring_health` | Thành phần giám sát/exporter không scrape được hoặc metrics thiết yếu stale | `ScrapeTargetDown`, `HostMetricsStale` | `critical` (target down), `warning` (metrics stale) | `metric_group` cho freshness |

Không thêm `alert_group` giống nhau cho các alert không cùng loại tài nguyên chỉ để khớp label. `alert_group` dùng cho INH-02; `alert_class` phục vụ lọc/tổng hợp dashboard và routing theo loại sự cố.

### Khung labels alert

```yaml
labels:
  severity: critical
  alert_class: availability
```

`environment`, `site`, `cluster`, `node_id`, `instance` và `service_name` nên được giữ từ series đầu vào khi có ý nghĩa. Với alert tài nguyên, thêm `alert_group` (ví dụ `cpu`). Tránh hardcode `environment: local`/`node_id` trong alert rule có mục tiêu chạy cho cả ba môi trường.

`ScrapeTargetDown` theo dõi các scrape jobs ngoài Node Exporter; `NodeDown` tiếp tục theo dõi Node Exporter. Với Blackbox, scrape `up` biểu thị Prometheus scrape được exporter/probe job, còn `probe_success` biểu thị endpoint đích phản hồi.

`HostMetricsStale` chỉ áp dụng cho Node Exporter đang scrape được và kiểm tra CPU, RAM cùng các metrics filesystem được target xuất ra. `infrawatch:host_metric_freshness` có giá trị `1` khi dữ liệu hiện diện trong 30 giây, `0` khi stale; label `metric_group` phân biệt `cpu`, `memory`, `filesystem`.

---

## 6. Alertmanager: grouping và inhibition theo nhãn

### Grouping

Đề xuất grouping mặc định:

```yaml
group_by: ['alertname', 'environment', 'site', 'node_id', 'service_name']
```

- Không group chỉ bằng `instance`: exporter, cAdvisor và Blackbox có thể dùng scrape/probe endpoint khác nhau dù cùng thuộc một node.
- Label không có trên alert sẽ không tạo giá trị thay thế. Chạy thử với alert thiếu `node_id`/`service_name` để đảm bảo grouping không gộp ngoài ý muốn.
- Có thể bỏ `site` khỏi `group_by` nếu mọi node đã có `node_id` toàn cục duy nhất và nhóm muốn gom rộng hơn; không đưa `region`, `rack` vào grouping mặc định nếu làm phân mảnh thông báo.

### Inhibition keys đề xuất

| Quy tắc | Source → Target | `equal` đề xuất | Lý do |
|---|---|---|---|
| Node down | `NodeDown` → cảnh báo host/container/service thuộc node đó | `environment`, `node_id` | Các exporter/probe trên cùng node có thể có `instance` khác nhau. |
| Critical resource | Critical → Warning của cùng nhóm tài nguyên | `environment`, `node_id`, `alert_group` | Ghép theo host và loại tài nguyên, không ghép CPU với RAM/disk. |
| Container down | `ContainerDown` → alert probe của cùng service | `environment`, `cluster`, `service_name` | Service name được chuẩn hóa; cluster giúp tránh ghép nhầm khi trùng tên service giữa các estate. |

Đảm bảo source và target của mỗi inhibition đều có đủ các label trong `equal`. Thiếu label có thể làm rule không match hoặc, nếu cả hai phía cùng thiếu, có thể gây ức chế rộng ngoài dự kiến. Viết test với hai node và hai service khác nhau để chứng minh không chặn nhầm.

---

## 7. Chuẩn hóa so với cấu hình hiện tại

| Hiện tại | Quy ước chuẩn | Hành động khi triển khai |
|---|---|---|
| `environment` | Giữ nguyên | Gán `local`, `cloud`, `dc` trên mọi scrape/probe target liên quan. |
| `node_id` | Giữ nguyên làm label key chính cho khái niệm node | Dùng ID duy nhất; không thêm alias `node`. |
| `instance` | Giữ nguyên semantics của Prometheus | Không dùng thay `node_id`; với Blackbox thể hiện URL/host:port đang probe. |
| `service_name` | Giữ nguyên làm label key chính cho khái niệm service | Đặt tên ổn định, mapping giống nhau giữa probe và container alert. |
| `region` | Giữ nguyên nhưng chỉ khi giá trị có nghĩa | Không gán AWS region cho VM mô phỏng. |
| `rack_id` | Chuẩn hóa thành `rack` | Cập nhật PromQL/dashboard/docs cùng lúc; chỉ gán cho node có rack. |
| `dc_id` | Dùng `site` làm định danh site trong prototype | Không giữ cả hai nếu trùng ý nghĩa; giá trị site phải là giả lập/an toàn. |
| Chưa có `site`, `cluster`, `alert_class` | Bổ sung theo convention | Chọn giá trị lab đã duyệt; cập nhật relabel, rule labels, dashboards, tests. |
| `provider=aws` ở Cloud placeholder | Dùng provider trung thực với lab | Đổi thành `vmware-lab`/nền tảng thực tế, hoặc bỏ nếu không cần. |

Không đổi tên label trong một bước thiếu kiểm soát: PromQL dashboards, rule aggregations, Alertmanager `equal`, annotations và API đều có thể phụ thuộc label cũ. Tạo một pull request đồng bộ cấu hình + tests + tài liệu, sau đó xác nhận không còn truy vấn dùng `rack_id`/`dc_id` cũ.

---

### Đối chiếu metadata SRS với model/schema và Prometheus

Bảng dưới đây đối chiếu các thuộc tính Cloud/DC nêu trong SRS với model/schema và target labels hiện có. Khả năng chứa giá trị trong JSON `metadata` không tự chứng minh dữ liệu đã được ghi, đọc hoặc gắn vào metrics; cần kiểm thử API/persistence và runtime khi có VM thật.

| Thuộc tính SRS | Model/schema hiện tại | Prometheus label hiện tại | Đánh giá và việc còn lại |
|---|---|---|---|
| Cloud `provider` | Có field `provider` | Có trên Cloud placeholder (`vmware-lab`) | Có tên field; xác minh giá trị từ môi trường được duyệt trước khi bật target thật. |
| Cloud `region` | Có field `region` | Chưa có trên Cloud placeholder | Bổ sung label chỉ khi region thật/được duyệt; hiện chưa có runtime mapping. |
| Cloud `availability_zone` | Chưa có field riêng; JSON `metadata` có thể lưu | Chưa có | Gap mapping; thống nhất khóa metadata/API và quyết định có cần label trước khi triển khai Cloud target. |
| Cloud `instance_id` | Chưa có field riêng; `node_id` và `ip_address` không tương đương | Chưa có | Gap mapping; giữ riêng định danh provider trong metadata/API, không dùng `instance` hay `node_id` thay thế. |
| DC `dc_id`, `dc_name` | Có một field `dc`, không biểu diễn rõ đồng thời ID và tên; JSON `metadata` có thể lưu cả hai | Chưa có `dc_id`/`dc_name`; convention hiện dùng `site` cho site | Gap mapping; xác định ý nghĩa của `dc` và canonical labels trước khi ánh xạ, không gộp ID/tên vào `site` nếu khác nghĩa. |
| DC `rack_id` | Có field `rack` | Canonical label hiện tại là `rack`; DC placeholder dùng `rack-sim-01` | Có candidate mapping `rack_id` → `rack` khi được xác nhận cùng nghĩa; chưa có giá trị/runtime mapping thật. |
| DC `row` | Chưa có field riêng; JSON `metadata` có thể lưu | Chưa có | Gap mapping; thống nhất khóa metadata/API và chỉ thêm label nếu cần lọc/alert theo hàng. |
| Cloud/DC `node_id` | Có field `node_id` | Có trên placeholders | Tên field khớp; vẫn cần kiểm tra node IDs duy nhất và nhất quán ở API, scrape target và alert. |

**Trạng thái:** Đây là crosswalk đề xuất, không phải quyết định schema/label đã phê duyệt. Trước khi thêm cột, label, migration hoặc PromQL phụ thuộc metadata, cần chốt mapping với owner SRS/API và cập nhật model, CRUD/API tests, target labels, dashboards, rules và runbook đồng bộ. Hiện Cloud/DC scrape targets vẫn rỗng nên chưa thể tuyên bố metadata runtime đã hoàn tất.

## 8. Các bước áp dụng và tiêu chí xác nhận

1. Xác nhận `site`, `region`, `cluster`, `rack` và `node_id` thực tế; không đưa IP/credential nhạy cảm vào tài liệu.
2. Điền địa chỉ scrape của hai VM; kiểm tra kết nối tới `:9100` từ monitoring VM trước khi bật job.
3. Gắn target labels cho Prometheus, Node Exporter, cAdvisor, Alertmanager và Blackbox Exporter; bổ sung scrape jobs tự giám sát cho Alertmanager/Blackbox Exporter nếu được duyệt.
4. Khai báo Blackbox probe targets và mapping `service_name`/node sở hữu tường minh.
5. Cập nhật rule expressions/aggregations để giữ labels; thêm `alert_class`, chuẩn hóa `alert_group` và cập nhật inhibition/grouping.
6. Chạy validator cấu hình Prometheus/Alertmanager và test rules; kiểm tra labels qua `/api/v1/targets`, `/api/v1/query` và `/api/v1/alerts`.
7. Test ba node có chung site/cluster nhưng khác `node_id`, và các service có tên khác nhau; xác nhận inhibition chỉ ảnh hưởng đúng target.

### Definition of Done

- [ ] Tất cả scrape targets dự kiến có `job`, `instance`, `environment`, `site`, `cluster`; node-owned targets có `node_id`.
- [ ] `region` và `rack` chỉ xuất hiện khi có giá trị đúng; không dùng label rỗng/giả.
- [ ] Service probe/container alert có `service_name` thống nhất; Blackbox `instance` chỉ rõ endpoint.
- [ ] Alert có `severity` và `alert_class`; resource alert có `alert_group` chuẩn.
- [ ] PromQL không làm mất labels cần cho dashboard/inhibition sau aggregation.
- [ ] INH-01/02/03 được thử bằng ít nhất hai node/service và không ức chế chéo.
- [ ] Không còn `provider=aws` hoặc `dc_id`/`rack_id` giả gây hiểu nhầm môi trường.
- [ ] Tài liệu, dashboard, tests và cấu hình dùng cùng label names/values.
