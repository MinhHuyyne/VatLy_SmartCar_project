"""Kết nối MQTT phía xe (việc 7). Dùng paho-mqtt 2.x."""
import json
import logging
import socket
import threading

import paho.mqtt.client as mqtt

from .protocol import topics

log = logging.getLogger(__name__)


class MqttLink:
    def __init__(self, cfg):
        self.cfg = cfg
        self.t = topics(cfg.car_id)
        self.on_command = lambda cmd: None
        self.on_lost = lambda: None
        self.camera_info: dict = {"enabled": False}

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"smartcar-{cfg.car_id}")
        if cfg.mqtt_user:
            self.client.username_pw_set(cfg.mqtt_user, cfg.mqtt_pass)
        # Last Will: broker tự báo "offline" nếu xe rớt mạng đột ngột
        self.client.will_set(self.t["status"], "offline", qos=1, retain=True)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.reconnect_delay_set(min_delay=1, max_delay=5)

    def start(self):
        self.hosts = self.cfg.mqtt_hosts
        self.host = self.hosts[0]
        self._stopping = threading.Event()
        self.client.connect_async(self.host, self.cfg.mqtt_port, keepalive=5)
        self.client.loop_start()
        if len(self.hosts) > 1:
            threading.Thread(target=self._supervise, daemon=True, name="mqtt-host").start()

    def _reachable(self, host: str) -> bool:
        try:
            with socket.create_connection((host, self.cfg.mqtt_port), timeout=1.5):
                return True
        except OSError:
            return False

    def _supervise(self):
        """Nhiều broker: khi đang mất kết nối, tìm máy nào đang mở cổng MQTT thì chuyển sang máy đó."""
        while not self._stopping.wait(3):
            if self.client.is_connected():
                continue
            for h in self.hosts:
                if self._reachable(h):
                    if h != self.host:
                        log.info("Chuyển broker MQTT sang %s", h)
                        self.host = h
                        self.client.connect_async(h, self.cfg.mqtt_port, keepalive=5)
                    break

    def stop(self):
        if hasattr(self, "_stopping"):
            self._stopping.set()
        self.client.publish(self.t["camera"], json.dumps({"enabled": False}), qos=1, retain=True)
        self.client.publish(self.t["status"], "offline", qos=1, retain=True)
        self.client.loop_stop()
        self.client.disconnect()

    def publish(self, kind: str, payload: dict):
        qos = 0 if kind == "telemetry" else 1
        self.client.publish(self.t[kind], json.dumps(payload, ensure_ascii=False), qos=qos)

    def publish_camera(self, info: dict):
        self.camera_info = info
        self.client.publish(self.t["camera"], json.dumps(info), qos=1, retain=True)

    # ---- callbacks (chạy trong luồng của paho) ----
    def _on_connect(self, client, userdata, flags, reason_code, properties):
        log.info("MQTT connected: %s", reason_code)
        client.subscribe(self.t["cmd"], qos=1)
        client.publish(self.t["status"], "online", qos=1, retain=True)
        self.publish_camera(self.camera_info)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        log.warning("MQTT disconnected: %s", reason_code)
        self.on_lost()

    def _on_message(self, client, userdata, msg):
        try:
            cmd = json.loads(msg.payload)
            if not isinstance(cmd, dict):
                raise ValueError("payload phải là JSON object")
        except ValueError as e:
            log.warning("Lệnh không hợp lệ: %s", e)
            return
        self.on_command(cmd)
