"""Lớp phần cứng thật trên Raspberry Pi (gpiozero).

Chỉ import gpiozero bên trong hàm để code còn lại chạy được trên laptop.
"""
import time

from .config import clamp_speed, speed_to_duty, turn_speed_to_duty
from .protocol import Direction


class DriveTrain:
    """2 kênh L298N: kênh A = 2 motor bên trái, kênh B = 2 motor bên phải."""

    def __init__(self, pins, speed: float, min_duty: float, max_duty: float, turn_duty: float = 0.7,
                 turn_min_duty: float = 0.45):
        from gpiozero import DigitalOutputDevice, Motor

        if pins.ena == pins.enb:
            # ENA + ENB nối chung 1 chân: giữ chân đó luôn bật, tốc độ chỉnh bằng PWM trên IN1..IN4
            # (chạy được cả khi còn cắm jumper ENA/ENB trên L298N).
            self._enable = DigitalOutputDevice(pins.ena, initial_value=True)
            self.left = Motor(forward=pins.in1, backward=pins.in2, pwm=True)
            self.right = Motor(forward=pins.in3, backward=pins.in4, pwm=True)
        else:
            self._enable = None
            self.left = Motor(forward=pins.in1, backward=pins.in2, enable=pins.ena, pwm=True)
            self.right = Motor(forward=pins.in3, backward=pins.in4, enable=pins.enb, pwm=True)
        self.min_duty, self.max_duty = min_duty, max_duty
        self.turn_duty = turn_duty
        self.turn_min_duty = turn_min_duty
        self.speed = clamp_speed(speed)   # 0.1..1.0 (10..100%)
        self.direction = Direction.STOP

    def apply(self, d: Direction, turn_duty: float = None):
        s = speed_to_duty(self.speed, self.min_duty, self.max_duty)  # duty PWM thực tế
        # Quay tại chỗ: thang riêng TURN_MIN_DUTY..TURN_DUTY, đi theo thanh tốc độ.
        # turn_duty truyền vào (chế độ tự động) thì dùng đúng giá trị đó.
        t = turn_duty if turn_duty is not None else turn_speed_to_duty(self.speed, self.turn_min_duty, self.turn_duty)
        if d == Direction.FORWARD:
            self.left.forward(s); self.right.forward(s)
        elif d == Direction.BACKWARD:
            self.left.backward(s); self.right.backward(s)
        elif d == Direction.LEFT:      # quay tại chỗ sang trái (cần lực mạnh hơn -> turn_duty)
            self.left.backward(t); self.right.forward(t)
        elif d == Direction.RIGHT:     # quay tại chỗ sang phải
            self.left.forward(t); self.right.backward(t)
        else:
            self.left.stop(); self.right.stop()
            d = Direction.STOP
        self.direction = d

    def stop(self):
        self.apply(Direction.STOP)

    def set_speed(self, s: float):
        self.speed = clamp_speed(s)
        if self.direction != Direction.STOP:
            self.apply(self.direction)


class Ultrasonic:
    def __init__(self, trig: int, echo: int, max_cm: float):
        from gpiozero import DistanceSensor

        self._s = DistanceSensor(echo=echo, trigger=trig, max_distance=max_cm / 100, queue_len=3)

    def read_cm(self) -> float:
        return round(self._s.distance * 100, 1)


class Scanner:
    """Cảm biến siêu âm gắn trên servo SG90. Góc dương = bên trái."""

    def __init__(self, sensor, servo_pin: int, side_angle: float, settle_s: float,
                 min_pulse: float = 0.0005, max_pulse: float = 0.0024,
                 step_deg: float = 5.0, step_s: float = 0.03):
        from gpiozero import AngularServo

        self.sensor = sensor
        self.servo = AngularServo(servo_pin, min_angle=-90, max_angle=90,
                                  min_pulse_width=min_pulse, max_pulse_width=max_pulse)
        self.side_angle = side_angle
        self.settle_s = settle_s
        self.step_deg, self.step_s = step_deg, step_s
        self._angle = None
        self.center()

    def _look(self, angle: float):
        if angle == self._angle:
            return
        if self._angle is None:
            self.servo.angle = angle            # lần đầu chưa biết vị trí -> đặt thẳng
        else:
            # Quay từ từ từng bước nhỏ cho nhẹ nhàng, không giật
            step = self.step_deg if angle > self._angle else -self.step_deg
            a = self._angle
            while abs(angle - a) > self.step_deg:
                a += step
                self.servo.angle = a
                time.sleep(self.step_s)
            self.servo.angle = angle
        time.sleep(self.settle_s)
        self.servo.detach()   # thả xung giữ góc -> servo hết rung/kêu khi đứng yên
        self._angle = angle

    def center(self):
        self._look(0)

    def look(self, angle: float):
        """Quay cảm biến về góc `angle` (độ, + = trái)."""
        self._look(angle)

    def scan_angles(self, angles):
        """Quét lần lượt các góc (trái -> phải), trả [(góc, cm), ...]. Không tự quay về giữa."""
        out = []
        for a in angles:
            self._look(a)
            out.append((a, self.sensor.read_cm()))
        return out

    def front(self) -> float:
        self._look(0)
        return self.sensor.read_cm()

    def scan_sides(self):
        self._look(self.side_angle)
        left = self.sensor.read_cm()
        self._look(-self.side_angle)
        right = self.sensor.read_cm()
        self._look(0)
        return left, right


def build(cfg):
    p = cfg.pins
    drive = DriveTrain(p, cfg.speed, cfg.min_duty, cfg.max_duty, cfg.turn_duty, cfg.turn_min_duty)
    sensor = Ultrasonic(p.trig, p.echo, cfg.max_distance_cm)
    scanner = Scanner(sensor, p.servo, cfg.side_angle, cfg.servo_settle_s,
                      cfg.servo_min_pulse, cfg.servo_max_pulse,
                      cfg.servo_step_deg, cfg.servo_step_s)
    return drive, scanner
