import { useCallback, useEffect, useState } from "react";

type Kind = "events" | "turns" | "commands" | "telemetry" | "status";

const TABS: { kind: Kind; label: string }[] = [
  { kind: "events", label: "Cảnh báo" },
  { kind: "turns", label: "Rẽ" },
  { kind: "commands", label: "Lệnh" },
  { kind: "telemetry", label: "Cảm biến" },
  { kind: "status", label: "Online" },
];

interface Row {
  id: string;
  t: number;
  [k: string]: unknown;
}

const REFRESH_MS = 15000;

function describe(kind: Kind, r: Row): string {
  switch (kind) {
    case "events":
      return String(r.msg ?? r.code ?? "");
    case "turns": {
      const a = Number(r.angle ?? 0);
      return `Rẽ ${a > 0 ? "trái" : "phải"} ${Math.abs(a).toFixed(0)}° · vật cản ${r.obstacle_cm ?? "--"} cm → ${r.clear_cm ?? "--"} cm`;
    }
    case "commands": {
      const c = (r.cmd ?? {}) as Record<string, unknown>;
      const what = [c.type, c.dir ?? c.mode ?? (c.speed != null ? `speed ${c.speed}` : c.threshold_cm != null ? `ngưỡng ${c.threshold_cm} cm` : "")]
        .filter(Boolean)
        .join(" ");
      return `${r.ok ? "✓" : "✗"} ${what}${r.error ? ` (${r.error})` : ""}`;
    }
    case "telemetry":
      return `${r.distance_cm ?? "--"} cm · ${r.mode ?? ""} · ${r.state ?? ""}`;
    case "status":
      return `Xe ${r.status}`;
  }
}

/** Lịch sử hoạt động lưu trên Firebase (qua backend /api/history). */
export function HistoryCard() {
  const [kind, setKind] = useState<Kind>("events");
  const [rows, setRows] = useState<Row[]>([]);
  const [note, setNote] = useState<string | null>("Đang tải…");

  const load = useCallback(async (k: Kind) => {
    try {
      const res = await fetch(`/api/history?kind=${k}&limit=30`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const body = (await res.json()) as { enabled: boolean; items: Row[]; pending?: number; offline?: boolean };
      if (!body.enabled) {
        setRows([]);
        setNote("Chưa bật lưu lịch sử lên cloud (FIREBASE_URL).");
        return;
      }
      setRows(body.items);
      const wait = body.pending ? `${body.pending} bản ghi đang chờ gửi lên cloud (cần Internet — chuyển Pi sang hotspot).` : "";
      setNote(body.offline ? `Không có Internet. ${wait}` : wait || (body.items.length ? null : "Chưa có dữ liệu."));
    } catch (e) {
      setNote(`Không tải được lịch sử: ${(e as Error).message}`);
    }
  }, []);

  useEffect(() => {
    load(kind);
    const t = setInterval(() => document.visibilityState === "visible" && load(kind), REFRESH_MS);
    return () => clearInterval(t);
  }, [kind, load]);

  return (
    <section className="card history-card">
      <div className="history-head">
        <div className="label">Lịch sử (cloud)</div>
        <button className="history-refresh" onClick={() => load(kind)} title="Tải lại">
          ↻
        </button>
      </div>
      <div className="history-tabs">
        {TABS.map((t) => (
          <button key={t.kind} className={t.kind === kind ? "mode-btn active" : "mode-btn"} onClick={() => setKind(t.kind)}>
            {t.label}
          </button>
        ))}
      </div>
      {note && <p className="hint">{note}</p>}
      <ul className="log">
        {rows.map((r) => (
          <li key={r.id} className={kind === "events" ? String(r.level ?? "info") : r.ok === false ? "warn" : "info"}>
            {new Date(r.t * 1000).toLocaleString("vi-VN")} {describe(kind, r)}
          </li>
        ))}
      </ul>
    </section>
  );
}
