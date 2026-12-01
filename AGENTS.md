# QUY TẮC PHÁT TRIỂN DỰ ÁN AURIS (PROJECT HERTA 2.0)

## 1. Tổng quan & Bối cảnh
- **Ứng dụng:** Auris (Desktop Assistant chạy ngầm trên Windows).
- **Nhân vật:** Herta (2D Avatar góc dưới bên phải màn hình, tính cách Tsundere sắc sảo, hay bắt bẻ kỹ thuật nhưng quan tâm sức khỏe đôi tai và cột sống người dùng).
- **Công nghệ cốt lõi:** Python 3.10+, giao diện `PySide6` (nền trong suốt, always-on-top), xử lý âm thanh Windows qua `pycaw`, `pyaudiowpatch` và `Equalizer APO`, thị giác máy tính qua `mediapipe` & `opencv-python`.

## 2. Kiến trúc bắt buộc (Event-Driven Plugin)
1. **Không sửa đổi `core/` tự do:** Các file trong `core/` (`event_bus.py`, `avatar_ui.py`, `audio_out.py`, `sensors.py`) là lõi dùng chung. Tuyệt đối không sửa đổi trực tiếp nếu không được yêu cầu rõ ràng.
2. **Mỗi tính năng = 1 file trong `plugins/`:** Mọi tính năng mới (`p01_...` đến `p36_...`) phải nằm độc lập trong một file `.py` thuộc thư mục `plugins/`.
3. **Giao tiếp qua `EventBus`:** Các plugin KHÔNG được import hay gọi trực tiếp UI hoặc phần cứng. Mọi giao tiếp phải thông qua `bus.publish(...)` và `bus.subscribe(...)`.
4. **Cấu trúc chuẩn của 1 file Plugin:** Mỗi file trong `plugins/` bắt buộc phải có hàm khởi tạo `def register(bus):` để `main.py` tự động nạp khi khởi động.

## 3. Quy tắc an toàn & Hiệu năng
- Luôn kiểm tra `os.path.exists(path)` trước khi đọc file ảnh hoặc âm thanh trong `assets/`. Thiếu file chỉ ghi log cảnh báo, tuyệt đối không làm crash app.
- Các tác vụ chạy nền (đọc mic, webcam, đếm giờ) phải chạy trên luồng riêng (`threading.Thread` với `daemon=True`) để không làm đơ giao diện `PySide6`.
- Lời thoại của Herta phải giữ đúng văn phong Tsundere (kiêu kỳ, càu nhàu, hay dùng thuật ngữ âm thanh/tần số để bắt bẻ).