"""Cấu hình xe, đọc từ biến môi trường (xem car/.env.example)."""
import os
from dataclasses import dataclass, field


def _env(name, default, cast=str):
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    if cast is bool:
        return raw.lower() in ("1", "true", "yes", "on")
    return cast(raw)


@dataclass
class Pins:
    """Số chân GPIO theo chuẩn BCM. Xem docs/wiring.md."""
    # Theo dây thực tế trên xe: ENA + ENB nối chung vào GPIO12.
    # ena == enb  -> chế độ "enable chung": bật GPIO12, chỉnh tốc độ bằng PWM trên IN1..IN4.
    # Đổi chân trong car/.env (PIN_IN1..PIN_IN4...). Bánh một bên chạy ngược -> đảo 2 chân IN của bên đó.
    ena: int = field(default_factory=lambda: _env("PIN_ENA", 12, int))  # L298N ENA
    in1: int = field(default_factory=lambda: _env("PIN_IN1", 5, int))   # bánh trái
    in2: int = field(default_factory=lambda: _env("PIN_IN2", 6, int))
    enb: int = field(default_factory=lambda: _env("PIN_ENB", 12, int))  # L298N ENB (chung GPIO12 với ENA)
    in3: int = field(default_factory=lambda: _env("PIN_IN3", 19, int))  # bánh phải
    in4: int = field(default_factory=lambda: _env("PIN_IN4", 26, int))
    trig: int = 23  # HC-SR04 TRIG
    echo: int = 24  # HC-SR04 ECHO (QUA MẠCH CHIA ÁP 5V -> 3.3V!)
    # SG90 tín hiệu — đổi bằng SERVO_PIN trong car/.env (xe hiện tại đấu GPIO16)
    servo: int = field(default_factory=lambda: _env("SERVO_PIN", 18, int))


