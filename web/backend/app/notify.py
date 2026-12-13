"""Gửi cảnh báo khẩn cấp về điện thoại qua Telegram Bot API.

Bật bằng 2 biến môi trường TELEGRAM_BOT_TOKEN và TELEGRAM_CHAT_ID (xem web/backend/.env.example).
Không đặt thì mọi hàm ở đây không làm gì, backend vẫn chạy bình thường.

Cảnh báo được gửi khi: xe bị chặn mọi hướng (blocked), vật cản quá gần khi đang tiến (obstacle_stop),
xe mất kết nối (status offline).
"""
import json
import logging
import os
import queue
import threading
import time
import urllib.request

log = logging.getLogger("notify")

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
MIN_GAP_S = float(os.getenv("TELEGRAM_MIN_GAP_S", "10"))  # chống gửi dồn dập cùng 1 loại cảnh báo

enabled = bool(BOT_TOKEN and CHAT_ID)
ALERT_EVENT_CODES = {"blocked", "obstacle_stop"}

_q: "queue.Queue[tuple[str, str]]" = queue.Queue(maxsize=100)
_last_sent: dict[str, float] = {}
_on_sent = lambda key, text, ok: None  # noqa: E731  (main.py gán lại để ghi nhật ký lên website)


def _send(text: str):
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        data=json.dumps({"chat_id": CHAT_ID, "text": text}, ensure_ascii=False).encode(),
        method="POST", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=8).read()


def _worker():
    while True:
        key, text = _q.get()
        try:
            _send(text)
            ok = True
        except Exception as e:  # mất mạng / sai token: chỉ ghi log
            log.warning("Không gửi được Telegram: %s", e)
            ok = False
        _on_sent(key, text, ok)


def start(on_sent=None):
    global _on_sent
    if on_sent:
        _on_sent = on_sent
    if enabled:
        threading.Thread(target=_worker, daemon=True, name="telegram").start()
        log.info("Gửi cảnh báo qua Telegram: bật")
    else:
        log.info("Chưa đặt TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID — không gửi cảnh báo về điện thoại")


def alert(key: str, text: str):
    if not enabled:
        return
    now = time.monotonic()
    if now - _last_sent.get(key, -1e9) < MIN_GAP_S:
        return
    _last_sent[key] = now
    try:
        _q.put_nowait((key, f"🚗 SmartCar: {text}"))
    except queue.Full:
        pass


def on_car_message(kind: str, data):
    """Gọi từ on_message của MQTT: chọn tin cần cảnh báo."""
    if kind == "event" and isinstance(data, dict) and data.get("code") in ALERT_EVENT_CODES:
        alert(data["code"], str(data.get("msg", data["code"])))
    elif kind == "status" and data == "offline":
        alert("offline", "Xe mất kết nối (offline).")
