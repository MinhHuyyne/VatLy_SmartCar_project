import { useState } from "react";

interface Props {
  carOnline: boolean;
  onShutdown: () => void;
}

/** Nút tắt hẳn Raspberry Pi qua MQTT. Có hỏi xác nhận để tránh bấm nhầm. */
export function PowerCard({ carOnline, onShutdown }: Props) {
  const [sent, setSent] = useState(false);

  const click = () => {
    if (!window.confirm("Tắt xe (tắt hẳn Raspberry Pi)?\n\nSau khi tắt phải bật lại bằng công tắc pin.")) return;
    setSent(true);
    onShutdown();
  };

  return (
    <section className="card power-card">
      <button className="power-btn" disabled={!carOnline} onClick={click}>
        ⏻ Tắt xe
      </button>
      {sent && (
        <p className="hint">Chờ đèn xanh trên Pi tắt hẳn (10–15 giây) rồi mới gạt công tắc pin.</p>
      )}
    </section>
  );
}
