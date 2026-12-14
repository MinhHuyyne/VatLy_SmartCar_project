import { useCallback, useEffect, useRef, useState } from "react";
import type { NetworkInfo } from "../types";

const REFRESH_MS = 5000;

/** Nút mạng cạnh tiêu đề: Pi đang phát WiFi riêng (XE-PI) hay đang vào hotspot (vd Ktoxz). Bấm để đổi. */
export function NetworkBadge() {
  const [net, setNet] = useState<NetworkInfo | null>(null);
  const [open, setOpen] = useState(false);
  const [notice, setNotice] = useState<string[] | null>(null);
  const boxRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try {
      const res = await fetch("/api/network");
      if (res.ok) setNet((await res.json()) as NetworkInfo);
    } catch {
      /* mất kết nối (vd Pi đang đổi mạng) -> giữ trạng thái cũ */
    }
  }, []);

  useEffect(() => {
    load();
    const t = setInterval(() => document.visibilityState === "visible" && load(), REFRESH_MS);
    return () => clearInterval(t);
  }, [load]);

  // Bấm ra ngoài thì đóng menu
  useEffect(() => {
    if (!open) return;
    const close = (e: PointerEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, [open]);

  if (!net) return null;

  if (!net.available) {
    return (
      <span className="net-badge off" title={`Không đổi được mạng: ${net.reason ?? "chưa có Pi Manager"}`}>
        📶 ?
      </span>
    );
  }

  const isAp = net.mode === "ap";
  const port = location.port ? `:${location.port}` : "";

  const switchTo = async (target: string, ssid: string, ip: string) => {
    setOpen(false);
    if (target === "ap" ? isAp : !isAp && net.current_id === target) return;
    const why = target === "ap" ? "Pi sẽ tự phát WiFi" : "Hotspot phải đang bật, băng tần 2.4 GHz.";
    if (!window.confirm(`Chuyển Pi sang mạng "${ssid}"?\n${why}\n\nTrang web sẽ mất kết nối trong lúc chuyển.`)) return;
    try {
      await fetch("/api/network/switch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target }),
      });
    } catch {
      /* Pi có thể đã ngắt WiFi trước khi kịp trả lời */
    }
    setNotice([
      `Đang chuyển sang "${ssid}"…`,
      `1. Điện thoại kết nối WiFi "${ssid}"${target === "ap" ? " (mật khẩu 12345678)" : ""}`,
      ip ? `2. Mở http://${ip}${port}` : "2. Mở IP của Pi (xem trong danh sách thiết bị của hotspot)",
      target === "ap" ? "" : `Không vào được hotspot thì khoảng 1 phút sau Pi tự quay về "${net.ap.ssid}".`,
    ].filter(Boolean));
  };

  return (
    <div className="net-wrap" ref={boxRef}>
      <button
        className={`net-badge ${isAp ? "ap" : "client"}`}
        onClick={() => setOpen((o) => !o)}
        title={isAp ? "Pi đang tự phát WiFi" : "Pi đang vào hotspot"}
      >
        {isAp ? "📡" : "📶"} {net.busy ? "…" : net.current}
      </button>

      {open && (
        <div className="net-menu">
          <div className="label">Chế độ mạng của xe</div>
          <button
            className={isAp ? "net-item active" : "net-item"}
            onClick={() => switchTo("ap", net.ap.ssid, net.ap.ip)}
          >
            📡 <b>{net.ap.ssid}</b>
            <small>Pi phát WiFi · {net.ap.ip}</small>
          </button>
          {net.networks.map((n) => (
            <button
              key={n.id}
              className={!isAp && net.current_id === n.id ? "net-item active" : "net-item"}
              onClick={() => switchTo(n.id, n.ssid, n.last_ip)}
            >
              📶 <b>{n.ssid}</b>
              <small>Hotspot · {n.last_ip ? `IP lần trước ${n.last_ip}` : "chưa biết IP"}</small>
            </button>
          ))}
          {net.networks.length === 0 && <p className="hint">Chưa lưu hotspot nào (thêm trong Pi Manager).</p>}
        </div>
      )}

      {notice && (
        <div className="net-notice" onClick={() => setNotice(null)}>
          {notice.map((l) => (
            <div key={l}>{l}</div>
          ))}
          <small>(chạm để đóng)</small>
        </div>
      )}
    </div>
  );
}
