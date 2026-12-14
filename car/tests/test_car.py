"""Test logic xe bằng phần cứng giả lập — không cần Pi, không cần broker."""
import time

from smartcar.autopilot import choose_angle, decide, turn_seconds
from smartcar.config import Config
from smartcar.controller import CarController
from smartcar.protocol import Direction, Mode
from smartcar.sim import SimDrive


class FakeScanner:
    def __init__(self, front=100.0, left=100.0, right=100.0):
        self.front_cm, self.left_cm, self.right_cm = front, left, right
        self.looks = []          # lịch sử góc servo

    def center(self):
        self.looks.append(0)

    def look(self, angle):
        self.looks.append(angle)

    def scan_angles(self, angles):
        out = []
        for a in angles:
            self.looks.append(a)
            out.append((a, self.left_cm if a > 0 else self.right_cm))
        return out

    def front(self):
        return self.front_cm

    def scan_sides(self):
        return self.left_cm, self.right_cm


def make(front=100.0, left=100.0, right=100.0):
    cfg = Config()
    cfg.turn_s = cfg.backup_s = 0.0
    cfg.turn_90_s, cfg.min_turn_s = 0.0001, 0.0
    sent = []
    drive = SimDrive(cfg.speed)
    scanner = FakeScanner(front, left, right)
    ctrl = CarController(drive, scanner, cfg, publish=lambda k, p: sent.append((k, p)))
    return ctrl, drive, scanner, sent


def acks(sent):
    return [p for k, p in sent if k == "ack"]


# ---- decide() ----
def test_decide_picks_wider_side():
    assert decide(80, 40, 30) == Direction.LEFT
    assert decide(40, 90, 30) == Direction.RIGHT


def test_decide_blocked():
    assert decide(10, 20, 30) is None


# ---- thủ công ----
def test_manual_move_and_ack():
    ctrl, drive, _, sent = make()
    ctrl.handle({"type": "move", "dir": "forward", "id": "a1"})
    assert drive.direction == Direction.FORWARD
    assert acks(sent)[-1]["id"] == "a1" and acks(sent)[-1]["ok"]


def test_manual_safety_stop_near_obstacle():
    ctrl, drive, scanner, sent = make(front=100)
    ctrl.handle({"type": "move", "dir": "forward"})
    scanner.front_cm = 10
    ctrl.tick()
    assert drive.direction == Direction.STOP
    assert any(k == "event" and p["code"] == "obstacle_stop" for k, p in sent)


def test_manual_refuses_forward_when_too_close():
    ctrl, drive, _, sent = make(front=10)
    ctrl.tick()
    ctrl.handle({"type": "move", "dir": "forward", "id": "x"})
    assert drive.direction == Direction.STOP
    assert acks(sent)[-1]["error"] == "obstacle"


def test_heartbeat_timeout_stops_car():
    ctrl, drive, _, sent = make()
    ctrl.cfg.heartbeat_timeout_s = 0.01
    ctrl.handle({"type": "move", "dir": "backward"})
    time.sleep(0.03)
    ctrl.tick()
    assert drive.direction == Direction.STOP


# ---- chuyển chế độ ----
def test_mode_switch_stops_first_and_ignores_manual_in_auto():
    ctrl, drive, _, sent = make()
    ctrl.handle({"type": "move", "dir": "backward"})
    ctrl.handle({"type": "mode", "mode": "auto"})
    assert ctrl.mode == Mode.AUTO and drive.direction == Direction.STOP
    ctrl.handle({"type": "move", "dir": "left", "id": "m"})
    assert acks(sent)[-1]["error"] == "auto_mode"


# ---- tự động ----
def test_auto_cruises_when_clear():
    ctrl, drive, _, _ = make(front=100)
    ctrl.handle({"type": "mode", "mode": "auto"})
    ctrl.tick()
    assert drive.direction == Direction.FORWARD


def test_auto_turns_to_clear_side():
    ctrl, drive, _, _ = make(front=10, left=20, right=120)
    ctrl.handle({"type": "mode", "mode": "auto"})
    ctrl.tick()
    assert Direction.RIGHT in drive.history


def test_auto_backs_up_then_reports_blocked():
    ctrl, drive, _, sent = make(front=10, left=10, right=10)
    ctrl.handle({"type": "mode", "mode": "auto"})
    for _ in range(ctrl.cfg.max_retries + 1):
        ctrl.tick()
    assert Direction.BACKWARD in drive.history
    assert ctrl.state == "blocked" and drive.direction == Direction.STOP
    assert any(k == "event" and p["code"] == "blocked" for k, p in sent)


