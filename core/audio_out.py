import os
import logging

class AudioController:
    """Bộ điều khiển âm thanh hệ thống (Ducking, Panning, Equalizer APO, Phát thoại)."""

    def __init__(self, bus):
        self.bus = bus
        self.bus.subscribe("PLAY_VOICE", self.play_voice)
        self.bus.subscribe("APPLY_EQ_PRESET", self.apply_eq_preset)

    def play_voice(self, data: dict) -> None:
        filename = data.get("file", "")
        path = os.path.join("assets", "audio", filename)
        if not os.path.exists(path):
            logging.warning(f"[Audio Warning] Thiếu file thoại: {path} (Bỏ qua phát âm)")
            return
        # Thành viên 2 (Audio DSP) sẽ triển khai audio ducking + phát file tại đây
        logging.info(f"[AudioOut] Đang phát thoại: {path}")

    def apply_eq_preset(self, data: dict) -> None:
        preset = data.get("preset", "flat")
        # Thành viên 2 sẽ ghi cấu hình bộ lọc vào config.txt của Equalizer APO tại đây
        logging.info(f"[AudioOut] Kích hoạt cấu hình Equalizer APO: {preset}")