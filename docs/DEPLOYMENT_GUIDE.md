
# Hướng dẫn triển khai — InfraWatch (N4.7)

## 1. Yêu cầu môi trường

- CPU: tối thiểu 2 vCPU, khuyến nghị 4 vCPU trở lên.
- RAM: tối thiểu 4 GB, khuyến nghị 8 GB.
- Ổ đĩa: tối thiểu 20 GB dung lượng trống.
- Hệ điều hành: Linux hoặc Linux VM.
- Docker Engine và Docker Compose.
- Git, Bash, curl, jq, tar, gzip, sha256sum.
- Quyền truy cập Docker và quyền quản trị khi cần.

## 2. Kiến trúc triển khai W08

Hệ thống gồm 13 container:

- 9 dịch vụ chính: Frontend, Backend, PostgreSQL,
  Prometheus, Alertmanager, Grafana, Node Exporter,
  Blackbox Exporter và cAdvisor.
- 4 node Cloud/DC Simulation.

Hai file Compose được sử dụng kết hợp:

- docker-compose.yml
- docker-compose.simulation.yml

Docker Compose project: infrawatch.

Docker Network: infrawatch_monitoring-network.

Frontend kết nối Backend qua Nginx Reverse Proxy
với API base URL /api/v1.

## 3. Port Mapping

| Service | Host port | Container port |
|---|---:|---:|
| Frontend | 3000 | 80 |
| Backend | 8000 | 8000 |
| Grafana | 3001 | 3000 |
| Prometheus | 9090 | 9090 |
| Alertmanager | 9093 | 9093 |
| Node Exporter | 9100 | 9100 |
| Blackbox Exporter | 9115 | 9115 |
| cAdvisor | 8080 | 8080 |
| PostgreSQL | 5432 (localhost) | 5432 |
| Simulation | Không publish | 8001 |

Chỉ cấp quyền truy cập các cổng cần thiết cho
thành viên được phép sử dụng môi trường lab.

## 4. Triển khai lần đầu

### 4.1. Lấy mã nguồn

```bash
git clone https://github.com/khuongle247/InfraWatch.git
cd InfraWatch
```

### 4.2. Chuẩn bị cấu hình

Chỉ tạo .env nếu file chưa tồn tại:

```bash
(umask 077; test -f .env || cp .env.example .env)
chmod 600 .env
nano .env
```

Cấu hình PostgreSQL, DATABASE_URL, Grafana và
Telegram theo thông tin triển khai được cấp.

Không commit .env hoặc thông tin bí mật lên Git.

### 4.3. Kiểm tra Docker Compose

```bash
sudo docker compose -p infrawatch \
  -f docker-compose.yml \
  -f docker-compose.simulation.yml \
  config --quiet
```

### 4.4. Khởi chạy toàn bộ hệ thống

```bash
sudo docker compose -p infrawatch \
  -f docker-compose.yml \
  -f docker-compose.simulation.yml \
  up -d --build
```

Thực hiện khởi tạo database theo hướng dẫn Backend
nếu môi trường chưa có schema hoặc dữ liệu cần thiết.

### 4.5. Kiểm tra container

```bash
sudo docker compose -p infrawatch \
  -f docker-compose.yml \
  -f docker-compose.simulation.yml \
  ps -a
```

## 5. Kiểm tra sức khỏe hệ thống

```bash
sudo bash scripts/health-check.sh
```

Script kiểm tra:

- 13 container và trạng thái healthcheck.
- 8 HTTP endpoints.
- PostgreSQL SELECT 1.
- Frontend Reverse Proxy.
- 8 Prometheus scrape jobs.
- 4 Simulation targets.
- Alert rules và Blackbox probes.

Baseline W08:

- 13/13 container Running.
- 7/7 container có healthcheck đạt Healthy.
- 21/21 Prometheus targets UP.
- 36 alert rules được nạp và đánh giá bình thường.
- 12/12 Blackbox probes thành công.
- 38/38 health checks PASS.

Exit code:

- 0: Các kiểm tra đều đạt.
- 1: Có kiểm tra không đạt hoặc thiếu điều kiện chạy.

Script sử dụng tên container và project mặc định
của InfraWatch. Nếu thay đổi host port, cung cấp
biến môi trường tương ứng khi chạy script.

## 6. Triển khai lại từng dịch vụ

Trước khi cập nhật:

1. Kiểm tra Git working tree.
2. Sao lưu mã nguồn, cấu hình và PostgreSQL.
3. Rà soát thay đổi database migration.
4. Giữ lại image cũ nếu cần rollback.
5. Thông báo cho nhóm trước khi gián đoạn dịch vụ.

Build lại Backend:

```bash
sudo docker compose -p infrawatch \
  -f docker-compose.yml \
  -f docker-compose.simulation.yml \
  build backend
```

Triển khai lại riêng Backend:

```bash
sudo docker compose -p infrawatch \
  -f docker-compose.yml \
  -f docker-compose.simulation.yml \
  up -d --no-deps --no-build --force-recreate backend
```

