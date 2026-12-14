"""Chế độ tự động: đi thẳng, gặp vật cản thì dừng - quét - né (việc 9).

Né theo góc servo: servo quét nhiều góc, chọn hướng thoáng lệch ít nhất; servo chỉ về hướng đó,
xe quay tại chỗ đúng góc ấy (theo thời gian TURN_90_S), xe quay xong thì servo về 0° rồi mới
ghi log + gửi event `turn_done` (backend lưu lên cloud).
"""
import logging
import time
from typing import Callable, Optional

from .protocol import Direction

log = logging.getLogger(__name__)


def decide(left_cm: float, right_cm: float, need_cm: float) -> Optional[Direction]:
    """Chọn hướng thoáng hơn; None nếu cả hai bên đều bị chặn."""
    options = [(left_cm, Direction.LEFT), (right_cm, Direction.RIGHT)]
    options = [o for o in options if o[0] >= need_cm]
    if not options:
        return None
    return max(options, key=lambda o: o[0])[1]


def choose_angle(readings, need_cm: float):
    """readings = [(góc, cm), ...]. Chọn hướng thoáng (>= need_cm) lệch ít nhất so với phía trước;
    hai hướng lệch bằng nhau thì lấy hướng xa hơn. None nếu không hướng nào thoáng."""
    clear = [(a, d) for a, d in readings if d >= need_cm]
    if not clear:
        return None
    return min(clear, key=lambda x: (abs(x[0]), -x[1]))


def turn_seconds(angle: float, turn_90_s: float, min_turn_s: float) -> float:
    return max(min_turn_s, abs(angle) / 90.0 * turn_90_s)


class AutoPilot:
    def __init__(self, drive, scanner, cfg, notify: Callable, should_abort: Callable[[], bool]):
        self.drive = drive
        self.scanner = scanner
        self.cfg = cfg
        self.notify = notify
        self.should_abort = should_abort
        self.last_distance = None
        self.reset()

    def reset(self):
        self.retries = 0
        self.blocked = False
        self.state = "cruising"

    def _wait(self, seconds: float) -> bool:
        """Ngủ nhưng thoát sớm nếu có lệnh mới (vd. đổi chế độ)."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.should_abort():
                return False
            time.sleep(0.02)
        return True

    def step(self):
        if self.blocked:
            return
        cfg = self.cfg
        d = self.scanner.front()
        self.last_distance = d

        # Có "độ trễ": đang chạy thì chỉ dừng khi < threshold; đang đứng (vừa né xong)
        # thì phải thoáng hẳn (>= threshold * clear_factor) mới đi tiếp. Tránh việc cảm biến
        # dao động quanh ngưỡng làm xe lại lao thẳng vào vật cản.
        need_front = cfg.threshold_cm if self.state == "cruising" else cfg.threshold_cm * cfg.clear_factor
        if d >= need_front:
            if self.state != "cruising":
                log.info("Phía trước thoáng (%.1f cm) -> đi thẳng", d)
            self.drive.apply(Direction.FORWARD)
            self.state = "cruising"
            self.retries = 0      # chỉ coi là "thoát" khi thật sự đi thẳng được
            return

        # Gặp vật cản: dừng, servo quét các góc
        self.drive.stop()
        self.state = "scanning"
        readings = self._scan()
        need = cfg.threshold_cm * cfg.clear_factor
        choice = choose_angle(readings, need)
        log.info("Vật cản trước %.1f cm | quét: %s -> %s", d,
                 ", ".join(f"{a:+.0f}°={c:.0f}cm" for a, c in readings),
                 f"{choice[0]:+.0f}°" if choice else "không có đường")

        # Mỗi lần gặp vật cản mà chưa đi thẳng lại được đều tính là 1 lần thử
        # (kể cả khi đã rẽ: xe rẽ không nổi / kẹt góc thì vẫn tiến tới "blocked").
        self.retries += 1
        if self.retries > cfg.max_retries:
            self.blocked = True
            self.state = "blocked"
            self.drive.stop()
            self.scanner.center()
            best = max(readings, key=lambda x: x[1]) if readings else (0, 0)
            self.notify("error", "blocked",
                        f"Không tìm được đường (trước {d} cm, xa nhất {best[1]} cm ở {best[0]:+.0f}°). Xe đã dừng.")
            return

        if choice is None:
            self.scanner.center()
            self.state = "reversing"
            self.drive.apply(Direction.BACKWARD)
            self._wait(cfg.backup_s)
            self.drive.stop()
            return

        angle, clear_cm = choice
        direction = Direction.LEFT if angle > 0 else Direction.RIGHT
        seconds = turn_seconds(angle, cfg.turn_90_s, cfg.min_turn_s)

        # Servo chỉ về hướng đã chọn, xe quay đúng góc đó
        self._look(angle)
        self.state = f"turning_{direction.value}"
        self.drive.apply(direction, turn_duty=cfg.auto_turn_duty)  # duty cố định -> TURN_90_S đúng góc
        finished = self._wait(seconds)
        self.drive.stop()
        # Xe quay xong -> servo về 0°
        self.scanner.center()
        if not finished:
            log.info("Đang rẽ thì có lệnh mới -> bỏ dở, không ghi log")
            return

        # Rẽ xong mới ghi log + gửi lên web/cloud
        side = "trái" if angle > 0 else "phải"
        msg = f"Đã rẽ {side} {abs(angle):.0f}° (vật cản {d} cm → hướng mới {clear_cm} cm)"
        log.info("[RẼ] %s", msg)
        self.notify("info", "turn_done", msg, data={
            "angle": angle, "side": "left" if angle > 0 else "right",
            "obstacle_cm": d, "clear_cm": clear_cm, "turn_s": round(seconds, 2),
            "scan": [[a, c] for a, c in readings],
        })
        # Vòng lặp sau sẽ đo lại phía trước rồi mới đi tiếp.

    def _scan(self):
        """[(góc, cm)] từ trái sang phải. Scanner cũ chỉ có scan_sides() thì dùng 2 góc ±side_angle."""
        if hasattr(self.scanner, "scan_angles"):
            return list(self.scanner.scan_angles(self.cfg.scan_angles))
        left, right = self.scanner.scan_sides()
        return [(self.cfg.side_angle, left), (-self.cfg.side_angle, right)]

    def _look(self, angle: float):
        if hasattr(self.scanner, "look"):
            self.scanner.look(angle)
