"""Lưu lịch sử hoạt động và dữ liệu cảm biến lên Firebase Realtime Database (REST API).

Bật bằng biến môi trường FIREBASE_URL (vd https://smartcar-03-default-rtdb.asia-southeast1.firebasedatabase.app).
Không đặt biến này thì mọi hàm ở đây không làm gì, backend vẫn chạy bình thường.

Cấu trúc dữ liệu trên Firebase:
    /events/<id>     cảnh báo từ xe (vật cản, mất heartbeat, bị chặn, tắt xe...)
    /commands/<id>   lệnh đã gửi tới xe và kết quả xác nhận (ack)
    /status/<id>     xe online / offline
    /telemetry/<id>  khoảng cách, chế độ, trạng thái, tốc độ — lấy mẫu mỗi TELEMETRY_EVERY_S giây
    /turns/<id>      mỗi lần chế độ tự động rẽ xong (góc, khoảng cách vật cản, hướng mới, kết quả quét)

Mất Internet (vd Pi đang phát WiFi XE-PI): bản ghi được giữ trong file CLOUD_PENDING_FILE và tự gửi lại
mỗi CLOUD_RETRY_S giây khi có mạng (vd chuyển Pi sang hotspot Ktoxz) — không mất dữ liệu.
"""
import json
import logging
import os
import queue
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

log = logging.getLogger("cloud")

FIREBASE_URL = os.getenv("FIREBASE_URL", "").strip().rstrip("/")
TELEMETRY_EVERY_S = float(os.getenv("TELEMETRY_EVERY_S", "5"))
KINDS = ("events", "commands", "status", "telemetry", "turns")
PENDING_FILE = Path(os.getenv("CLOUD_PENDING_FILE") or Path(__file__).resolve().parents[1] / "cloud_pending.jsonl")
RETRY_S = float(os.getenv("CLOUD_RETRY_S", "20"))

enabled = bool(FIREBASE_URL)
_q: "queue.Queue[tuple[str, dict]]" = queue.Queue(maxsize=1000)
_last_tele = 0.0
_file_lock = threading.Lock()


def _post(path: str, data: dict):
    data = {**data, "t_server": {".sv": "timestamp"}}  # giờ Firebase lúc nhận (giờ Pi có thể sai khi offline)
    req = urllib.request.Request(f"{FIREBASE_URL}/{path}.json", data=json.dumps(data, ensure_ascii=False).encode(),
                                 method="POST", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=5).read()


def _save_pending(path: str, data: dict):
    with _file_lock:
        with open(PENDING_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps({"path": path, "data": data}, ensure_ascii=False) + "\n")


def _read_pending() -> list:
    try:
        with open(PENDING_FILE, encoding="utf-8") as f:
            return [json.loads(l) for l in f if l.strip()]
    except FileNotFoundError:
        return []
    except ValueError:
        log.warning("File chờ cloud bị hỏng 1 dòng — bỏ qua")
        return []


def pending_count() -> int:
    with _file_lock:
        return len(_read_pending())


def _flush_pending() -> int:
    """Gửi lại các bản ghi đang chờ theo đúng thứ tự; dừng ở lỗi đầu tiên. Trả số bản ghi đã gửi."""
    with _file_lock:
        items = _read_pending()
    sent = 0
    for it in items:
        try:
            _post(it["path"], it["data"])
        except Exception:
            break
        sent += 1
    if sent:
        with _file_lock:
            rest = _read_pending()[sent:]   # có thể đã có bản ghi mới nối thêm trong lúc gửi
            with open(PENDING_FILE, "w", encoding="utf-8") as f:
                for it in rest:
                    f.write(json.dumps(it, ensure_ascii=False) + "\n")
        log.info("Đã gửi lại %d bản ghi đang chờ lên Firebase", sent)
    return sent


def _worker():
    while True:
        path, data = _q.get()
        if pending_count():            # còn bản ghi cũ đang chờ -> xếp sau để giữ thứ tự
            _save_pending(path, data)
            continue
        try:
            _post(path, data)
        except Exception as e:  # mất mạng / sai URL / hết hạn test mode: giữ lại để gửi sau
            log.warning("Không ghi được lên Firebase (%s): %s — giữ lại, sẽ gửi lại khi có mạng", path, e)
            _save_pending(path, data)


def _retry_loop():
    while True:
        time.sleep(RETRY_S)
        try:
            if pending_count():
                _flush_pending()
        except Exception:
            log.exception("Lỗi khi gửi lại bản ghi chờ")


def start():
    if enabled:
        threading.Thread(target=_worker, daemon=True, name="firebase").start()
        threading.Thread(target=_retry_loop, daemon=True, name="firebase-retry").start()
        log.info("Lưu lịch sử lên Firebase: %s", FIREBASE_URL)
    else:
        log.info("Chưa đặt FIREBASE_URL — không lưu lịch sử lên cloud")


def record(kind: str, data: dict):
    """Đưa 1 bản ghi vào hàng đợi (không chặn luồng MQTT). kind ∈ KINDS."""
    if not enabled:
        return
    try:
        _q.put_nowait((kind, {"t": time.time(), **data}))
    except queue.Full:
        log.warning("Hàng đợi Firebase đầy — bỏ qua 1 bản ghi")


def on_car_message(kind: str, data, pending: dict):
    """Gọi từ on_message của MQTT: chọn dữ liệu cần lưu."""
    global _last_tele
    if not enabled:
        return
    if kind == "event" and isinstance(data, dict):
        record("events", {"level": data.get("level"), "code": data.get("code"), "msg": data.get("msg")})
        if data.get("code") == "turn_done":
            record("turns", {"msg": data.get("msg"), **(data.get("data") or {})})
    elif kind == "status":
        record("status", {"status": data})
    elif kind == "ack" and isinstance(data, dict):
        cmd = pending.pop(data.get("id"), None) or {}
        record("commands", {"cmd": {k: v for k, v in cmd.items() if k != "id"}, "ok": data.get("ok"),
                            "error": data.get("error"), "mode": data.get("mode"), "distance_cm": data.get("distance_cm")})
    elif kind == "telemetry" and isinstance(data, dict):
        now = time.monotonic()
        if now - _last_tele >= TELEMETRY_EVERY_S:
            _last_tele = now
            record("telemetry", {k: data.get(k) for k in ("distance_cm", "mode", "state", "direction", "speed")})


def history(kind: str, limit: int) -> list:
    """Đọc `limit` bản ghi mới nhất của 1 loại, mới nhất trước."""
    if not enabled:
        return []
    q = urllib.parse.urlencode({"orderBy": '"$key"', "limitToLast": limit})
    with urllib.request.urlopen(f"{FIREBASE_URL}/{kind}.json?{q}", timeout=5) as r:
        data = json.loads(r.read() or b"null") or {}
    rows = [{"id": k, "kind": kind, **v} for k, v in data.items() if isinstance(v, dict)]
    return sorted(rows, key=lambda x: x.get("t", 0), reverse=True)
