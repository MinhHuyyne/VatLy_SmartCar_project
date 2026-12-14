# Sơ đồ nối dây (việc 1)

> Bản nháp theo đề cương — Kiên cập nhật lại sau khi lắp thực tế và thêm ảnh/sơ đồ (Fritzing/draw.io) vào `docs/images/`.
> Số chân dưới đây là **GPIO BCM**, trùng với `car/smartcar/config.py`.

## Nguồn

```
3×18650 nối tiếp (~11.1V, đầy 12.6V) — không dùng mạch BMS
   └── Công tắc
        ├── L298N  +12V  (nguồn motor, lấy thẳng điện áp pin)
        └── LM2596 → 5.1V → cáp micro USB → Pi Zero 2 W (cổng PWR IN)
                              └── chân 5V của Pi (pin 2/4) → Servo SG90 + HC-SR04 VCC
Tất cả GND nối chung (pin, L298N, LM2596, Pi).
```

Sơ đồ đầy đủ: `so-do-mach-dien.png` ở thư mục gốc repo (khớp mô hình 3D `Xe.blend`).

⚠️ **Chỉnh LM2596 về 5.0–5.1V bằng đồng hồ TRƯỚC khi cắm Pi.**
⚠️ Motor vàng TT chịu 3–6V. L298N sụt ~2V nên motor nhận ~9–10V ở duty 100%. Vì vậy 100% trên website ứng với `MAX_DUTY=0.6` (≈ 5–6V), 10% ứng với `MIN_DUTY=0.3`. Chỉnh trong `car/.env`.
⚠️ Motor không bao giờ lấy nguồn từ Pi. Servo + HC-SR04 dùng chung đường 5V với Pi (đều từ LM2596): dùng cáp micro USB ngắn, lõi to. Nếu Pi tự khởi động lại khi servo quay, gắn thêm tụ 470–1000 µF giữa 5V và GND của servo.
⚠️ Không có BMS: sạc pin bằng bộ sạc cân bằng riêng, ngừng chạy khi pin xuống khoảng 9.6V (3.2V/cell).

## L298N ↔ Pi

| L298N | Pi (BCM) | Pin vật lý | Ghi chú |
|---|---|---|---|
| ENA + ENB | GPIO12 | 32 | Nối chung 1 chân, code giữ luôn bật (còn jumper vẫn chạy) |
| IN1 | GPIO5 | 29 | Bánh trái |
| IN2 | GPIO6 | 31 | Bánh trái |
| IN3 | GPIO19 | 35 | Bánh phải |
| IN4 | GPIO26 | 37 | Bánh phải |
| GND | GND | 34 | |
| OUT1/OUT2 | — | — | 2 motor bên trái (nối song song) |
| OUT3/OUT4 | — | — | 2 motor bên phải (nối song song) |

Nếu xe chạy ngược chiều: đảo dây OUT của bên đó (hoặc đổi IN1↔IN2 trong config).

## HC-SR04

| HC-SR04 | Nối tới |
|---|---|
| VCC | 5V của Pi (pin 2 hoặc 4) |
| TRIG | GPIO23 (pin 16) |
| ECHO | **Mạch chia áp** → GPIO24 (pin 18) |
| GND | GND |

Chân ECHO ra 5V, GPIO Pi chỉ chịu 3.3V:

```
ECHO ──[ 1kΩ ]──┬── GPIO24
                │
              [ 2kΩ ]
                │
               GND        → 5V × 2/(1+2) ≈ 3.3V
```

## Camera OV5647

- Pi Zero 2 W dùng khe CSI **22 pin** nhỏ → cần cáp chuyển **15 pin → 22 pin** (có trong danh sách linh kiện).
- Tắt nguồn Pi trước khi cắm cáp. Mặt tiếp điểm kim loại của cáp úp **xuống phía mạch** ở cả hai đầu.
- Gắn camera ở đầu xe, phía trên HC-SR04 để servo không che. Nếu hình bị ngược, đặt `CAMERA_HFLIP=1` / `CAMERA_VFLIP=1` trong `car/.env`.

## Servo SG90

| SG90 | Nối tới |
|---|---|
| Nâu | GND |
| Đỏ | 5V của Pi (pin 2 hoặc 4) |
| Cam | GPIO18 (pin 12) |

Góc dương = quay cảm biến sang trái. Nếu ngược, đổi dấu `side_angle` trong config.
