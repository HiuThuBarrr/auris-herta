import os
import sys
import importlib
import logging
from PySide6.QtWidgets import QApplication

from core.event_bus import EventBus
from core.avatar_ui import HertaAvatarWindow
from core.audio_out import AudioController
from core.sensors import SensorManager

def load_plugins(bus: EventBus) -> None:
    """Tự động quét thư mục plugins/ và nạp tất cả các file p*.py."""
    plugins_dir = "plugins"
    if not os.path.exists(plugins_dir):
        return

    for filename in sorted(os.listdir(plugins_dir)):
        if filename.endswith(".py") and not filename.startswith("__"):
            module_name = f"{plugins_dir}.{filename[:-3]}"
            try:
                module = importlib.import_module(module_name)
                if hasattr(module, "register"):
                    module.register(bus)
                    logging.info(f"[Main] Đã nạp plugin: {filename}")
            except Exception as e:
                logging.error(f"[Main] Lỗi khi nạp plugin {filename}: {e}")

def main() -> None:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    # 1. Khởi tạo trạm sự kiện trung tâm
    bus = EventBus()

    # 2. Khởi tạo các thành phần Core
    audio_ctrl = AudioController(bus)
    sensors = SensorManager(bus)
    avatar = HertaAvatarWindow(bus)

    # 3. Tự động nạp toàn bộ plugins
    load_plugins(bus)

    # 4. Khởi chạy cảm biến và hiển thị Herta
    sensors.start()
    avatar.show()

    bus.publish("HERTA_REACT", {
        "sprite": "idle",
        "text": "Auris đã bật rồi đấy. Đừng có vặn volume to quá làm phiền ta!",
        "duration_ms": 4000
    })

    sys.exit(app.exec())

if __name__ == "__main__":
    main()