Build lại Frontend:

```bash
sudo docker compose -p infrawatch \
  -f docker-compose.yml \
  -f docker-compose.simulation.yml \
  build frontend
```

Triển khai lại riêng Frontend:

```bash
sudo docker compose -p infrawatch \
  -f docker-compose.yml \
  -f docker-compose.simulation.yml \
  up -d --no-deps --no-build --force-recreate frontend
```

Sau khi Backend được tạo lại, kiểm tra kết nối
Nginx Reverse Proxy. Nếu cần, reload Nginx hoặc
triển khai lại Frontend sau khi phối hợp với QA.

Kiểm tra lại:

```bash
sudo bash scripts/health-check.sh
```

Không sử dụng docker compose down -v trong quá
trình cập nhật thông thường.

## 7. Sao lưu hệ thống

### 7.1. Tạo bản sao lưu

```bash
sudo bash scripts/backup.sh
```

Thư mục mặc định:

/var/backups/infrawatch/

Script tạo một thư mục backup gồm:

- source.tar.gz
- postgres.dump
- runtime.env
- metadata.txt
- source-files.txt
- SHA256SUMS

Phạm vi sao lưu:

- Mã nguồn đã commit trong Git.
- Docker Compose và cấu hình Monitoring.
- Dataset Cloud/DC Simulation được Git quản lý.
- Script và tài liệu triển khai.
- Runtime .env.
- PostgreSQL logical dump.

Bản sao lưu không bao gồm toàn bộ Docker volumes,
Docker images, lịch sử metrics Prometheus hoặc
dữ liệu runtime Grafana và Alertmanager.

### 7.2. Xác minh tính toàn vẹn

Xác định thư mục backup thực tế trên VM:

```bash
sudo ls -1 /var/backups/infrawatch/
```

Khai báo đường dẫn đầy đủ của thư mục backup cần kiểm tra:

```bash
read -r -p "Nhap duong dan thu muc backup: " BACKUP_DIR
```

Kiểm tra SHA256:

```bash
sudo bash -c 'cd "$1" && sha256sum -c SHA256SUMS' bash "$BACKUP_DIR"
```

Tất cả file được liệt kê trong SHA256SUMS phải
có kết quả OK.

Quyền truy cập:

- Thư mục backup: 700.
- Các file backup: 600.

Không chia sẻ runtime.env hoặc postgres.dump
qua các kênh không được phép.
## 8. Kiểm thử khôi phục

Sử dụng thư mục backup được tạo bởi script mới.

Tại thư mục gốc của repository trên VM, khai báo
đường dẫn đầy đủ của thư mục backup cần khôi phục:

```bash
read -r -p "Nhap duong dan thu muc backup: " BACKUP_DIR
```

Thực hiện kiểm thử khôi phục:

```bash
sudo bash scripts/restore.sh "$BACKUP_DIR"
```

Script thực hiện:

1. Kiểm tra SHA256.
2. Khôi phục mã nguồn vào thư mục riêng.
3. Khôi phục cấu hình runtime.
4. Tạo PostgreSQL container cách ly.
5. Khôi phục PostgreSQL dump.
6. Kiểm tra tables, environments, nodes,
   Alembic version.
7. Xóa container thử nghiệm và anonymous volume
   của container đó.

Script không ghi đè repository hoặc PostgreSQL
đang hoạt động.

Kết quả kiểm thử xác nhận khả năng phục hồi
PostgreSQL logic, không phải khôi phục toàn bộ VM.

Các bản backup dạng tar.gz theo định dạng cũ
không được hỗ trợ trực tiếp bởi script mới.

Chỉ sử dụng bản backup tin cậy do nhóm tạo.
## 9. Kiểm tra phục hồi sau restart

Kiểm tra Docker và Tailscale trên VM dùng chung:

```bash
systemctl is-enabled docker tailscaled
systemctl is-active docker tailscaled
uptime -s
```

Kiểm tra container:

```bash
sudo docker ps -a
```

Kiểm tra toàn bộ dịch vụ:

```bash
sudo bash scripts/health-check.sh
```

Các container sử dụng restart policy unless-stopped.

Chỉ thực hiện reboot có kế hoạch sau khi thông báo
và thống nhất với các thành viên đang kiểm thử.

## 10. Bảo trì và lưu ý an toàn

- Không hardcode Token hoặc mật khẩu vào mã nguồn.
- Không chạy docker system prune tùy tiện.
- Không xóa volume khi chưa có phương án phục hồi.
- Không khôi phục database trực tiếp lên môi trường
  dùng chung khi chưa có kế hoạch và phê duyệt.
- Lưu thêm bản backup tại nơi an toàn ngoài VM.
- Kiểm tra sức khỏe hệ thống sau mỗi lần triển khai.

Webhook Alertmanager–Backend cần cấu hình
xác thực và kiểm thử E2E riêng trước khi nghiệm thu.