def test_config_validation():
    ctrl, drive, _, sent = make()
    ctrl.handle({"type": "config", "threshold_cm": 40, "speed": 0.9, "id": "c"})
    assert ctrl.cfg.threshold_cm == 40
    assert drive.speed == 0.9
    ctrl.handle({"type": "config", "threshold_cm": 999, "id": "d"})
    assert acks(sent)[-1]["ok"] is False


def test_speed_range_10_to_100_percent():
    ctrl, drive, _, sent = make()
    for i, ok in enumerate((0.1, 0.55, 1.0)):
        ctrl.handle({"type": "config", "speed": ok, "id": f"s{i}"})
        assert acks(sent)[-1]["ok"] and drive.speed == ok
    for i, bad in enumerate((0.05, 1.5, 0)):
        ctrl.handle({"type": "config", "speed": bad, "id": f"b{i}"})
        assert acks(sent)[-1]["ok"] is False
    assert drive.speed == 1.0


def test_duplicate_command_id_is_not_executed_twice():
    ctrl, drive, _, sent = make()
    ctrl.handle({"type": "move", "dir": "forward", "id": "dup"})
    ctrl.handle({"type": "move", "dir": "stop", "id": "x"})
    ctrl.handle({"type": "move", "dir": "forward", "id": "dup"})  # QoS 1 gửi lại
    assert drive.direction == Direction.STOP
    assert acks(sent)[-1]["id"] == "dup" and acks(sent)[-1]["ok"]


def test_speed_to_duty_mapping():
    from smartcar.config import speed_to_duty
    assert speed_to_duty(0.1, 0.3, 0.6) == 0.3     # 10%  -> chậm nhất vẫn quay
    assert speed_to_duty(1.0, 0.3, 0.6) == 0.6     # 100% -> giới hạn an toàn
    assert speed_to_duty(0.55, 0.3, 0.6) == 0.45   # ở giữa
    assert speed_to_duty(1.0, 0.3, 1.0) == 1.0     # nếu cho phép full điện áp


# ---- tắt xe ----
def test_shutdown_requires_confirm_and_calls_power_off():
    ctrl, drive, _, sent = make()
    calls = []
    ctrl.power_off = lambda: calls.append(1)
    ctrl.handle({"type": "move", "dir": "forward"})
    ctrl.handle({"type": "shutdown", "id": "s0"})
    assert not calls and acks(sent)[-1]["ok"] is False
    ctrl.handle({"type": "shutdown", "confirm": True, "id": "s1"})
    assert calls == [1]
    assert drive.direction == Direction.STOP
    assert acks(sent)[-1]["id"] == "s1" and acks(sent)[-1]["ok"]
    assert any(k == "event" and p["code"] == "shutdown" for k, p in sent)


def test_shutdown_not_supported_without_power_off():
    ctrl, _, _, sent = make()
    ctrl.handle({"type": "shutdown", "confirm": True, "id": "s2"})
    assert acks(sent)[-1]["ok"] is False and acks(sent)[-1]["error"] == "not_supported"


def test_auto_reports_blocked_when_turning_does_not_clear_front():
    # Rẽ được nhưng phía trước vẫn bị chặn (xe rẽ không nổi / kẹt góc) -> cuối cùng vẫn báo blocked
    ctrl, drive, _, sent = make(front=10, left=100, right=100)
    ctrl.handle({"type": "mode", "mode": "auto"})
    for _ in range(ctrl.cfg.max_retries + 1):
        ctrl.tick()
    assert ctrl.state == "blocked" and drive.direction == Direction.STOP
    assert any(k == "event" and p["code"] == "blocked" for k, p in sent)


# ---- né theo góc servo + log rẽ ----
def test_choose_angle_prefers_smallest_clear_turn():
    readings = [(35, 200), (23.3, 80), (11.7, 20), (-11.7, 60), (-23.3, 90), (-35, 150)]
    assert choose_angle(readings, 37.5) == (-11.7, 60)      # lệch ít nhất trong các hướng thoáng
    assert choose_angle([(20, 50), (-20, 70)], 37.5) == (-20, 70)  # lệch bằng nhau -> hướng xa hơn
    assert choose_angle([(20, 10), (-20, 30)], 37.5) is None


def test_turn_seconds_proportional_to_angle():
    assert turn_seconds(90, 0.8, 0.1) == 0.8
    assert abs(turn_seconds(-45, 0.8, 0.1) - 0.4) < 1e-9
    assert turn_seconds(5, 0.8, 0.12) == 0.12               # góc rất nhỏ -> vẫn quay đủ lâu để motor chạy


