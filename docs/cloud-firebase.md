# Lưu lịch sử lên cloud — Firebase Realtime Database

Backend ghi lịch sử hoạt động và dữ liệu cảm biến lên Firebase qua REST API (không cần SDK).
Website đọc lại qua `GET /api/history` và hiển thị ở khung **Lịch sử (cloud)**.

## 1. Tạo database (làm 1 lần, trên web)

1. Vào https://console.firebase.google.com, đăng nhập Google → **Create a project** (vd `smartcar-03`). Có thể tắt Google Analytics.
2. Menu trái: **Build → Realtime Database → Create Database**.
3. Vị trí: **Singapore (asia-southeast1)**. Quy tắc: **Start in test mode**.
4. Copy địa chỉ ở đầu trang, dạng `https://smartcar-03-default-rtdb.asia-southeast1.firebasedatabase.app`.

## 2. Nối vào backend

Tạo file `web/backend/.env` (đã được `.gitignore` bỏ qua — **không commit**):

```
FIREBASE_URL=https://smartcar-03-default-rtdb.asia-southeast1.firebasedatabase.app
TELEMETRY_EVERY_S=5
```

Rồi chạy lại: `docker compose up --build`. Log backend phải có dòng `Lưu lịch sử lên Firebase: ...`.
Chạy backend không dùng Docker thì đặt biến môi trường `FIREBASE_URL` trước khi chạy `uvicorn`.

## 3. Dữ liệu được lưu

| Đường dẫn | Khi nào ghi | Nội dung |
|---|---|---|
| `/events` | Xe gửi cảnh báo | `level`, `code`, `msg` (vật cản, mất heartbeat, bị chặn, tắt xe...) |
| `/commands` | Xe xác nhận một lệnh | `cmd` (lệnh gốc), `ok`, `error`, `mode`, `distance_cm` |
| `/status` | Xe online / offline | `status` |
| `/telemetry` | Mỗi `TELEMETRY_EVERY_S` giây | `distance_cm`, `mode`, `state`, `direction`, `speed` |
| `/turns` | Chế độ tự động **rẽ xong** (event `turn_done`) | `angle` (độ, + = trái), `side`, `obstacle_cm`, `clear_cm`, `turn_s`, `scan`, `msg` |

Mỗi bản ghi có thêm `t` (Unix time, giây, theo giờ máy chạy backend) và `t_server` (mili-giây, giờ Firebase lúc nhận).
Pi không có pin đồng hồ: khi offline lâu, `t` có thể sai — xem `t_server`. Xem trực tiếp trên Firebase Console → Realtime Database → Data.

API đọc: `GET /api/history?kind=events|turns|commands|status|telemetry&limit=30` (mới nhất trước). Kết quả có thêm `pending` = số bản ghi đang chờ gửi.

## Khi không có Internet (Pi phát WiFi `XE-PI`)

Backend chạy trên Pi mà Pi đang phát `XE-PI` thì không lên được Firebase. Khi đó bản ghi **không bị bỏ** mà được giữ trong
`web/backend/cloud_pending.jsonl` (đổi bằng `CLOUD_PENDING_FILE`), cứ `CLOUD_RETRY_S` giây (mặc định 20) thử gửi lại theo đúng thứ tự.
Chuyển Pi sang hotspot có Internet (nút mạng cạnh chữ *Smart Car* trên web) là dữ liệu tự đẩy lên. Khung **Lịch sử (cloud)** báo số bản ghi đang chờ.

## Lưu ý

- Ghi lên cloud chạy ở luồng riêng có hàng đợi, nên mất mạng hay Firebase lỗi cũng không làm chậm điều khiển xe; bản ghi lỗi được giữ lại để gửi sau.
- **Test mode chỉ mở 30 ngày.** Hết hạn thì Firebase từ chối ghi/đọc — vào tab **Rules** sửa ngày trong điều kiện `now < ...` để gia hạn.
- Ở test mode ai biết địa chỉ cũng ghi được: chỉ để địa chỉ trong `.env`, không đưa lên repo public.
- Không đặt `FIREBASE_URL` thì tính năng tự tắt, website báo "Chưa bật lưu lịch sử lên cloud".
