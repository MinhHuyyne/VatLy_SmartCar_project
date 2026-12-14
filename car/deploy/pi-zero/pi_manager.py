#!/usr/bin/env python3
# Pi Manager: quan ly Pi tu dien thoai (doi mang, tat may, khoi dong lai, dieu khien web xe)
# Chay bang root (systemd service pi-manager), cong 80 -> mo http://192.168.4.1

import json, os, subprocess, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn
from urllib.parse import urlparse, parse_qs

PORT = 80
AP = "pi-ap"                   # ten ket noi WiFi phat (XE-PI)
MAT_MANG_TOI_DA = 90           # giay: o mang ngoai ma mat ket noi lau hon -> tu ve XE-PI
STATE_FILE = "/var/lib/pi-manager/state.json"

khoa_mang = threading.Lock()
nhat_ky = []                   # log hien tren web
state = {"target": "ap", "last_ip": {}}


def log(msg):
    t = time.strftime("%H:%M:%S")
    nhat_ky.append(f"{t}  {msg}")
    del nhat_ky[:-40]
    print(msg, flush=True)


def sh(cmd, timeout=30):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except Exception as e:
        return 1, str(e)


def luu_state():
    try:
        os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
        with open(STATE_FILE, "w") as f:
            json.dump(state, f)
    except Exception:
        pass


def doc_state():
    try:
        with open(STATE_FILE) as f:
            state["last_ip"] = json.load(f).get("last_ip", {})
    except Exception:
        pass


