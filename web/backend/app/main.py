"""Backend: cầu nối WebSocket (trình duyệt) <-> MQTT (xe).  (việc 8, 11)

Luồng:  Website --WS--> Backend --MQTT cmd--> Xe
        Xe --MQTT ack/telemetry/event/status--> Backend --WS--> Website
Chạy:   uvicorn app.main:app --host 0.0.0.0 --port 8000
"""
import asyncio
import json
import logging
import os
import socket
import time
import urllib.parse
import urllib.request
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import paho.mqtt.client as mqtt
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from . import cloud, notify
from .protocol import ALLOWED_CMD_TYPES, topics

log = logging.getLogger("backend")
logging.basicConfig(level=logging.INFO)

CAR_ID = os.getenv("SMARTCAR_ID", "car01")
MQTT_HOST = os.getenv("MQTT_HOST", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
PORT = int(os.getenv("PORT", "8000"))
# Pi Manager (cổng 80, chạy bằng root trên Pi) — dùng để đổi WiFi: Pi phát XE-PI <-> vào hotspot
PI_MANAGER_URL = os.getenv("PI_MANAGER_URL", "http://127.0.0.1:80").rstrip("/")
AP_SSID = os.getenv("AP_SSID", "XE-PI")
AP_IP = os.getenv("AP_IP", "192.168.4.1")
FRONTEND_DIR = Path(os.getenv("FRONTEND_DIR", Path(__file__).resolve().parents[2] / "frontend" / "dist"))

T = topics(CAR_ID)
TOPIC_TO_KIND = {v: k for k, v in T.items() if k != "cmd"}


class Hub:
    def __init__(self):
        self.clients: set[WebSocket] = set()
        self.queue: asyncio.Queue = asyncio.Queue()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.broker_connected = False
        self.last = {"status": "unknown", "telemetry": None, "camera": {"enabled": False}}

    def push_threadsafe(self, msg: dict):
        if self.loop:
            self.loop.call_soon_threadsafe(self.queue.put_nowait, msg)

    async def broadcaster(self):
        while True:
            msg = await self.queue.get()
            data = json.dumps(msg, ensure_ascii=False)
            for ws in list(self.clients):
                try:
                    await ws.send_text(data)
                except Exception:
                    self.clients.discard(ws)


hub = Hub()
sent_cmds: dict[str, dict] = {}  # id -> lệnh, để ghép với ack khi lưu lịch sử lên cloud
mq = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"smartcar-backend-{uuid.uuid4().hex[:6]}")


def on_connect(client, userdata, flags, reason_code, properties):
    hub.broker_connected = True
    for kind, topic in T.items():
        if kind != "cmd":
            client.subscribe(topic, qos=1)
    hub.push_threadsafe({"kind": "broker", "data": {"connected": True}})


def on_disconnect(client, userdata, flags, reason_code, properties):
    hub.broker_connected = False
    hub.push_threadsafe({"kind": "broker", "data": {"connected": False}})


def on_message(client, userdata, msg):
    # Lỗi ở đây (vd 1 gói JSON hỏng) mà không bắt sẽ làm chết luồng MQTT của paho:
    # backend vẫn chạy nhưng không còn nhận gì từ xe. Nên bắt mọi lỗi, ghi log rồi bỏ qua gói đó.
    try:
        kind = TOPIC_TO_KIND.get(msg.topic)
        if not kind:
            return
        raw = msg.payload.decode("utf-8", "replace")
        data = raw if kind == "status" else json.loads(raw)
        if kind in hub.last:
            hub.last[kind] = data
        hub.push_threadsafe({"kind": kind, "data": data})
        cloud.on_car_message(kind, data, sent_cmds)
        # Tin "retained" là trạng thái cũ broker giữ lại (vd xe đã offline từ trước khi backend bật):
        # không gửi lại cảnh báo Telegram cho nó.
        if not msg.retain:
            notify.on_car_message(kind, data)
    except Exception:
        log.exception("Bỏ qua gói MQTT không hợp lệ trên %s", msg.topic)


mq.on_connect, mq.on_disconnect, mq.on_message = on_connect, on_disconnect, on_message


def on_alert_sent(key: str, text: str, ok: bool):
    """Ghi lại mỗi lần gửi cảnh báo Telegram: hiện trong nhật ký website + lưu lên cloud."""
    msg = f"📱 Đã gửi cảnh báo về điện thoại: {text}" if ok else f"Không gửi được cảnh báo Telegram ({key})"
    ev = {"level": "info" if ok else "warn", "code": "telegram_sent" if ok else "telegram_failed", "msg": msg}
    hub.push_threadsafe({"kind": "event", "data": {**ev, "ts": time.time()}})
    cloud.record("events", ev)


def lan_urls() -> list[str]:
    """Các địa chỉ trong mạng LAN để mở trên điện thoại."""
    ips = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    ips.discard("127.0.0.1")
    return [f"http://{ip}:{PORT}" for ip in sorted(ips)]