def test_default_scan_angles_from_side_angle():
    cfg = Config()
    cfg.side_angle, cfg.scan_angles_raw = 30, ""
    assert cfg.scan_angles == [30, 20.0, 10.0, -10.0, -20.0, -30]
    cfg.scan_angles_raw = "-60, 0, 60, 30"
    assert cfg.scan_angles == [60, 30, -60]                 # bỏ 0, xếp trái -> phải


def test_auto_turn_points_servo_then_centers_then_logs():
    ctrl, drive, scanner, sent = make(front=10, left=100, right=20)
    ctrl.handle({"type": "mode", "mode": "auto"})
    ctrl.tick()
    turns = [p for k, p in sent if k == "event" and p["code"] == "turn_done"]
    assert len(turns) == 1
    data = turns[0]["data"]
    assert data["side"] == "left" and data["angle"] > 0 and data["clear_cm"] == 100
    smallest_left = min(a for a in ctrl.cfg.scan_angles if a > 0)
    assert data["angle"] == smallest_left                  # hướng thoáng lệch ít nhất
    # servo: quét -> chỉ về góc đã chọn -> về 0
    assert scanner.looks[-2:] == [data["angle"], 0]
    # xe đã quay trái rồi dừng trước khi ghi log
    assert Direction.LEFT in drive.history and drive.direction == Direction.STOP


def test_turn_not_logged_when_interrupted():
    ctrl, drive, scanner, sent = make(front=10, left=100, right=20)
    ctrl.cfg.min_turn_s = 0.5
    ctrl.handle({"type": "mode", "mode": "auto"})
    ctrl.autopilot.should_abort = lambda: True             # có lệnh mới giữa lúc đang quay
    ctrl.tick()
    assert not any(k == "event" and p["code"] == "turn_done" for k, p in sent)
    assert drive.direction == Direction.STOP and scanner.looks[-1] == 0


def test_sim_scanner_scan_angles():
    from smartcar.sim import build
    cfg = Config()
    drive, scanner = build(cfg)
    r = scanner.scan_angles(cfg.scan_angles)
    assert [a for a, _ in r] == cfg.scan_angles and all(c > 0 for _, c in r)


def test_heartbeat_does_not_abort_auto_turn():
    # Lỗi cũ: heartbeat 500 ms/lần nằm trong hàng đợi -> tự động tưởng có lệnh mới -> huỷ mọi cú rẽ
    ctrl, drive, _, sent = make(front=10, left=100, right=20)
    ctrl.handle({"type": "mode", "mode": "auto"})
    ctrl.submit({"type": "heartbeat"})
    ctrl.cfg.min_turn_s = 0.05
    ctrl.tick()
    assert any(k == "event" and p["code"] == "turn_done" for k, p in sent)


def test_real_command_still_aborts_turn():
    ctrl, drive, _, sent = make(front=10, left=100, right=20)
    ctrl.handle({"type": "mode", "mode": "auto"})
    ctrl.submit({"type": "mode", "mode": "manual"})
    ctrl.cfg.min_turn_s = 0.5
    ctrl.tick()
    assert not any(k == "event" and p["code"] == "turn_done" for k, p in sent)


def test_turn_duty_follows_speed_slider():
    from smartcar.config import turn_speed_to_duty
    assert turn_speed_to_duty(0.1, 0.45, 0.7) == 0.45      # 10%  -> quay chậm nhất
    assert turn_speed_to_duty(1.0, 0.45, 0.7) == 0.7       # 100% -> quay nhanh nhất
    lo, mid, hi = (turn_speed_to_duty(v, 0.45, 0.7) for v in (0.2, 0.5, 0.9))
    assert lo < mid < hi                                    # biến thiên theo thanh tốc độ


def test_auto_turn_uses_fixed_duty():
    calls = []

    class RecDrive(SimDrive):
        def apply(self, d, turn_duty=None):
            calls.append((d, turn_duty))
            super().apply(d)

    cfg = Config()
    cfg.turn_90_s, cfg.min_turn_s, cfg.backup_s = 0.0001, 0.0, 0.0
    drive = RecDrive(cfg.speed)
    ctrl = CarController(drive, FakeScanner(front=10, left=100, right=20), cfg, publish=lambda k, p: None)
    ctrl.handle({"type": "mode", "mode": "auto"})
    ctrl.tick()
    assert (Direction.LEFT, cfg.auto_turn_duty) in calls