@dataclass
class Config:
    car_id: str = field(default_factory=lambda: _env("SMARTCAR_ID", "car01"))
    sim: bool = field(default_factory=lambda: _env("SMARTCAR_SIM", False, bool))

    mqtt_host: str = field(default_factory=lambda: _env("MQTT_HOST", "localhost"))  # 1 hoặc nhiều máy, cách nhau ","
    mqtt_port: int = field(default_factory=lambda: _env("MQTT_PORT", 1883, int))
    mqtt_user: str = field(default_factory=lambda: _env("MQTT_USER", ""))
    mqtt_pass: str = field(default_factory=lambda: _env("MQTT_PASS", ""))

    # Điều khiển
    # Tốc độ người dùng chọn: 0.1..1.0 (= 10..100% trên website).
    # Quy đổi sang duty PWM: 10% -> MIN_DUTY (chậm nhất mà motor vẫn quay), 100% -> MAX_DUTY.
    speed: float = field(default_factory=lambda: _env("SPEED", 0.5, float))
    min_duty: float = field(default_factory=lambda: _env("MIN_DUTY", 0.3, float))
    max_duty: float = field(default_factory=lambda: _env("MAX_DUTY", 0.6, float))  # bảo vệ motor TT 3-6V khi dùng pin ~11V
    # Quay tại chỗ (trái/phải) cần lực lớn hơn đi thẳng nên có thang riêng, vẫn ĐI THEO thanh tốc độ:
    # tốc độ 10% -> TURN_MIN_DUTY (yếu nhất mà xe vẫn quay được trên sàn), 100% -> TURN_DUTY.
    turn_duty: float = field(default_factory=lambda: _env("TURN_DUTY", 0.7, float))
    turn_min_duty: float = field(default_factory=lambda: _env("TURN_MIN_DUTY", 0.45, float))
    # Chế độ tự động quay với duty CỐ ĐỊNH (không theo thanh tốc độ) để TURN_90_S luôn đúng góc
    auto_turn_duty: float = field(default_factory=lambda: _env("AUTO_TURN_DUTY", 0.55, float))
    threshold_cm: float = field(default_factory=lambda: _env("THRESHOLD_CM", 25.0, float))
    heartbeat_timeout_s: float = field(default_factory=lambda: _env("HEARTBEAT_TIMEOUT_S", 1.5, float))
    loop_period_s: float = 0.05
    telemetry_period_s: float = 0.3

    # Chế độ tự động
    clear_factor: float = 1.5     # hướng "thoáng" khi khoảng cách >= threshold * clear_factor
    turn_s: float = field(default_factory=lambda: _env("TURN_S", 0.6, float))  # thời gian quay tại chỗ khi né
    # Không bên nào thoáng -> lùi BACKUP_S giây rồi quét lại; sau MAX_RETRIES lần mới dừng báo "blocked"
    backup_s: float = field(default_factory=lambda: _env("BACKUP_S", 0.6, float))
    max_retries: int = field(default_factory=lambda: _env("MAX_RETRIES", 4, int))
    # Né theo góc servo: quét nhiều góc, chọn hướng thoáng lệch ít nhất, xe quay đúng góc đó.
    # TURN_90_S = số giây quay tại chỗ được 90° (đo trên xe thật). Góc a -> quay a/90 * TURN_90_S giây.
    turn_90_s: float = field(default_factory=lambda: _env("TURN_90_S", 0.8, float))
    min_turn_s: float = field(default_factory=lambda: _env("MIN_TURN_S", 0.12, float))  # quay ngắn hơn -> motor không nhúc nhích
    # Các góc quét (độ, + = trái), cách nhau dấu phẩy. Để trống = tự chia đều từ -SERVO_SIDE_ANGLE..+SERVO_SIDE_ANGLE.
    scan_angles_raw: str = field(default_factory=lambda: _env("SCAN_ANGLES", ""))

    # Servo / cảm biến
    # Góc quét trái/phải (độ). Servo quay quá -> giảm SERVO_SIDE_ANGLE hoặc thu hẹp xung.
    side_angle: float = field(default_factory=lambda: _env("SERVO_SIDE_ANGLE", 35.0, float))
    # Độ rộng xung (giây) ứng với -90° / +90°. SG90 chuẩn ~0.0005..0.0024; bản nhái thường hẹp hơn.
    servo_min_pulse: float = field(default_factory=lambda: _env("SERVO_MIN_PULSE", 0.0005, float))
    servo_max_pulse: float = field(default_factory=lambda: _env("SERVO_MAX_PULSE", 0.0024, float))
    servo_settle_s: float = field(default_factory=lambda: _env("SERVO_SETTLE_S", 0.2, float))
    # Quay chậm: mỗi bước SERVO_STEP_DEG độ, nghỉ SERVO_STEP_S giây (mặc định 2°/0.04 s -> 35° ≈ 0.7 s)
    servo_step_deg: float = field(default_factory=lambda: _env("SERVO_STEP_DEG", 2.0, float))
    servo_step_s: float = field(default_factory=lambda: _env("SERVO_STEP_S", 0.04, float))
    max_distance_cm: float = 200.0

    # Camera OV5647 (luồng MJPEG qua HTTP, xem camera.py)
    camera_enabled: bool = field(default_factory=lambda: _env("CAMERA_ENABLED", True, bool))
    camera_port: int = field(default_factory=lambda: _env("CAMERA_PORT", 8001, int))
    camera_width: int = field(default_factory=lambda: _env("CAMERA_WIDTH", 640, int))
    camera_height: int = field(default_factory=lambda: _env("CAMERA_HEIGHT", 480, int))
    camera_fps: int = field(default_factory=lambda: _env("CAMERA_FPS", 15, int))
    camera_hflip: bool = field(default_factory=lambda: _env("CAMERA_HFLIP", False, bool))
    camera_vflip: bool = field(default_factory=lambda: _env("CAMERA_VFLIP", False, bool))
    camera_max_clients: int = field(default_factory=lambda: _env("CAMERA_MAX_CLIENTS", 3, int))
    camera_public_url: str = field(default_factory=lambda: _env("CAMERA_PUBLIC_URL", ""))  # để trống = tự đoán IP

    pins: Pins = field(default_factory=Pins)

    @property
    def scan_angles(self) -> list:
        """Góc quét, xếp từ trái sang phải. Không có góc 0 (phía trước đã đo trước khi quét)."""
        if self.scan_angles_raw.strip():
            angles = [float(a) for a in self.scan_angles_raw.split(",") if a.strip()]
        else:
            s = self.side_angle
            angles = [s, round(s * 2 / 3, 1), round(s / 3, 1), -round(s / 3, 1), -round(s * 2 / 3, 1), -s]
        return sorted({a for a in angles if a != 0}, reverse=True)

    @property
    def mqtt_hosts(self) -> list:
        """MQTT_HOST có thể ghi nhiều máy, cách nhau dấu phẩy (vd 2 laptop) — xe dùng máy nào đang bật."""
        return [h.strip() for h in self.mqtt_host.split(",") if h.strip()] or ["localhost"]


SPEED_MIN, SPEED_MAX = 0.1, 1.0


def clamp_speed(s: float) -> float:
    return round(max(SPEED_MIN, min(SPEED_MAX, s)), 3)


def turn_speed_to_duty(speed: float, turn_min_duty: float, turn_duty: float) -> float:
    """Duty khi quay tại chỗ: 10% -> turn_min_duty, 100% -> turn_duty, tuyến tính ở giữa."""
    return speed_to_duty(speed, turn_min_duty, turn_duty)


def speed_to_duty(speed: float, min_duty: float, max_duty: float) -> float:
    """10% -> min_duty, 100% -> max_duty, tuyến tính ở giữa."""
    t = (clamp_speed(speed) - SPEED_MIN) / (SPEED_MAX - SPEED_MIN)
    return round(min_duty + t * (max_duty - min_duty), 3)


def load_config() -> Config:
    cfg = Config()
    cfg.speed = clamp_speed(cfg.speed)
    if not 0 < cfg.min_duty <= cfg.max_duty <= 1:
        raise ValueError("Cần 0 < MIN_DUTY <= MAX_DUTY <= 1")
    if not 0 < cfg.turn_min_duty <= cfg.turn_duty <= 1:
        raise ValueError("Cần 0 < TURN_MIN_DUTY <= TURN_DUTY <= 1")
    if not 0 < cfg.auto_turn_duty <= 1:
        raise ValueError("Cần 0 < AUTO_TURN_DUTY <= 1")
    if cfg.turn_90_s <= 0:
        raise ValueError("Cần TURN_90_S > 0")
    cfg.scan_angles  # kiểm tra SCAN_ANGLES đọc được
    return cfg