@asynccontextmanager
async def lifespan(app: FastAPI):
    hub.loop = asyncio.get_running_loop()
    task = asyncio.create_task(hub.broadcaster())
    cloud.start()
    notify.start(on_alert_sent)
    mq.connect_async(MQTT_HOST, MQTT_PORT, keepalive=10)
    mq.loop_start()
    log.info("MQTT -> %s:%s, car=%s", MQTT_HOST, MQTT_PORT, CAR_ID)
    urls = lan_urls()
    if urls:
        log.info("📱 Mở trên điện thoại (cùng Wi-Fi): %s", "  |  ".join(urls))
    if not (FRONTEND_DIR / "index.html").exists():
        log.warning("Chưa có giao diện ở %s — chạy `npm run build` trong web/frontend", FRONTEND_DIR)
    yield
    mq.loop_stop()
    task.cancel()


app = FastAPI(title="Smart Car Backend", lifespan=lifespan)


@app.get("/api/connect")
def connect_info():
    return {"urls": lan_urls()}


@app.get("/api/health")
def health():
    return {"broker_connected": hub.broker_connected, "car_status": hub.last["status"], "car_id": CAR_ID}


@app.get("/api/history")
async def get_history(kind: str = "events", limit: int = 30):
    """Lịch sử lưu trên Firebase. kind: events | commands | status | telemetry."""
    if kind not in cloud.KINDS:
        raise HTTPException(400, f"kind phải là một trong {cloud.KINDS}")
    if not cloud.enabled:
        return {"enabled": False, "items": []}
    pending = await asyncio.to_thread(cloud.pending_count)
    try:
        items = await asyncio.to_thread(cloud.history, kind, max(1, min(limit, 200)))
    except Exception as e:
        if pending:  # đang offline (vd WiFi XE-PI): không đọc được cloud nhưng dữ liệu vẫn đang được giữ
            return {"enabled": True, "items": [], "pending": pending, "offline": True}
        raise HTTPException(502, f"Không đọc được Firebase: {e}")
    return {"enabled": True, "items": items, "pending": pending}


# ---- Mạng WiFi của Pi (qua Pi Manager) ----
def _pi_manager(path: str, timeout: float = 4) -> dict:
    with urllib.request.urlopen(PI_MANAGER_URL + path, timeout=timeout) as r:
        return json.loads(r.read().decode())


@app.get("/api/network")
async def get_network():
    """Pi đang phát WiFi riêng (ap) hay đang vào hotspot (client), và các WiFi đã lưu."""
    try:
        st = await asyncio.to_thread(_pi_manager, "/api/status")
    except Exception as e:  # backend chạy trên laptop / chưa cài Pi Manager
        return {"available": False, "reason": str(e)[:120]}
    last_ip = st.get("last_ip") or {}
    nets = st.get("mang") or [{"ten": t, "ssid": t, "last_ip": last_ip.get(t, "")} for t in st.get("da_luu", [])]
    networks = [{"id": n["ten"], "ssid": n.get("ssid") or n["ten"], "last_ip": n.get("last_ip", "")} for n in nets]
    is_ap = st.get("che_do") == "XE-PI"
    current = next((n for n in networks if n["id"] == st.get("wifi")), None)
    return {
        "available": True,
        "mode": "ap" if is_ap else "client",
        "current": AP_SSID if is_ap else (current["ssid"] if current else st.get("wifi")),
        "current_id": None if is_ap else st.get("wifi"),
        "ip": st.get("ip"),
        "busy": bool(st.get("dang_xu_ly")),
        "ap": {"ssid": AP_SSID, "ip": AP_IP},
        "networks": networks,
    }


@app.post("/api/network/switch")
async def switch_network(body: dict):
    """body: {"target": "ap"} -> Pi phát XE-PI;  {"target": "<id WiFi đã lưu>"} -> Pi vào hotspot đó."""
    target = str(body.get("target", ""))
    if not target:
        raise HTTPException(400, "Thiếu target")
    path = "/api/ap" if target == "ap" else "/api/switch?c=" + urllib.parse.quote(target)
    try:
        res = await asyncio.to_thread(_pi_manager, path, 8)
    except Exception as e:
        raise HTTPException(502, f"Không liên lạc được Pi Manager: {e}")
    log.info("Đổi mạng -> %s: %s", target, res.get("msg"))
    return {"ok": True, "msg": res.get("msg", "")}


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    hub.clients.add(ws)
    await ws.send_text(json.dumps({"kind": "hello", "data": {
        "car_id": CAR_ID, "broker_connected": hub.broker_connected, **hub.last}}, ensure_ascii=False))
    try:
        while True:
            try:
                cmd = json.loads(await ws.receive_text())
            except ValueError:
                continue
            if not isinstance(cmd, dict) or cmd.get("type") not in ALLOWED_CMD_TYPES:
                continue
            if cmd["type"] == "heartbeat":
                mq.publish(T["cmd"], json.dumps(cmd), qos=0)
                continue
            cmd.setdefault("id", uuid.uuid4().hex[:8])
            mq.publish(T["cmd"], json.dumps(cmd), qos=1)
            if cloud.enabled:
                sent_cmds[cmd["id"]] = cmd
                if len(sent_cmds) > 500:  # lệnh không có ack (xe offline) -> bỏ bớt
                    sent_cmds.pop(next(iter(sent_cmds)))
            await ws.send_text(json.dumps({"kind": "sent", "data": {"id": cmd["id"]}}))
    except WebSocketDisconnect:
        pass
    finally:
        hub.clients.discard(ws)


# Phục vụ bản build React (web/frontend/dist, tạo bằng `npm run build`) ở "/"
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
