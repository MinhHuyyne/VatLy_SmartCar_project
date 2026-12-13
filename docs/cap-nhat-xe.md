# Cập nhật code lên xe (Raspberry Pi)

Dành cho người nạp code vào xe. Làm trên laptop có code mới nhất (đã `git push`).

> Phần **Firebase / lịch sử cloud chạy ở backend trên laptop**, không chạy trên xe.
> Xe chỉ cần code mới nhất từ GitHub và quyền cho nút "Tắt xe".

## 0. Chuẩn bị

- Bật hotspot `Ktoxz` (mật khẩu `12345678`, băng tần 2.4 GHz).
- Laptop vào WiFi `Ktoxz`.
- Pin xe đầy (mạch hạ áp nhỏ báo IN ≈ 11–12,6 V). Bật công tắc, chờ 2–3 phút.

## 1. Đăng nhập Pi

```
ssh iot@iot.local
```
Mật khẩu: `123123`. Thấy `iot@iot:~ $` là vào được.

## 2. Lấy code mới

```
cd ~/VatLy_SmartCar
git checkout -- car/smartcar
git pull
```
(`git checkout` bỏ các file từng chép tay bằng `scp`, tránh xung đột khi pull.)

## 3. Cấp quyền cho nút "Tắt xe" (chỉ làm 1 lần — đã làm thì bỏ qua)

```
echo 'iot ALL=(root) NOPASSWD: /usr/sbin/poweroff' | sudo tee /etc/sudoers.d/smartcar-poweroff
sudo chmod 440 /etc/sudoers.d/smartcar-poweroff && sudo visudo -cf /etc/sudoers.d/smartcar-poweroff
```
Dòng cuối phải báo `parsed OK`.

## 4. Kiểm tra cấu hình xe

```
grep MQTT_HOST ~/VatLy_SmartCar/car/.env
```
Phải là:
```
MQTT_HOST=WINDOWS-4J3KEKI.local,DESKTOP-ITDT01A.local
```
Sai thì sửa:
```
sed -i 's/^MQTT_HOST=.*/MQTT_HOST=WINDOWS-4J3KEKI.local,DESKTOP-ITDT01A.local/' ~/VatLy_SmartCar/car/.env
```

## 5. Khởi động lại chương trình xe

```
sudo systemctl restart smartcar
journalctl -u smartcar -n 20 --no-pager
```
Log tốt có: `Camera đang phát: ...` và `MQTT connected: Success` (khi laptop đang chạy Docker).

## 6. Thử trên web

Trên laptop: `docker compose up --build` → mở `http://localhost:8000`.

- [ ] Xe online, có hình camera, khoảng cách thay đổi khi đưa tay trước cảm biến
- [ ] Tiến / lùi / trái / phải đúng hướng (kê bánh hổng khi thử)
- [ ] Chế độ Tự động: gặp vật cản thì dừng, quét, rẽ
- [ ] Khung **Lịch sử (cloud)** có dữ liệu; Firebase Console → Data có `commands`, `status`, `telemetry`
- [ ] Nút **Tắt xe**: Pi tắt, đèn xanh ngừng nháy (rồi mới gạt công tắc pin)

## Lỗi hay gặp

| Hiện tượng | Xử lý |
|---|---|
| `ssh: Could not resolve hostname iot.local` | Chờ thêm 1 phút; hoặc xem IP Pi trong "Thiết bị đã kết nối" của hotspot rồi `ssh iot@<IP>` |
| `git pull` báo xung đột | `git checkout -- car/smartcar` rồi `git pull` lại |
| Web báo xe offline | Docker trên laptop chưa chạy, hoặc cả 2 laptop cùng chạy Docker; xem `journalctl -u smartcar -n 30` |
| Bấm Tắt xe báo "Không tắt được Pi" | Chưa làm bước 3 |