# ---------------- MANG ----------------
def wifi_dang_dung():
    rc, out = sh(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show", "--active"])
    for line in out.splitlines():
        if line.endswith(":802-11-wireless"):
            return line.rsplit(":", 1)[0]
    return ""


def wifi_da_luu():
    rc, out = sh(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"])
    return [l.rsplit(":", 1)[0] for l in out.splitlines()
            if l.endswith(":802-11-wireless") and l.rsplit(":", 1)[0] != AP]


def ssid_cua(ten):
    rc, out = sh(["nmcli", "-g", "802-11-wireless.ssid", "connection", "show", ten])
    return out.strip() if rc == 0 and out.strip() else ten


def ip_wlan0():
    rc, out = sh(["ip", "-4", "-o", "addr", "show", "wlan0"])
    for part in out.split():
        if "/" in part and part[0].isdigit():
            return part.split("/")[0]
    return ""


def ve_ap(ly_do=""):
    with khoa_mang:
        if ly_do:
            log(ly_do)
        sh(["nmcli", "--wait", "30", "connection", "up", AP], timeout=45)
        state["target"] = "ap"
        luu_state()
        log("Dang phat XE-PI (192.168.4.1)")


def chuyen_mang(ten):
    with khoa_mang:
        log(f"Dang chuyen sang '{ten}' ...")
        sh(["nmcli", "connection", "down", AP], timeout=20)
        time.sleep(2)
        rc, out = sh(["nmcli", "--wait", "40", "connection", "up", ten], timeout=60)
        ip = ""
        if rc == 0:
            for _ in range(15):
                ip = ip_wlan0()
                if ip:
                    break
                time.sleep(1)
        if rc == 0 and ip:
            state["target"] = ten
            state["last_ip"][ten] = ip
            luu_state()
            log(f"Da vao '{ten}', IP: {ip}")
            return
        log(f"Khong vao duoc '{ten}': {out[-120:]}")
    ve_ap("Quay ve XE-PI")


def canh_gac():
    # Dam bao luon co WiFi: luc khoi dong hoac khi mang ngoai mat qua lau -> ve XE-PI
    time.sleep(20)
    if not wifi_dang_dung():
        ve_ap("Luc khoi dong chua co WiFi -> bat XE-PI")
    mat = 0
    while True:
        time.sleep(15)
        if khoa_mang.locked():
            continue
        dang = wifi_dang_dung()
        if state["target"] == "ap":
            if dang != AP:
                ve_ap("XE-PI bi tat -> bat lai")
            mat = 0
        else:
            mat = 0 if dang == state["target"] else mat + 15
            if mat >= MAT_MANG_TOI_DA:
                mat = 0
                ve_ap(f"Mat '{state['target']}' qua {MAT_MANG_TOI_DA}s -> ve XE-PI")


def them_wifi(ssid, psk):
    ssid = ssid.strip()
    if not ssid or len(psk) < 8:
        return False, "Ten WiFi trong hoac mat khau < 8 ky tu"
    sh(["nmcli", "connection", "delete", ssid])
    rc, out = sh(["nmcli", "connection", "add", "type", "wifi", "ifname", "wlan0",
                  "con-name", ssid, "ssid", ssid,
                  "wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", psk,
                  "connection.autoconnect", "no", "802-11-wireless.powersave", "2"])
    if rc != 0:
        return False, out
    log(f"Da luu WiFi '{ssid}'")
    return True, "ok"


# ---------------- THONG TIN ----------------
def thong_tin():
    _, temp = sh(["vcgencmd", "measure_temp"])
    _, thr = sh(["vcgencmd", "get_throttled"])
    _, car = sh(["systemctl", "is-active", "car-web"])
    try:
        up = int(float(open("/proc/uptime").read().split()[0]))
    except Exception:
        up = 0
    thr = thr.replace("throttled=", "")
    return {
        "wifi": wifi_dang_dung() or "(khong co)",
        "che_do": "XE-PI" if state["target"] == "ap" else state["target"],
        "ip": ip_wlan0(),
        "last_ip": state["last_ip"],
        "da_luu": wifi_da_luu(),
        "mang": [{"ten": t, "ssid": ssid_cua(t), "last_ip": state["last_ip"].get(t, "")} for t in wifi_da_luu()],
        "nhiet_do": temp.replace("temp=", ""),
        "nguon_on": thr == "0x0",
        "throttled": thr,
        "uptime": f"{up // 3600}h{(up % 3600) // 60:02d}m",
        "car_web": car,
        "dang_xu_ly": khoa_mang.locked(),
        "nhat_ky": nhat_ky[-12:],
    }


# ---------------- WEB ----------------
HTML = r"""<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pi Manager</title><style>
*{box-sizing:border-box}body{margin:0;background:#111;color:#eee;font-family:sans-serif;padding:12px;max-width:520px;margin:auto}
h1{font-size:22px;margin:4px 0 12px}h2{font-size:16px;color:#9ad;margin:18px 0 8px}
.card{background:#1c1c1c;border:1px solid #333;border-radius:12px;padding:12px;margin-bottom:10px}
.row{display:flex;justify-content:space-between;padding:4px 0;border-bottom:1px solid #262626}.row:last-child{border:0}
.ok{color:#6c6}.bad{color:#f66}
button,a.btn{display:block;width:100%;padding:14px;margin:6px 0;font-size:17px;border:0;border-radius:10px;
 background:#2d6cdf;color:#fff;text-align:center;text-decoration:none}
button.red{background:#c62828}button.gray{background:#444}button.green{background:#2e7d32}
button:disabled{opacity:.5}
input{width:100%;padding:12px;margin:4px 0;font-size:16px;border-radius:8px;border:1px solid #444;background:#222;color:#eee}
pre{white-space:pre-wrap;font-size:12px;color:#aaa;margin:0}
.small{font-size:13px;color:#999}
</style></head><body>
<h1>🚗 Pi Manager</h1>

<div class="card" id="tt">Dang tai...</div>
<a class="btn" id="carlink" href="#">🎮 Mo web dieu khien xe</a>

<h2>📶 Mang</h2>
<div class="card">
 <div id="dsmang"></div>
 <button class="gray" onclick="lenh('/api/ap','Ve WiFi XE-PI?')">📡 Ve WiFi XE-PI</button>
 <div class="small">Khi chuyen mang, ket noi dien thoai sang mang do roi mo lai trang bang IP moi.
 Neu that bai hoac mat mang &gt; 90 giay, Pi tu quay ve XE-PI. Khoi dong lai cung luon ve XE-PI.</div>
</div>

<h2>➕ Them WiFi</h2>
<div class="card">
 <input id="ssid" placeholder="Ten WiFi (vd: Ktoxz)">
 <input id="psk" type="password" placeholder="Mat khau (>= 8 ky tu)">
 <button class="green" onclick="themWifi()">Luu WiFi</button>
</div>

<h2>🎮 Web dieu khien xe</h2>
<div class="card">
 <button onclick="lenh('/api/car?a=restart')">🔄 Khoi dong lai web xe</button>
 <button class="gray" onclick="lenh('/api/car?a=stop')">⏹ Dung web xe</button>
</div>

<h2>⚡ Nguon</h2>
<div class="card">
 <button class="gray" onclick="lenh('/api/reboot','Khoi dong lai Pi? (se ve XE-PI)')">🔁 Khoi dong lai</button>
 <button class="red" onclick="lenh('/api/poweroff','TAT MAY Pi? Doi den tat han roi moi gat cong tac.')">⏻ Tat may</button>
</div>

<h2>📝 Nhat ky</h2>
<div class="card"><pre id="log"></pre></div>

<script>
const $=id=>document.getElementById(id);
carlink.href="http://"+location.hostname+":8000";
async function lenh(url,hoi){ if(hoi&&!confirm(hoi))return;
  try{const r=await (await fetch(url)).json(); if(r.msg)alert(r.msg);}catch(e){alert("Mat ket noi voi Pi (co the Pi dang doi mang / tat may)");}
  capNhat();}
function chuyen(ten){ const ip=(window._s&&window._s.last_ip[ten])||"(xem trong danh sach thiet bi cua hotspot)";
  if(!confirm("Chuyen Pi sang '"+ten+"'?\n\nSau do: ket noi dien thoai vao '"+ten+"', mo http://"+ip))return;
  lenh('/api/switch?c='+encodeURIComponent(ten));}
function quen(ten){lenh('/api/forget?c='+encodeURIComponent(ten),"Xoa WiFi '"+ten+"'?");}
async function themWifi(){const s=$("ssid").value,p=$("psk").value;
  const r=await (await fetch('/api/addwifi?ssid='+encodeURIComponent(s)+'&psk='+encodeURIComponent(p))).json();
  alert(r.msg); if(r.ok){$("ssid").value="";$("psk").value="";} capNhat();}
async function capNhat(){
  try{const s=await (await fetch('/api/status')).json(); window._s=s;
   $("tt").innerHTML=
    `<div class="row"><span>Che do</span><b>${s.che_do}</b></div>
     <div class="row"><span>Dang ket noi</span><span>${s.wifi}</span></div>
     <div class="row"><span>IP</span><span>${s.ip||"-"}</span></div>
     <div class="row"><span>Nguon</span><span class="${s.nguon_on?'ok':'bad'}">${s.nguon_on?'On dinh':'YEU / sut ap ('+s.throttled+')'}</span></div>
     <div class="row"><span>Nhiet do</span><span>${s.nhiet_do}</span></div>
     <div class="row"><span>Bat may duoc</span><span>${s.uptime}</span></div>
     <div class="row"><span>Web xe</span><span class="${s.car_web=='active'?'ok':'bad'}">${s.car_web}</span></div>
     ${s.dang_xu_ly?'<div class="row bad">Dang doi mang...</div>':''}`;
   $("dsmang").innerHTML=s.da_luu.length? s.da_luu.map(t=>
     `<div style="display:flex;gap:6px"><button onclick="chuyen('${t.replace(/'/g,"\\'")}')">➡ Chuyen sang ${t}
       ${s.last_ip[t]?'<br><span class=small>IP lan truoc: '+s.last_ip[t]+'</span>':''}</button>
      <button class="gray" style="width:70px" onclick="quen('${t.replace(/'/g,"\\'")}')">🗑</button></div>`).join("")
     : '<div class="small">Chua luu WiFi nao.</div>';
   $("log").textContent=s.nhat_ky.join("\n");
  }catch(e){$("tt").innerHTML='<span class="bad">Mat ket noi voi Pi</span>';}
}
capNhat(); setInterval(capNhat,3000);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def tra(self, code, kieu, body):
        self.send_response(code)
        self.send_header("Content-Type", kieu)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def json(self, obj):
        self.tra(200, "application/json; charset=utf-8", json.dumps(obj, ensure_ascii=False).encode())

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        p = u.path
        if p == "/":
            return self.tra(200, "text/html; charset=utf-8", HTML.encode())
        if p == "/api/status":
            return self.json(thong_tin())
        if khoa_mang.locked() and p in ("/api/switch", "/api/ap"):
            return self.json({"msg": "Dang doi mang, doi chut..."})
        if p == "/api/switch":
            ten = q.get("c", "")
            if ten not in wifi_da_luu():
                return self.json({"msg": "Khong co WiFi nay"})
            threading.Thread(target=chuyen_mang, args=(ten,), daemon=True).start()
            ip = state["last_ip"].get(ten, "")
            return self.json({"msg": f"Dang chuyen sang '{ten}'. Ket noi dien thoai vao '{ten}' roi mo "
                                     + (f"http://{ip}" if ip else "IP cua Pi (xem trong hotspot)")})
        if p == "/api/ap":
            threading.Thread(target=ve_ap, args=("Yeu cau ve XE-PI",), daemon=True).start()
            return self.json({"msg": "Dang ve XE-PI. Ket noi dien thoai vao XE-PI, mo http://192.168.4.1"})
        if p == "/api/addwifi":
            ok, msg = them_wifi(q.get("ssid", ""), q.get("psk", ""))
            return self.json({"ok": ok, "msg": "Da luu" if ok else msg})
        if p == "/api/forget":
            ten = q.get("c", "")
            if ten in wifi_da_luu() and ten != wifi_dang_dung():
                sh(["nmcli", "connection", "delete", ten])
                state["last_ip"].pop(ten, None); luu_state()
                log(f"Da xoa WiFi '{ten}'")
                return self.json({"msg": "Da xoa"})
            return self.json({"msg": "Khong xoa duoc (dang dung mang nay?)"})
        if p == "/api/car":
            a = q.get("a", "")
            if a in ("start", "stop", "restart"):
                if a != "stop":
                    sh(["pkill", "-f", "python3 .*car_web.py"])
                rc, out = sh(["systemctl", a, "car-web"])
                log(f"Web xe: {a} -> {'ok' if rc == 0 else out[-80:]}")
                return self.json({"msg": "Xong" if rc == 0 else out[-200:]})
        if p == "/api/reboot":
            log("Khoi dong lai...")
            threading.Timer(1.5, lambda: sh(["systemctl", "reboot"])).start()
            return self.json({"msg": "Dang khoi dong lai. Doi ~2 phut, ket noi XE-PI, mo http://192.168.4.1"})
        if p == "/api/poweroff":
            log("Tat may...")
            threading.Timer(1.5, lambda: sh(["systemctl", "poweroff"])).start()
            return self.json({"msg": "Dang tat may. Doi den xanh tren Pi tat han (~20s) roi moi gat cong tac."})
        self.send_error(404)


class Server(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


if __name__ == "__main__":
    doc_state()
    state["target"] = "ap"     # moi lan bat may: che do XE-PI
    log("Pi Manager khoi dong")
    threading.Thread(target=canh_gac, daemon=True).start()
    Server(("", PORT), Handler).serve_forever()
