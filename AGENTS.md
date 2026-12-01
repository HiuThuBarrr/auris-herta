# QUY TẮC PHÁT TRIỂN DỰ ÁN AURIS (PROJECT HERTA 2.0)

## 1. Kiến trúc 3 tầng bắt buộc
1. **Tầng 1 `core/` (ĐÓNG BĂNG):** Tuyệt đối không sửa đổi các tệp trong `core/` trừ khi có yêu cầu trực tiếp từ Chủ dự án.
2. **Tầng 2 `sdk/` (CÔNG CỤ DÙNG CHUNG):** Mọi tính năng chỉ được tương tác với hệ thống thông qua đối tượng `ctx: FeatureContext` (`sdk/context.py`).
3. **Tầng 3 `features/` (TỰ TRỊ):** Mỗi tính năng là 1 thư mục độc lập `features/fXX_ten_tinh_nang/` chứa `__init__.py`, code logic và thư mục `media/` riêng (âm thanh `.ogg`/`.mp3`).

## 2. Hợp đồng tính năng (Feature Contract)
Mọi file `features/fXX_.../__init__.py` BẮT BUỘC phải có:
- Từ điển `FEATURE_META` (gồm `id`, `name`, `description`, `author`, `hardware`, `default_enabled`).
- Hàm `def setup(ctx):` làm điểm khởi chạy.
- Khối `if __name__ == "__main__":` gọi `run_standalone(setup)` từ `sdk.testing` để chạy thử độc lập trên Terminal.

## 3. Quy tắc phòng thủ & Tính cách
- **Phần cứng:** BẮT BUỘC truy cập WASAPI, Webcam, Micro qua `ctx.hardware` (Lazy Hardware Hub). Không tự mở `cv2.VideoCapture` hay luồng âm thanh riêng.
- **Equalizer APO:** BẮT BUỘC dùng `ctx.eq.apply_filter(...)` và `ctx.eq.clear()`.
- **Thoại Herta:** Dùng `ctx.say(text, mood, voice_file, priority)` với mức ưu tiên `HIGH` (cảnh báo tai), `NORMAL` (nhắc tư thế/EQ), `LOW` (yapping). Giữ đúng văn phong Tsundere sắc sảo của Herta.
- **Thư viện tùy chọn:** Nếu dùng `mediapipe` hoặc `cv2`, phải bọc `try...except ImportError` để máy chưa cài gói Vision vẫn chạy được app.