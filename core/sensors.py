import logging

class SensorManager:
    """Quản lý luồng đọc chung từ WASAPI Loopback, Micro và Webcam."""

    def __init__(self, bus):
        self.bus = bus
        self.running = False

    def start(self) -> None:
        self.running = True
        # Thành viên 2 & 3 sẽ khởi chạy các luồng đọc WASAPI / MediaPipe tại đây
        # và bắn dữ liệu lên bus qua các sự kiện như 'AUDIO_LEVEL_UPDATE', 'POSTURE_UPDATE'
        logging.info("[Sensors] Hệ thống cảm biến đã sẵn sàng (Chế độ chờ).")

    def stop(self) -> None:
        self.running = False