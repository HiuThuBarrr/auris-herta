import os
import sys
import atexit
import importlib
import logging
from PySide6.QtWidgets import QApplication

from core.config_manager import ConfigManager
from core.event_bus import EventBus
from core.speech_queue import SpeechQueueManager
from core.avatar_ui import HertaAvatarWindow
from core.settings_ui import SettingsDialog
from sdk.audio_dsp import PycawAudioController
from sdk.hardware_hub import LazyHardwareHub
from sdk.context import FeatureContext

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S"
)


def load_features(bus, config, audio_dsp, hardware_hub) -> list[dict]:
    features_meta = []
    root_dir = "features"
    if not os.path.isdir(root_dir):
        return features_meta

    for folder in sorted(os.listdir(root_dir)):
        folder_path = os.path.join(root_dir, folder)
        if not os.path.isdir(folder_path) or folder.startswith("_") or folder.startswith("."):
            continue

        try:
            module = importlib.import_module(f"{root_dir}.{folder}")
            meta = getattr(module, "FEATURE_META", {"id": folder, "name": folder, "default_enabled": True})
            fid = meta.get("id", folder)
            if hasattr(module, "setup"):
                ctx = FeatureContext(fid, folder_path, bus, config, audio_dsp, hardware_hub)
                module.setup(ctx)
                features_meta.append(meta)
                logging.info(f"[Main] Đã nạp tính năng: {meta.get('name', fid)}")
        except Exception as e:
            logging.error(f"[Main Guard] Cô lập tính năng lỗi '{folder}': {e}")

    return features_meta


def main() -> None:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    config = ConfigManager()
    bus = EventBus()
    audio_dsp = PycawAudioController(config)
    hardware_hub = LazyHardwareHub(bus, config)
    speech_queue = SpeechQueueManager(bus, config)

    def cleanup_all():
        audio_dsp.reset_all()
        hardware_hub.stop_all()

    atexit.register(cleanup_all)
    app.aboutToQuit.connect(cleanup_all)

    features_meta = load_features(bus, config, audio_dsp, hardware_hub)

    avatar = None

    def open_settings():
        dlg = SettingsDialog(
            config,
            features_meta,
            hardware_hub,
            on_anim_changed=lambda cfg: avatar.apply_anim_settings(cfg) if avatar else None,
        )
        dlg.exec()

    def emergency_reset_audio():
        audio_dsp.reset_all()
        bus.publish("SPEECH_REQUEST", {
            "text": "Đã khôi phục cân bằng âm thanh về trạng thái gốc rồi đấy!",
            "mood": "idle",
            "priority": "HIGH",
            "duration_ms": 3000,
        })

    avatar = HertaAvatarWindow(bus, config, open_settings, emergency_reset_audio)
    avatar.show()
    hardware_hub.start_audio()

    bus.publish("SPEECH_REQUEST", {
        "text": "Auris đã khởi động. Đừng có vặn volume quá to hay ngồi gù lưng trước mặt tôi!",
        "mood": "idle",
        "priority": "NORMAL",
        "duration_ms": 4000,
    })

    sys.exit(app.exec())


if __name__ == "__main__":
    main()