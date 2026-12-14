# Đưa repo lên Pi Zero 2W (xe đang phát WiFi `XE-PI`)

Thay `car_web.py` bằng kiến trúc của repo: **Mosquitto + `smartcar` + backend/website**, tất cả chạy trên Pi.
Giữ nguyên WiFi `XE-PI` (192.168.4.1) và Pi Manager (cổng 80).

| Dịch vụ | Cổng | Vai trò |
|---|---|---|
| `mosquitto` | 1883 (chỉ trong Pi) | broker MQTT |
| `smartcar` | 8001 (camera) | điều khiển GPIO, camera |
| `smartcar-web` | **8000** | website + WebSocket |
| `pi-manager` | 80 | giữ nguyên |
| `car-web` | — | **bị tắt** (tranh GPIO và cổng 8000) |

## 0. Điều kiện
- SSH được vào Pi: `ssh iot@192.168.4.1` (hoặc qua cáp USB: `ssh iot@iot.local`). Chưa được thì xử lý mục 8.1 của handoff trước.
- Laptop có Node.js 20+ và đã **commit** code mới nhất.

## 1. Gửi code (laptop ở WiFi `XE-PI`)
```powershell
powershell -ExecutionPolicy Bypass -File car\deploy\pi-zero\deploy.ps1
```
Code được giải nén vào `~/VatLy_SmartCar` trên Pi.

## 2. Cài một lần (Pi cần Internet)
Pi Manager → **➡ Chuyển sang Ktoxz**, laptop cũng chuyển sang `Ktoxz`, SSH vào IP mới của Pi rồi chạy:
```bash
bash ~/VatLy_SmartCar/car/deploy/pi-zero/install.sh
```
Servo mặc định GPIO4 (chân vật lý 7). Nếu servo chạy ở chân khác: `SERVO_PIN=18 bash .../install.sh --offline`.
Xong thì khởi động lại Pi → tự về `XE-PI`.

## 3. Dùng
Điện thoại vào `XE-PI` → **http://192.168.4.1:8000**.

## Đổi mạng ngay trên web
Nút cạnh chữ **Smart Car**: 📡 `XE-PI` (xanh dương, Pi tự phát) hoặc 📶 tên hotspot (xanh lá). Bấm → chọn mạng → làm theo
hướng dẫn hiện ra (điện thoại vào mạng mới, mở IP mới). Nút gọi Pi Manager (cổng 80) qua backend, nên cần `pi-manager` đang chạy.
Bản Pi Manager trong repo (`car/deploy/pi-zero/pi_manager.py`) có thêm tên WiFi thật (SSID) — `deploy.ps1` tự chép sang
`/opt/pi-manager/` khi có thay đổi.

## Tự lái: hiệu chỉnh góc quay
Xe quay theo thời gian: góc `a` → quay `a/90 × TURN_90_S` giây. Đặt xe xuống sàn, bật **Tự động**, đưa tay chặn trước
rồi xem xe quay đúng góc servo chỉ chưa. Quay thiếu → tăng `TURN_90_S`, thừa → giảm (trong `~/VatLy_SmartCar/car/.env`),
rồi `sudo systemctl restart smartcar`. Mỗi lần rẽ xong có dòng `[RẼ]` trong `journalctl -u smartcar -f`.

## Cập nhật code về sau
Chỉ cần lại bước 1 (không cần Internet). Đổi `.env` → sửa `~/VatLy_SmartCar/car/.env` rồi `sudo systemctl restart smartcar`.

## Gỡ lỗi
```bash
systemctl status mosquitto smartcar smartcar-web
journalctl -u smartcar -n 40 --no-pager
```
- Bánh tự quay khi `smartcar` lỗi: service đã có `ExecStopPost` kéo GPIO 5/6/12/13/19/26 xuống thấp. Chắc chắn nhất vẫn là điện trở 10kΩ từ IN1–IN4 xuống GND.
- Quay về code cũ: `sudo systemctl disable --now smartcar smartcar-web && sudo systemctl enable --now car-web`.
